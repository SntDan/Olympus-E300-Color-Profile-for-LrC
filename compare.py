"""Compare color-managed OM Workspace and Lightroom Classic exports for Olympus E-300.

With explicit paths, compare one OM sRGB reference to one or more LrC JPEG/TIFF
exports at 8/16/32 px and print JSON without modifying the published results.

With no arguments, align the original JPEG exports from results/ by ECC translation,
compute CIEDE2000 statistics per luminance and hue region, and write:
  - results/comparison.png  (side-by-side visual & Delta E00 heatmaps: Adobe Color vs E-300 Standard)
  - results/comparison.json (structured numeric metrics)
  - results/comparison.html (minimal interactive split-screen slider referencing the local JPEGs)
"""
import argparse
import io
import json
from pathlib import Path
from xml.etree import ElementTree

import cv2
import numpy as np
import tifffile
from PIL import Image, ImageCms
from skimage.color import deltaE_ciede2000, rgb2lab

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
BLOCK = 8
EDGE = 16

# Pairs to compare in results/: (scene_id, display_title, om_ref, [(label, lrc_file), ...])
SCENES = (
    (
        "boat",
        "Harbor Boat (ISO 100, ~5300 K)",
        "boat_om_srgb.jpg",
        (
            ("Adobe Color", "boat_lrc_adobe_color_srgb.jpg"),
            ("E-300 Standard", "boat_lrc_e300_standard_srgb.jpg"),
        ),
    ),
    (
        "snow",
        "Snow Landscape (ISO 400, ~6150 K)",
        "snow_om_srgb.jpg",
        (
            ("Adobe Color", "snow_lrc_adobe_color_srgb.jpg"),
            ("E-300 Standard", "snow_lrc_e300_standard_srgb.jpg"),
        ),
    ),
)


def develop_settings(packet):
    """Read only the relevant Camera Raw settings, excluding edit history and personal EXIF."""
    if not packet:
        return {}
    ns = {"rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#"}
    crs = "{http://ns.adobe.com/camera-raw-settings/1.0/}"
    keys = ("CameraProfile", "CameraProfileDigest", "ProcessVersion", "WhiteBalance",
            "Temperature", "Tint", "LensProfileEnable",
            "Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012", "Whites2012",
            "Blacks2012", "HasCrop", "Sharpness", "LuminanceSmoothing", "ColorNoiseReduction")
    settings = {}
    for node in ElementTree.fromstring(packet.rstrip(b"\0")).findall(".//rdf:RDF/rdf:Description", ns):
        for key in keys:
            value = node.get(crs + key, node.findtext(crs + key))
            if value is not None:
                settings[key] = value
    return settings


def read_export(path):
    """Preserve TIFF precision. Both formats use floating-point 0..255 units after alignment."""
    if path.suffix.lower() in (".tif", ".tiff"):
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            if (page.photometric != tifffile.PHOTOMETRIC.RGB or page.samplesperpixel != 3
                    or page.planarconfig != 1 or page.dtype not in (np.uint8, np.uint16)
                    or page.tags.valueof(274, 1) != 1):
                raise ValueError(f"Expected upright, interleaved 8/16-bit RGB TIFF: {path}")
            profile = page.tags.valueof(34675)
            xmp = page.tags.valueof(700)
            exif = page.tags.valueof(34665, {})
            capture = exif.get("DateTimeOriginal") if isinstance(exif, dict) else None
            rgb = page.asarray()
    else:
        with Image.open(path) as image:
            exif = image.getexif()
            if image.format != "JPEG" or exif.get(274, 1) != 1:
                raise ValueError(f"Expected an upright JPEG or TIFF: {path}")
            profile = image.info.get("icc_profile")
            xmp = image.info.get("xmp")
            capture = exif.get_ifd(34665).get(36867)
            rgb = np.asarray(image.convert("RGB"))
    if not profile:
        raise ValueError(f"Missing embedded ICC profile: {path}")
    icc = ImageCms.ImageCmsProfile(io.BytesIO(profile))
    desc = ImageCms.getProfileName(icc).strip()
    if "srgb" not in desc.lower():
        if rgb.dtype != np.uint8:
            raise ValueError(f"Export 16-bit TIFF in sRGB, found {desc} in {path}")
        converted = ImageCms.profileToProfile(
            Image.fromarray(rgb), icc, ImageCms.createProfile("sRGB"),
            renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
        )
        rgb = np.asarray(converted)
    meta = dict(path=path.name, size=list(rgb.shape[1::-1]), icc=desc, bits=rgb.dtype.itemsize * 8)
    settings = develop_settings(xmp)
    if settings:
        meta["develop"] = settings
    if rgb.dtype == np.uint16:
        rgb = rgb.astype(np.float32) / 257.0
    return rgb, meta, capture


