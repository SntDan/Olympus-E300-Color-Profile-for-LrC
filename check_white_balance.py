"""Compare dual and triple WB matrix error on synthetic colors for each E-300 preset.

The same ideal six-color and YC stages follow both matrix models. This isolates
WB interpolation error from LUT sampling, demosaicing and export differences.
"""
import argparse
from pathlib import Path

import numpy as np
from skimage.color import deltaE_ciede2000, rgb2lab

import build_profile as bp
from white_balance import ANCHORS, fit_triple, solve_white


def effective_matrices(wbs, cm, fm, anchors=None):
    _, weights = solve_white(wbs, cm, anchors)
    # DNG readers round and white-normalize ForwardMatrix before interpolation.
    fm = fm.round(6).round(4)
    fm *= (bp.SRGB_XYZ.sum(axis=1) / fm.sum(axis=2))[..., None]
    return np.linalg.inv(bp.SRGB_XYZ) @ np.einsum("ni,ijk->njk", weights, fm)


def compare_presets(paths, dll):
    _, matrices, wbs, coeff, _ = bp.load_camera_data(paths)
    cm1, cm2, fm1, fm2, _, _ = bp.fit_dng_matrices(matrices, wbs)
    cm = np.stack([cm1, cm2])
    fm = np.stack([fm1, fm2])
    cm3, fitted = fit_triple(matrices, wbs, cm)
    def models(gains):
        return (effective_matrices(gains, cm, fm),
                effective_matrices(gains, cm3, bp.SRGB_XYZ @ fitted, ANCHORS))

    dual, triple = models(wbs)

    # Sweep red/blue gains independently, including combinations between presets.
    grid = np.mgrid[275:570:3, 235:575:3].reshape(2, -1).T
    _, weights = solve_white(grid, cm3, ANCHORS)
    np.testing.assert_allclose(weights.sum(axis=1), 1.0, atol=1e-12)
    print(f"Converged for {len(grid)} WB gain pairs")

    curve, chroma = bp.read_om_tables(dll)
    terms = coeff[0, :, None]*bp.SAT_BASIS + coeff[1, :, None]*bp.HUE_BASIS

    def lab(linear):
        rgb = linear.clip(-1, 1)
        delta = rgb - np.sort(rgb, axis=1)[:, 1:2]
        amounts = np.concatenate([delta.clip(min=0), (-delta).clip(min=0)], axis=1)
        return rgb2lab(bp.om_output(rgb + amounts @ terms / 128, curve, chroma))

    rng = np.random.default_rng(300)
    colors = rng.random((20000, 3))
    colors *= bp.srgb_decode(rng.random((len(colors), 1))) / colors.max(axis=1, keepdims=True)
    def medians_for(camera, target, candidates):
        reference = lab(camera @ target.T)
        return np.array([np.median(deltaE_ciede2000(reference, lab(camera @ pred.T)))
                         for pred in candidates])

    rows = []
    for i, (label, _, _) in enumerate(bp.ALL_PRESETS):
        camera = colors @ np.linalg.inv(matrices[i]).T
        camera = camera[((camera >= 0) & (camera <= 1)).all(axis=1)]
        medians = medians_for(camera, matrices[i], (dual[i], triple[i]))
        rows.append(medians)
        print(f"{str(label):>8}  n={len(camera):5d}  dual={medians[0]:.4f}  triple={medians[1]:.4f}")
    split = len(bp.ILLUMINANTS)
    for label, group in (("Continuous", rows[:split]), ("Fluorescent", rows[split:]), ("All", rows)):
        a, b = np.mean(group, axis=0)
        print(f"{label} mean of preset medians: {a:.4f} -> {b:.4f}")

    # Probe 20 interior gains per interval. Nearest continuous-light preset
    # is a proxy for a discrete switch, not an OM export or exact selector.
    gains, nearest = transition_points(wbs[:split])
    predictions = models(gains)
    errors = []
    for i, pair in zip(nearest, zip(*predictions)):
        camera = colors[:1024] @ np.linalg.inv(matrices[i]).T
        camera = camera[((camera >= 0) & (camera <= 1)).all(axis=1)]
        errors.append(medians_for(camera, matrices[i], pair))
    a, b = np.mean(errors, axis=0)
    print(f"Between presets ({len(errors)} gains, nearest-preset proxy): {a:.4f} -> {b:.4f}")


def transition_points(wbs):
    """Walk between neighboring WB gains, excluding endpoints and mid-point ties."""
    points = np.linspace(wbs[:-1], wbs[1:], 22)[1:-1].reshape(-1, 2)
    nearest = np.sum((points[:, None] - wbs)**2, axis=2).argmin(axis=1)
    return points, nearest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--dll", type=Path, default=bp.DEFAULT_DLL)
    args = parser.parse_args()
    compare_presets(args.files, args.dll)
