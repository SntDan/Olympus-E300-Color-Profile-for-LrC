"""Build the standalone E-300 Standard DCP profile for Adobe Lightroom Classic / Camera Raw.

Reads local OM Workspace 2.3 (OlyLaurel.dll) and one or more Olympus E-300 ORF files,
deriving all DNG 1.6 tags directly from E-300 MakerNotes and camera LUTs without copying
any Adobe profile template, signature, or copyright metadata.
"""
import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import io
import json
from math import log2
from pathlib import Path
from struct import pack, unpack_from
import zipfile

import numpy as np
import pefile
from matplotlib.colors import hsv_to_rgb, rgb_to_hsv
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import map_coordinates
from skimage.color import deltaE_ciede2000, rgb2lab
from tifffile import tifffile as tf

from white_balance import ANCHORS, fit_triple

ROOT = Path(__file__).resolve().parent
DEFAULT_DLL = Path("C:/Program Files (x86)/OMDS/OM Workspace/OlyLaurel.dll")
MODEL = "Olympus E-300"
PROFILE_NAME = "E-300 Standard V3"
ISO_TABLES = {100: 0x2ACA90, 200: 0x2AAA60, 400: 0x2AC450, 800: 0x2AB000, 1600: 0x2AB1E0}
PROFILE_COPYRIGHT = (
    "Unofficial E-300 profile, CC BY-NC-SA 4.0, "
    "not affiliated with OM Digital Solutions or Adobe"
)

# Verified OM Workspace 2.3 OlyLaurel.dll & F010_3 curve checksums.
DLL_HASH = "ed4b19ecf8fcc05a78fa210a68a86970d5252f6dfd7da5ae4cbd5e36c60c1a70"
CURVE_HASH = "fad2d95a48047587a5a6028dd93a7e7d5f1351148f120a66c29d259e2797fc6e"

# Linear sRGB and ProPhoto RGB to Bradford-adapted D50 XYZ.
SRGB_XYZ = np.array([
    [0.4360747, 0.3850649, 0.1430804],
    [0.2225045, 0.7168786, 0.0606169],
    [0.0139322, 0.0971045, 0.7141733],
])
PROPHOTO_XYZ = np.array([
    [0.7976749, 0.1351917, 0.0313534],
    [0.2880402, 0.7118741, 0.0000857],
    [0.0000000, 0.0000000, 0.8252100],
])

# CIE 1931 2-deg xy white points and Bradford chromatic adaptation matrix.
XY_D50 = np.array([0.3457, 0.3585])
XY_STDA = np.array([0.44757, 0.40745])  # 2856 K
XY_D65 = np.array([0.3127, 0.3290])     # 6504 K
M_BRADFORD = np.array([
    [0.8951, 0.2664, -0.1614],
    [-0.7502, 1.7135, 0.0367],
    [0.0389, -0.0685, 1.0296],
])

# Non-fluorescent E-300 sRGB matrices and matching WB presets in MakerNote ImageProcessing.
ILLUMINANTS = (
    (3000, 0x0202, 0x0102),
    (3300, 0x0203, 0x0103),
    (3600, 0x0204, 0x0104),
    (3900, 0x0205, 0x0105),
    (4300, 0x0207, 0x0107),
    (4800, 0x0209, 0x0109),
    (5300, 0x020A, 0x010A),
    (6000, 0x020B, 0x010B),
    (7500, 0x020D, 0x010D),
)

# The three fluorescent presets must stay out of the continuous-light fit.
ALL_PRESETS = ILLUMINANTS + (
    ("FL4000", 0x0206, 0x0106),
    ("FL4500", 0x0208, 0x0108),
    ("FL6600", 0x020C, 0x010C),
)

# Six-color RGBCMY basis matrices.
SAT_BASIS = np.vstack((np.eye(3, dtype=int), 1 - np.eye(3, dtype=int)))
HUE_BASIS = np.array([
    [0, -1, 1], [1, 0, -1], [-1, 1, 0],
    [0, 1, -1], [-1, 0, 1], [1, -1, 0],
])

# Exact linear ratio between LrC (0 EV BaselineExposureOffset, DefaultBlackRender=None)
# and OM Workspace: Adobe E-300 BaselineExposure (-0.50 EV) * (65535 / 64512).
K_LINEAR = (65535.0 / 64512.0) * (2.0 ** -0.5)