def align_images(base, target):
    """Estimate translation on luminance. Quantize only the ECC registration inputs."""
    if base.shape != target.shape:
        raise ValueError("Both exports must have the same dimensions")

    def gray(x):
        return cv2.convertScaleAbs(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY))

    a, b = gray(base), gray(target)
    m = np.eye(2, 3, dtype=np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 25, 1e-6)
    for scale in (4, 1):
        m[:, 2] /= scale
        score, m = cv2.findTransformECC(
            a[::scale, ::scale].copy(), b[::scale, ::scale].copy(),
            m, cv2.MOTION_TRANSLATION, criteria,
        )
        m[:, 2] *= scale
    if score < 0.90 or abs(m[:, 2]).max() > 64:
        raise ValueError(f"ECC alignment failed: score={score:.4f}, shift={m[:, 2]}")
    aligned = cv2.warpAffine(
        target.astype(np.float32, copy=False), m, a.shape[::-1],
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
    )
    return aligned, dict(dx=float(m[0, 2]), dy=float(m[1, 2]), correlation=float(score))


def downsample_blocks(rgb, edge=EDGE, block=BLOCK):
    x = rgb[edge:-edge, edge:-edge]
    h, w = x.shape[0] // block, x.shape[1] // block
    if min(h, w) < 1:
        raise ValueError("Image too small after alignment crop")
    x = x[:h * block, :w * block].astype(np.float32, copy=False)
    return cv2.resize(x, (w, h), interpolation=cv2.INTER_AREA) / 255.0


def measure(ref, test):
    """Compute CIEDE2000 and CIELab/LCh deltas by luminance and hue group."""
    a, b = rgb2lab(ref), rgb2lab(test)
    de = deltaE_ciede2000(a, b)
    light, u, v = a.transpose(2, 0, 1)
    chroma = np.hypot(u, v)
    dc = np.hypot(b[..., 1], b[..., 2]) - chroma
    dh = (np.degrees(np.arctan2(b[..., 2], b[..., 1]) - np.arctan2(v, u)) + 180.0) % 360.0 - 180.0
    diff = b - a
    equal_l = b.copy()
    equal_l[..., 0] = light
    color_de = deltaE_ciede2000(a, equal_l)

    groups = {
        "Overall": light >= 0,
        "Shadows": light < 30,
        "Midtones": (light >= 30) & (light < 70),
        "Highlights": light >= 70,
        "Near-Neutral": chroma < 8,
        "Chromatic": chroma >= 15,
    }
    peak = ref.max(axis=-1)
    groups["Low Peak (<7.8%)"] = peak < 5120 / 65535
    groups["High Peak (>71.9%)"] = peak > 47104 / 65535
    hue = cv2.cvtColor(ref, cv2.COLOR_RGB2HSV)[..., 0]
    for i, name in enumerate(("Red", "Yellow", "Green", "Cyan", "Blue", "Magenta")):
        groups[name] = (chroma >= 15) & (((hue - i * 60 + 30) % 360) < 60)

    result = {}
    for name, mask in groups.items():
        count = int(mask.sum())
        if count == 0 or (count < 50 and name != "Overall"):
            continue
        selected = de[mask]
        dl, da, db = np.median(diff[mask], axis=0)
        entry = dict(
            n=count,
            mean=float(selected.mean()),
            median=float(np.median(selected)),
            p90=float(np.percentile(selected, 90)),
            p99=float(np.percentile(selected, 99)),
            percent_over_2=float(100 * np.mean(selected > 2)),
            dL=float(dl),
            da=float(da),
            db=float(db),
            dC=float(np.median(dc[mask])),
            equal_L_median=float(np.median(color_de[mask])),
        )
        if np.all(chroma[mask] >= 15):
            entry["dh_degrees"] = float(np.median(dh[mask]))
        result[name] = entry
    return result


