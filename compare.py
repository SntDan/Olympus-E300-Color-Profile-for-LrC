"""Compare color-managed OM Workspace and Lightroom Classic exports for Olympus E-300.

Reads renamed sRGB JPEG exports from results/ (or exports/), aligns each LrC export to its
matching OM Workspace sRGB reference via ECC translation, computes CIEDE2000 statistics per
luminance and hue region, and writes:
  - results/comparison.png  (side-by-side visual & Delta E00 heatmaps: Adobe Color vs E-300 Standard)
  - results/comparison.json (structured numeric metrics)
  - results/comparison.html (minimal interactive split-screen slider referencing the local JPEGs)
"""
import io
import json
from pathlib import Path

import cv2
import numpy as np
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


def read_export(path):
    """Read an export JPEG, converting to sRGB via its embedded ICC profile if needed."""
    with Image.open(path) as image:
        exif = image.getexif()
        icc = ImageCms.ImageCmsProfile(io.BytesIO(image.info["icc_profile"]))
        desc = ImageCms.getProfileName(icc).strip()
        if exif.get(274, 1) != 1:
            raise ValueError(f"Expected upright orientation: {path}")
        rgb = image.convert("RGB")
        if "srgb" not in desc.lower():
            rgb = ImageCms.profileToProfile(
                rgb, icc, ImageCms.createProfile("sRGB"),
                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
            )
        meta = dict(
            path=path.name,
            size=list(image.size),
            icc=desc,
        )
        return np.asarray(rgb), meta, exif.get_ifd(34665).get(36867)


def align_images(base, target):
    """Estimate sub-pixel translation on luminance gradients without altering tone or color."""
    if base.shape != target.shape:
        raise ValueError("Both exports must be full original resolution")
    a = cv2.cvtColor(base, cv2.COLOR_RGB2GRAY)
    b = cv2.cvtColor(target, cv2.COLOR_RGB2GRAY)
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
        target.astype(np.float32), m, a.shape[::-1],
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
    )
    return aligned, dict(dx=float(m[0, 2]), dy=float(m[1, 2]), correlation=float(score))


def downsample_blocks(rgb, edge=EDGE):
    x = rgb[edge:-edge, edge:-edge]
    h, w = x.shape[:2]
    return cv2.resize(x.astype(np.float32), (w // BLOCK, h // BLOCK), interpolation=cv2.INTER_AREA) / 255.0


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
        if count < 50:
            continue
        selected = de[mask]
        dl, da, db = np.median(diff[mask], axis=0)
        entry = dict(
            n=count,
            mean=float(selected.mean()),
            median=float(np.median(selected)),
            p90=float(np.percentile(selected, 90)),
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

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Segoe UI", "Arial"]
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


def main():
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
            target, meta, tgt_time = read_export(lrc_path)
            if src_time and tgt_time and src_time != tgt_time:
                raise ValueError(f"Capture timestamp mismatch: {lrc_path}")
            aligned, shift = align_images(base, target)
            edge = max(EDGE, int(np.ceil((max(abs(shift["dx"]), abs(shift["dy"])) + 2) / EDGE)) * EDGE)
            shift["edge"] = edge
            ref, test = downsample_blocks(base, edge), downsample_blocks(aligned, edge)
            stats = measure(ref, test)
            plots.append((ref, test, title, label))
            results.append(dict(
                scene=scene_id,
                title=title,
                label=label,
                source=source,
                export=meta,
                align=shift,
                stats=stats,
            ))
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