@dataclass(frozen=True)
class ChromaParams:
    low: int
    low_slope: int
    high: int
    high_slope: int

    def loss(self, peak):
        above = (peak - self.high) * self.high_slope / 256.0
        below = (peak - self.low) * self.low_slope / 16.0
        return np.clip(np.maximum(above, below), 0.0, 65535.0)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def srgb_encode(v):
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.maximum(v, 0.0) ** (1.0 / 2.4) - 0.055)


def srgb_decode(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def srgb_to_prophoto():
    m = np.linalg.solve(PROPHOTO_XYZ, SRGB_XYZ)
    return m / m.sum(axis=1, keepdims=True)


def xy_to_xyz(xy):
    x, y = xy
    return np.array([x / y, 1.0, (1.0 - x - y) / y])


def bradford(src_xy, dst_xy):
    src = M_BRADFORD @ xy_to_xyz(src_xy)
    dst = M_BRADFORD @ xy_to_xyz(dst_xy)
    return np.linalg.solve(M_BRADFORD, np.diag(dst / src) @ M_BRADFORD)


def read_ifd(data, offset):
    result = {}
    for i in range(unpack_from("<H", data, offset)[0]):
        loc = offset + 2 + 12 * i
        tag, kind, count, ptr = unpack_from("<HHII", data, loc)
        size = (0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8)[kind] * count
        start = loc + 8 if size <= 4 else ptr
        require(0 < kind <= 12 and start + size <= len(data), f"Invalid TIFF tag {tag:#x}")
        result[tag] = (kind, count, data[start:start + size])
    return result


def tag_int(tags, key):
    return int.from_bytes(tags[key][2], "little")


def read_makernote(data):
    top = read_ifd(data, unpack_from("<I", data, 4)[0])
    exif = read_ifd(data, tag_int(top, 0x8769))
    note = exif[0x927C][2]
    require(note.startswith(b"OLYMP\0\2\0"), "Unsupported Olympus MakerNote")
    return read_ifd(data, data.index(note) + 8)


def read_orf(path):
    """Parse Olympus E-300 MakerNote matrices, WB presets, six-color terms, and body serial."""
    data = path.read_bytes()
    require(data[:4] == b"IIRO" and read_ifd(data, 8)[272][2].strip(b" \0") == b"E-300",
            f"Expected Olympus E-300 ORF: {path.name}")
    mn = read_makernote(data)
    require(mn[0x0207][2].startswith(b"D4041"), f"Expected camera ID D4041: {path.name}")
    ip = read_ifd(data, data.index(mn[0x2040][2]))
    require(tag_int(ip, 0x0617) == 1 and not ip.keys() & {0x0259, 0x0351, 0x0400, 0x0422, 0x0423},
            f"Unverified E-300 tone or chroma variant in {path.name}")

    serial = path.name
    if 0x2010 in mn:
        eq = read_ifd(data, data.index(mn[0x2010][2]))
        if 0x0101 in eq:
            serial = eq[0x0101][2].decode("ascii", errors="ignore").strip(" \x00") or path.name

    def i16(tag):
        return np.frombuffer(ip[tag][2], "<i2").astype(int)

    # K_LINEAR and the YC stage assume this 12-bit, unity-gain processing path.
    expected = {0x0600: [63]*4, 0x0610: [256], 0x011F: [256],
                0x0602: [96, 4096, 2944, 4096, 16, 128]}
    for tag, values in expected.items():
        require(tag in ip and i16(tag).tolist() == values, f"Unexpected {tag:#06x} in {path.name}")
    require(i16(0x0611)[0] == 12, f"Unexpected sensor depth in {path.name}")
    mats = np.array([i16(m_tag).reshape(3, 3) for _, m_tag, _ in ALL_PRESETS], dtype=float)
    require(np.all(mats.sum(axis=2) == 256), f"Unexpected matrix row sum in {path.name}")
    wbs = np.array([i16(wb_tag) for _, _, wb_tag in ALL_PRESETS], dtype=float)
    six_color = np.array([i16(0x0340), i16(0x0341)], dtype=int)
    require(six_color.shape == (2, 6), "Unexpected six-color tag shape")
    return dict(
        file=path.name,
        sha256=sha256(data).hexdigest(),
        serial=serial,
        matrices=mats / 256.0,
        wbs=wbs,
        six_color=six_color,
    )


def load_camera_data(paths):
    """Average E-300 matrices and WB presets per unique camera body serial."""
    parsed = [read_orf(p) for p in paths]
    coeff = parsed[0]["six_color"]
    require(all(np.array_equal(r["six_color"], coeff) for r in parsed),
            "Inconsistent six-color coefficients across input ORFs")
    by_body = {}
    for rec in parsed:
        by_body.setdefault(rec["serial"], []).append(rec)
    mean_mats = np.mean([np.mean([r["matrices"] for r in rs], axis=0) for rs in by_body.values()], axis=0)
    mean_wbs = np.mean([np.mean([r["wbs"] for r in rs], axis=0) for rs in by_body.values()], axis=0)
    return parsed, mean_mats, mean_wbs, coeff, len(by_body)


def read_om_tables(dll_path, iso=100):
    """Read standard tone curve and ISO-specific chroma suppression parameters from local DLL."""
    data = dll_path.read_bytes()
    require(sha256(data).hexdigest() == DLL_HASH,
            "Local OlyLaurel.dll checksum differs from verified OM Workspace 2.3 build")
    pe = pefile.PE(data=data, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
    root = next(e for e in pe.DIRECTORY_ENTRY_RESOURCE.entries if str(e.name) == "OTN")
    node = next(e for e in root.directory.entries if str(e.name) == "001.OTN")
    res = node.directory.entries[0].data.struct
    offset = pe.get_offset_from_rva(res.OffsetToData)
    blob = data[offset:offset + res.Size]
    require(blob[:4] == b"IITO", "Invalid OTN resource")
    mn = read_makernote(blob)
    require(tag_int(mn, 0xF001) == 1, "OTN index mismatch")
    group = read_ifd(blob, blob.index(mn[0xF010][2]))
    axes = np.frombuffer(group[0][2], "<i2").astype(int).tolist()
    lo, hi, row, _, *ids = axes
    key = ids[-row * (hi - lo + 1) - lo]
    raw = group[key][2]
    require(len(raw) == 16 + 2 * 65536, "Unexpected tone LUT length")
    words = np.frombuffer(raw, "<u2").reshape(-1, 8)
    curve = (words[1:] ^ words[0]).ravel()
    require(sha256(curve.tobytes()).hexdigest() == CURVE_HASH, "Tone curve checksum mismatch")

    # ISO-dependent chroma suppression parameters (12-bit shifted to 16-bit internal range).
    slope, low = unpack_from("<hxxH", pe.get_data(ISO_TABLES[iso] + 0x50, 6))
    chroma = ChromaParams(
        low=low << 4,
        low_slope=-(slope >> 2) if slope > 0 else slope,
        high=2944 << 4,
        high_slope=128,
    )
    return curve, chroma


def fit_dng_matrices(mean_mats, mean_wbs):
    """Derive ForwardMatrix1/2 and standalone ColorMatrix1/2 purely from E-300 MakerNotes."""
    mean_mats, mean_wbs = mean_mats[:len(ILLUMINANTS)], mean_wbs[:len(ILLUMINANTS)]
    u1, u2 = 1e6 / 2856.0, 1e6 / 6504.0
    mireds = np.array([1e6 / t for t, _, _ in ILLUMINANTS], dtype=float)
    gs = np.clip((mireds - u2) / (u1 - u2), 0.0, 1.0)

    sol, *_ = np.linalg.lstsq(np.column_stack([gs, 1.0 - gs]), mean_mats.reshape(len(ILLUMINANTS), 9), rcond=None)
    m1, m2 = sol[0].reshape(3, 3), sol[1].reshape(3, 3)
    m1 /= m1.sum(axis=1, keepdims=True)
    m2 /= m2.sum(axis=1, keepdims=True)
    fm1, fm2 = SRGB_XYZ @ m1, SRGB_XYZ @ m2

    neut = np.column_stack([256.0 / mean_wbs[:, 0], np.ones(len(mireds)), 256.0 / mean_wbs[:, 1]])
    pr = np.poly1d(np.polyfit(mireds, np.log(neut[:, 0]), 2))
    pb = np.poly1d(np.polyfit(mireds, np.log(neut[:, 2]), 2))
    n1 = np.array([np.exp(pr(u1)), 1.0, np.exp(pb(u1))])
    n2 = np.array([np.exp(pr(u2)), 1.0, np.exp(pb(u2))])
    cm1 = np.diag(n1) @ np.linalg.inv(fm1) @ bradford(XY_STDA, XY_D50)
    cm2 = np.diag(n2) @ np.linalg.inv(fm2) @ bradford(XY_D65, XY_D50)
    return cm1, cm2, fm1, fm2, m1, m2


def build_hue_sat_map(coeff, hues=360, sats=33):
    """Convert E-300 six-color RGBCMY correction into a 2D DNG HueSatMap in ProPhoto RGB."""
    to_pro = srgb_to_prophoto()
    to_srgb = np.linalg.inv(to_pro)
    h, s = np.meshgrid(np.arange(hues) / hues, np.linspace(0.0, 1.0, sats), indexing="ij")
    rgb = hsv_to_rgb(np.stack((h, s, np.ones_like(s)), axis=-1))
    lin = rgb @ to_srgb.T
    delta = lin - np.sort(lin, axis=-1)[..., 1:2]
    weights = np.concatenate((delta.clip(min=0.0), (-delta).clip(min=0.0)), axis=-1)
    adj = weights @ (coeff[0, :, None] * SAT_BASIS + coeff[1, :, None] * HUE_BASIS)
    mapped = (rgb + adj @ to_pro.T / 128.0).clip(min=0.0)
    value = mapped.max(axis=-1)
    hsv = rgb_to_hsv(mapped / value[..., None])
    dh = (360.0 * (hsv[..., 0] - h) + 180.0) % 360.0 - 180.0
    scale = np.divide(hsv[..., 1], s, out=np.ones_like(s), where=s > 0)
    table = np.stack((dh, scale, value), axis=-1)
    table[:, 0, :2] = table[:, 1, :2]
    table[:, 0, 2] = 1.0
    return table.astype("<f4")


def apply_adobe_hp(rgb, f_lin):
    """DNG/ACR hue-preserving ProfileToneCurve in linear ProPhoto RGB."""
    s_idx = np.argsort(rgb, axis=-1)
    s_rgb = np.take_along_axis(rgb, s_idx, axis=-1)
    lo, mid, hi = s_rgb[..., 0], s_rgb[..., 1], s_rgb[..., 2]
    flo, fhi = f_lin(lo), f_lin(hi)
    denom = hi - lo
    t = np.divide(mid - lo, denom, out=np.zeros_like(denom), where=denom > 1e-12)
    out = np.empty_like(rgb)
    np.put_along_axis(out, s_idx, np.stack([flo, flo + (fhi - flo) * t, fhi], axis=-1), axis=-1)
    return out


def invert_adobe_hp(rgb, tone_lin):
    """Closed-form inverse of apply_adobe_hp."""
    u_y, idx_s, cnt = np.unique(tone_lin, return_index=True, return_counts=True)
    u_x = (idx_s + (cnt - 1) / 2.0) / (len(tone_lin) - 1)
    finv = lambda v: np.interp(np.clip(v, 0.0, 1.0), u_y, u_x)
    s_idx = np.argsort(rgb, axis=-1)
    s_rgb = np.take_along_axis(rgb, s_idx, axis=-1)
    flo, fmid, fhi = s_rgb[..., 0], s_rgb[..., 1], s_rgb[..., 2]
    lo, hi = finv(flo), finv(fhi)
    denom = fhi - flo
    t = np.divide(fmid - flo, denom, out=np.zeros_like(denom), where=denom > 1e-12)
    out = np.empty_like(rgb)
    np.put_along_axis(out, s_idx, np.stack([lo, lo + (hi - lo) * t, hi], axis=-1), axis=-1)
    return out


def build_tone_curve(tone_lin, k=K_LINEAR, active_knots=246):
    """256-knot ProfileToneCurve for T(u) = F010_lin(min(u / k, 1.0)) with damped flat tail."""
    x_full = np.linspace(0.0, 1.0, len(tone_lin))
    t_target = np.interp(np.minimum(x_full / k, 1.0), x_full, tone_lin)
    n_act = int(round(k * (len(tone_lin) - 1)))
    x_act = np.arange(n_act + 1)
    t_act = t_target[:n_act + 1]
    idx = np.unique(np.r_[x_act[::1024], n_act - 256, n_act - 64, n_act])
    while len(idx) < active_knots:
        y = t_act[idx]
        lin = np.interp(x_act, idx, y)
        sp = CubicSpline(idx, y, bc_type="natural")(x_act)
        idx = np.sort(np.append(idx, np.maximum(np.abs(t_act - lin), np.abs(t_act - sp)).argmax()))
    tail_x = np.array([k + d * (1.0 - k) for d in (0.002, 0.006, 0.015, 0.035, 0.08, 0.16, 0.30, 0.50, 0.75, 1.0)])
    xy = np.column_stack([
        np.concatenate([idx / (len(tone_lin) - 1), tail_x]),
        np.concatenate([t_act[idx], np.ones_like(tail_x)]),
    ]).astype("<f4")
    err_lin = float(np.max(np.abs(np.interp(x_full, xy[:, 0], xy[:, 1]) - t_target)))
    err_pchip = float(np.max(np.abs(PchipInterpolator(xy[:, 0], xy[:, 1])(x_full) - t_target)))
    err_nat = float(np.max(np.abs(np.clip(CubicSpline(xy[:, 0], xy[:, 1], bc_type="natural")(x_full), 0.0, 1.0) - t_target)))
    require(len(xy) == 256 and max(err_lin, err_nat) < 0.0003 and err_pchip < 0.0005,
            f"Tone curve error too large: {err_lin}, {err_nat}, {err_pchip}")
    return xy, dict(points=len(xy), k_linear=k, ev_gain=log2(1.0 / k),
                    max_linear_error=err_lin, max_natural_spline_clamped_error=err_nat,
                    max_pchip_error=err_pchip)


def yc_output(encoded, chroma):
    """Signed F010 code values to sRGB [0,1] through the flat-detail Y/Cr/Cb stage."""
    def div14(x):
        # Both matrix products truncate toward zero, even for negative values.
        return np.sign(x) * (np.abs(x) >> 14)

    forward = np.array([[4897, 9611, 1876], [8192, -6860, -1332], [-2764, -5428, 8192]])
    inverse = np.array([[16384, 22970, 0], [16384, -11700, -5638], [16384, 0, 29032]])
    rgb = np.rint(encoded).astype(np.int64)
    yc = div14(rgb @ forward.T).clip([0, -32768, -32768], [65535, 32767, 32767])
    peak = np.maximum(rgb.max(axis=-1), yc[..., 0])
    gain = (65535 - chroma.loss(peak).astype(np.int64)) >> 1
    # This step uses a signed arithmetic shift, unlike the matrix products.
    yc[..., 1:] = (yc[..., 1:] * gain[..., None]) >> 15
    return div14(yc @ inverse.T).clip(0, 65535) / 65535.0


def om_output(linear, curve_u16, chroma):
    """Interpolate the signed tone response before quantizing at the YC input."""
    enc = np.sign(linear) * np.interp(np.abs(linear) * 65535.0, np.arange(len(curve_u16)), curve_u16)
    return yc_output(enc, chroma)


def build_look_table(chroma, curve_u16, tone_lin, k=K_LINEAR, hues=144, sats=49, levels=128):
    """3D ProfileLookTable (DNG 51108=1, sRGB V) combining chroma suppression and tone pre-inversion."""
    m = srgb_to_prophoto()
    m_inv = np.linalg.inv(m)
    v, h, s = np.meshgrid(np.linspace(0.0, 1.0, levels), np.arange(hues) / hues,
                          np.linspace(0.0, 1.0, sats), indexing="ij")
    v[0] = 1e-4
    rgb_lrc = hsv_to_rgb(np.stack((h, s, srgb_decode(v)), axis=-1))
    lin_s = (rgb_lrc / k) @ m_inv.T
    out_lin_s = srgb_decode(om_output(lin_s, curve_u16, chroma))
    q_lrc = k * invert_adobe_hp(np.clip(out_lin_s @ m.T, 0.0, 1.0), tone_lin)
    mapped = rgb_to_hsv(q_lrc)
    dh = (360.0 * (mapped[..., 0] - h) + 180.0) % 360.0 - 180.0
    dh[mapped[..., 1] < 1e-6] = 0.0
    scale = np.divide(mapped[..., 1], s, out=np.ones_like(s), where=s > 0)
    table = np.stack((dh, scale, srgb_encode(mapped[..., 2]) / v), axis=-1)
    table[:, :, 0, :2] = table[:, :, 1, :2]
    table[:, :, 0, 2] = 1.0
    return table.astype("<f4")


def write_dcp(tags):
    out = bytearray(b"IIRC" + pack("<IH", 8, len(tags)))
    payload = bytearray()
    base = 14 + 12 * len(tags)
    for key, (kind, count, raw) in sorted(tags.items()):
        out += pack("<HHI", key, kind, count)
        if len(raw) <= 4:
            out += raw.ljust(4, b"\0")
        else:
            out += pack("<I", base + len(payload))
            payload += raw + bytes(-len(raw) % 4)
    return bytes(out + bytes(4) + payload)


def encode_srational_matrix(mat, denom=1_000_000):
    fixed = np.rint(mat * denom).astype(int)
    return (10, 9, b"".join(pack("<ii", int(v), denom) for v in fixed.flat))


def build_and_audit_dcp(title, cm, fm, xy, hsm, lut):
    triple = len(cm) == 3
    lights = (255, 255, 255) if triple else (17, 21)
    require(cm.shape == fm.shape == (len(lights), 3, 3), "Invalid calibration count")
    tags = {
        50708: (2, len(MODEL) + 1, MODEL.encode("ascii") + b"\0"),
        50936: (2, len(title) + 1, title.encode("ascii") + b"\0"),
        50940: (11, xy.size, xy.tobytes()),
        50941: (4, 1, pack("<I", 3)),
        50942: (2, len(PROFILE_COPYRIGHT) + 1, PROFILE_COPYRIGHT.encode("ascii") + b"\0"),
        51110: (4, 1, pack("<I", 1)),
    }
    h, s, _ = hsm.shape
    tags[50937] = (4, 3, pack("<III", h, s, 1))
    for i, light in enumerate(lights):
        tags[(50778, 50779, 52529)[i]] = (3, 1, pack("<H", light))
        tags[(50721, 50722, 52531)[i]] = encode_srational_matrix(cm[i])
        tags[(50964, 50965, 52532)[i]] = encode_srational_matrix(fm[i])
        tags[(50938, 50939, 52537)[i]] = (11, hsm.size, hsm.tobytes())
        if triple:
            # DNG IlluminantData type 0: little-endian SHORT plus two unsigned rationals.
            x, y = np.rint(ANCHORS[i] * 1_000_000).astype(int)
            tags[52533 + i] = (7, 18, pack("<HIIII", 0, x, 1_000_000, y, 1_000_000))
    lv, lh, ls, _ = lut.shape
    tags[50981] = (4, 3, pack("<III", lh, ls, lv))
    tags[50982] = (11, lut.size, lut.tobytes())
    tags[51108] = (4, 1, pack("<I", 1))
    out = write_dcp(tags)

    # Independent tag & clean-room audit via tifffile.
    require(out[:8] == b"IIRC\x08\0\0\0", "Invalid DCP header")
    require(b"com.adobe" not in out.lower() and b"adobe systems" not in out.lower(),
            "Unexpected third-party signature/copyright in DCP")
    with tf.FileHandle(io.BytesIO(out)) as fh:
        fh.seek(8)
        chk = tf.read_tags(fh, "<", 4, tf.TIFF.TAGS)[0]
    require(chk["UniqueCameraModel"] == MODEL and chk["ProfileName"] == title, "Identity mismatch")
    require(chk["ProfileCopyright"] == PROFILE_COPYRIGHT, "Copyright mismatch")
    require("ProfileCalibrationSignature" not in chk and "BaselineExposureOffset" not in chk,
            "Unexpected optional tag present")
    require(chk["DefaultBlackRender"] == 1 and chk["ProfileLookTableEncoding"] == 1, "Render flags")
    for i, light in enumerate(lights):
        require(chk[f"CalibrationIlluminant{i+1}"] == light, "Illuminant mismatch")
        if triple:
            # Some tifffile releases do not name IlluminantData3.
            payload = chk.get(f"IlluminantData{i+1}", chk.get(str(52533 + i)))
            kind, x, dx, y, dy = unpack_from("<HIIII", payload)
            require(kind == 0 and [x/dx, y/dy] == ANCHORS[i].tolist(), "White point mismatch")
        for key, expected in (("ColorMatrix", cm[i]), ("ForwardMatrix", fm[i])):
            pairs = np.array(chk[f"{key}{i+1}"]).reshape(9, 2)
            m = (pairs[:, 0] / pairs[:, 1]).reshape(3, 3)
            np.testing.assert_allclose(m, expected, atol=5.1e-7)
            require(np.linalg.det(m) > 0.3, f"Poorly conditioned {key}")
            if key == "ForwardMatrix":
                np.testing.assert_allclose(m.sum(axis=1), SRGB_XYZ.sum(axis=1), atol=2e-6)
        np.testing.assert_array_equal(np.asarray(chk[f"ProfileHueSatMapData{i+1}"]).reshape(hsm.shape), hsm)
    xy_rd = np.asarray(chk["ProfileToneCurve"]).reshape(-1, 2)
    require(len(xy_rd) == 256 and np.all(np.diff(xy_rd[:, 0]) > 0) and np.all(np.diff(xy_rd[:, 1]) >= 0),
            "Tone curve invalid")
    np.testing.assert_array_equal(xy_rd[[0, -1]], [[0, 0], [1, 1]])
    require(tuple(chk["ProfileHueSatMapDims"]) == (*hsm.shape[:2], 1), "HueSatMap dims")
    require(tuple(chk["ProfileLookTableDims"]) == (lh, ls, lv), "LookTable dims")
    require(np.isfinite(lut).all() and (lut[..., 1:] >= 0).all() and (lut[:, :, 0, 2] == 1).all(),
            "Invalid LookTable")
    np.testing.assert_array_equal(np.asarray(chk["ProfileLookTableData"]).reshape(lut.shape), lut)
    return out, sorted(chk.keys())


def evaluate_look_table(srgb, lut, xy, chroma, curve_u16, k=K_LINEAR):
    """Simulate the LookTable and a natural cubic ProfileToneCurve, excluding upstream stages."""
    m = srgb_to_prophoto()
    m_inv = np.linalg.inv(m)
    spline = CubicSpline(xy[:, 0], xy[:, 1], bc_type="natural")
    lv, lh, ls, _ = lut.shape
    lut_pad = np.concatenate([lut, lut[:, 0:1]], axis=1)
    hsv = rgb_to_hsv((srgb * k) @ m.T)
    hsv[:, 2] = srgb_encode(hsv[:, 2])
    q_idx = hsv[:, [2, 0, 1]].T * np.array([lv - 1, lh, ls - 1])[:, None]
    mod = np.stack([map_coordinates(lut_pad[..., i], q_idx, order=1, mode="nearest") for i in range(3)], axis=1)
    hsv[:, 0] = (hsv[:, 0] + mod[:, 0] / 360.0) % 1.0
    hsv[:, 1:] = np.clip(hsv[:, 1:] * mod[:, 1:], 0.0, 1.0)
    hsv[:, 2] = srgb_decode(hsv[:, 2])
    mapped = apply_adobe_hp(hsv_to_rgb(hsv), lambda u: spline(u).clip(0.0, 1.0))
    out_dcp = srgb_encode((mapped @ m_inv.T).clip(0.0, 1.0))
    out_om = om_output(srgb, curve_u16, chroma)
    err = np.abs(out_dcp - out_om).max(axis=1) * 255.0
    de = deltaE_ciede2000(rgb2lab(out_om), rgb2lab(out_dcp))
    require(np.isfinite(de).all(), "Non-finite LookTable simulation")
    return dict(samples=len(srgb),
                err_8bit_p50_95_99_100=np.percentile(err, [50, 95, 99, 100]).tolist(),
                deltaE00_p50_95_99=np.percentile(de, [50, 95, 99]).tolist())


def verify_100k(lut, xy, chroma, curve_u16, k=K_LINEAR):
    rng = np.random.default_rng(300)
    srgb = rng.random((100000, 3))
    srgb *= srgb_decode(rng.random((len(srgb), 1))) / srgb.max(-1, keepdims=True)
    stats = evaluate_look_table(srgb, lut, xy, chroma, curve_u16, k)
    # Stress colors with negative sRGB channels that still fit inside ProPhoto.
    edge = np.random.default_rng(301).uniform(-0.1, 1.0, (150000, 3))
    edge = edge[(edge.min(axis=1) < 0) & ((edge @ srgb_to_prophoto().T).min(axis=1) > 0)]
    stats["signed"] = evaluate_look_table(edge, lut, xy, chroma, curve_u16, k)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="E-300 ORF files (default: samples/*.ORF)")
    parser.add_argument("--dll", type=Path, default=DEFAULT_DLL, help="Path to local OlyLaurel.dll")
    parser.add_argument("--iso", type=int, choices=ISO_TABLES, default=100, help="Shadow chroma tier")
    parser.add_argument("--dual", action="store_true", help="Use A/D65 calibration for older readers")
    parser.add_argument("--name", help="Override the automatically named DCP")
    parser.add_argument("--out", type=Path, default=ROOT / "exports", help="Output directory")
    parser.add_argument("--manifest", action="store_true", help="Write local JSON manifest to extracted/")
    args = parser.parse_args()
    if not args.name:
        preset = " Dual" if args.dual else " Multi WB"
        tier = "100-200" if args.iso <= 200 else str(args.iso)
        args.name = f"{PROFILE_NAME}{preset} ISO {tier}"
    require(args.name.isascii() and Path(args.name).name == args.name, "Use a plain ASCII profile name")

    orf_paths = args.files or sorted((ROOT / "samples").glob("*.ORF"))
    require(len(orf_paths) > 0, "No E-300 ORF files found. Pass ORF paths or place them in samples/.")

    parsed, mean_mats, mean_wbs, coeff, unique_bodies = load_camera_data(orf_paths)
    curve_u16, chroma = read_om_tables(args.dll, args.iso)
    tone_lin = srgb_decode(curve_u16.astype(float) / 65535.0)
    xy, curve_stats = build_tone_curve(tone_lin)
    cm1, cm2, fm1, fm2, _, _ = fit_dng_matrices(mean_mats, mean_wbs)
    cm, fm = np.stack([cm1, cm2]), np.stack([fm1, fm2])
    if not args.dual:
        cm, fitted = fit_triple(mean_mats, mean_wbs, cm)
        fm = SRGB_XYZ @ fitted
    hsm = build_hue_sat_map(coeff)
    lut = build_look_table(chroma, curve_u16, tone_lin)

    out_bytes, tag_names = build_and_audit_dcp(args.name, cm, fm, xy, hsm, lut)
    lut_check = verify_100k(lut, xy, chroma, curve_u16)

    args.out.mkdir(parents=True, exist_ok=True)
    dcp_path = args.out / f"{args.name}.dcp"
    zip_path = args.out / f"{args.name}.zip"
    dcp_path.write_bytes(out_bytes)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(dcp_path.name, out_bytes)
    with zipfile.ZipFile(zip_path) as z:
        require(z.testzip() is None and z.read(dcp_path.name) == out_bytes, "ZIP integrity check failed")

    if args.manifest:
        meta_dir = ROOT / "extracted"
        meta_dir.mkdir(exist_ok=True)
        meta = dict(
            profile=args.name,
            iso=args.iso,
            illuminants=len(cm),
            sha256=sha256(out_bytes).hexdigest(),
            unique_camera_bodies=unique_bodies,
            inputs=[dict(file=r["file"], sha256=r["sha256"]) for r in parsed],
            tags=tag_names,
            tone_curve=curve_stats,
            chroma=asdict(chroma),
            look_table_100k=lut_check,
        )
        (meta_dir / f"{args.name}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"Built {dcp_path.name} ({len(out_bytes):,} bytes, sha256={sha256(out_bytes).hexdigest()[:16]}...)")
    print(f"ZIP:  {zip_path.name} ({zip_path.stat().st_size:,} bytes) | bodies={unique_bodies}")
    print(f"Tags: {tag_names}")
    for label, check in (("sRGB", lut_check), ("Signed", lut_check["signed"])):
        print(f"{label} ({check['samples']}): dE00 p50/95/99 = {np.round(check['deltaE00_p50_95_99'], 4)}")


if __name__ == "__main__":
    main()