def save_overview(rows, dst):
    """Render side-by-side OM vs LrC previews and CIEDE2000 heatmaps."""
    import matplotlib.pyplot as plt

    plt.style.use("default")
    plt.rcParams.update({"font.family": "Arial", "font.weight": "bold", "axes.labelweight": "bold",
                         "axes.titleweight": "bold", "mathtext.default": "bf",
                         "axes.linewidth": 1.2, "legend.frameon": False})
    fig, axes = plt.subplots(len(rows), 3, figsize=(14, 3.6 * len(rows) + 0.7), squeeze=False)
    fig.subplots_adjust(left=0.015, right=0.985, top=1 - 0.45 / fig.get_figheight(),
                        bottom=0.62 / fig.get_figheight(), wspace=0.03, hspace=0.20)
    for ax, (ref, test, scene_title, label) in zip(axes, rows):
        ax[0].imshow(ref)
        ax[1].imshow(test)
        de = deltaE_ciede2000(rgb2lab(ref), rgb2lab(test))
        heat = ax[2].imshow(de, cmap="magma", vmin=0, vmax=6, interpolation="nearest")
        titles = (
            f"OM Workspace · {scene_title}",
            f"Lightroom Classic · {label}",
            f"Delta E00 Heatmap (median {np.median(de):.2f}, P90 {np.percentile(de, 90):.2f})",
        )
        for a, title in zip(ax, titles):
            a.set_title(title, fontsize=11.5, pad=6)
            a.axis("off")
    cbar_ax = fig.add_axes([0.67, 0.30 / fig.get_figheight(), 0.30, 0.13 / fig.get_figheight()])
    fig.colorbar(heat, cax=cbar_ax, orientation="horizontal", extend="max", ticks=range(7))
    fig.text(
        0.015, 0.25 / fig.get_figheight(),
        "Brighter heatmap = larger CIEDE2000 color difference vs. OM Workspace sRGB export (8x8 blocks, no exposure/WB fitting).",
        fontsize=10,
    )
    fig.savefig(dst, dpi=110, metadata={"Software": None})
    plt.close(fig)


def compare_pair(base, source, src_time, lrc_path, blocks):
    target, meta, tgt_time = read_export(lrc_path)
    if src_time and tgt_time and src_time != tgt_time:
        raise ValueError(f"Capture timestamp mismatch: {lrc_path}")
    aligned, shift = align_images(base, target)
    margin = max(abs(shift["dx"]), abs(shift["dy"])) + 2
    edge = shift["edge"] = max(EDGE, int(np.ceil(margin / EDGE)) * EDGE)
    scales = {}
    for block in blocks:
        ref = downsample_blocks(base, edge, block)
        test = downsample_blocks(aligned, edge, block)
        scales[str(block)] = measure(ref, test)
    return dict(source=source, export=meta, align=shift, scales=scales), (ref, test)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="OM reference followed by Lightroom exports")
    args = parser.parse_args()
    if args.files:
        if len(args.files) < 2:
            parser.error("Pass an OM reference and at least one Lightroom export")
        source = read_export(args.files[0])
        rows = [compare_pair(*source, p, (8, 16, 32))[0] for p in args.files[1:]]
        print(json.dumps(rows, indent=2, allow_nan=False))
        return

    results, plots = [], []
    for scene_id, title, om_name, targets in SCENES:
        om_path = RESULTS / om_name
        if not om_path.exists():
            continue
        base, source, src_time = read_export(om_path)
        for label, lrc_name in targets:
            lrc_path = RESULTS / lrc_name
            if not lrc_path.exists():
                continue
            row, images = compare_pair(base, source, src_time, lrc_path, (BLOCK,))
            stats = row.pop("scales")[str(BLOCK)]
            plots.append((*images, title, label))
            results.append(dict(scene=scene_id, title=title, label=label, **row, stats=stats))
            ov = stats["Overall"]
            print(f"{scene_id:5s} | {label:15s} | med={ov['median']:.3f} p90={ov['p90']:.3f} dL={ov['dL']:+.2f} eqL={ov['equal_L_median']:.3f}")

    if not results:
        raise ValueError(f"No matching OM / LrC export pairs found in {RESULTS}")

    save_overview(plots, RESULTS / "comparison.png")
    (RESULTS / "comparison.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    template = (ROOT / "viewer.html").read_text(encoding="utf-8")
    html = template.replace("/*DATA*/[]", json.dumps(results).replace("</", "<\\/"))
    (RESULTS / "comparison.html").write_text(html, encoding="utf-8")
    print(f"Wrote {RESULTS / 'comparison.png'}, comparison.json, comparison.html")


if __name__ == "__main__":
    main()
