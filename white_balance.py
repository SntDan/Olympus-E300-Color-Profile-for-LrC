"""Fit one DNG 1.6 triple-illuminant profile to the E-300 WB preset bank.

The three xy values are interpolation anchors, not measurements of physical lamps.
Weights follow the temperature/tint metric of Adobe DNG SDK 1.7.1.
"""
import numpy as np

# Wide triangle in (1500/K, tint/200) space, approximately
# (0.58, -0.29), (0.10, -0.47), (0.09, +0.65). Keeping the daylight
# presets away from the vertices avoids flattening their interpolation.
ANCHORS = np.array([[0.437027, 0.357217], [0.285746, 0.240420], [0.223757, 0.305035]])
D50 = np.array([0.3457, 0.3585])

# Robertson isotemperature lines (Wyszecki & Stiles, Color Science, 2nd ed.,
# p. 228). Use the historical 325 mired u=0.24702 for DNG compatibility.
# Each row is mired, CIE 1960 u, v, isotemperature slope.
LINES = np.array([
    [0,.18006,.26352,-.24341], [10,.18066,.26589,-.25479],
    [20,.18133,.26846,-.26876], [30,.18208,.27119,-.28539],
    [40,.18293,.27407,-.30470], [50,.18388,.27709,-.32675],
    [60,.18494,.28021,-.35156], [70,.18611,.28342,-.37915],
    [80,.18740,.28668,-.40955], [90,.18880,.28997,-.44278],
    [100,.19032,.29326,-.47888], [125,.19462,.30141,-.58204],
    [150,.19962,.30921,-.70471], [175,.20525,.31647,-.84901],
    [200,.21142,.32312,-1.0182], [225,.21807,.32909,-1.2168],
    [250,.22511,.33439,-1.4512], [275,.23247,.33904,-1.7298],
    [300,.24010,.34308,-2.0637], [325,.24702,.34655,-2.4681],
    [350,.25591,.34951,-2.9641], [375,.26400,.35200,-3.5814],
    [400,.27218,.35407,-4.3633], [425,.28039,.35577,-5.3762],
    [450,.28863,.35714,-6.7262], [475,.29685,.35823,-8.5955],
    [500,.30505,.35907,-11.324], [525,.31320,.35968,-15.628],
    [550,.32129,.36011,-23.325], [575,.32931,.36038,-40.770],
    [600,.33724,.36051,-116.45],
])


def white_coordinates(xy):
    """Map N xy whites to scaled inverse temperature and tint."""
    x, y = xy.T
    uv = np.column_stack([2*x, 3*y]) / (1.5 - x + 6*y)[:, None]
    mired, u, v, slope = LINES.T
    unit = np.column_stack([np.ones_like(slope), slope]) / np.hypot(1, slope)[:, None]
    dist = (uv[:, 1, None] - v) * unit[:, 0] - (uv[:, 0, None] - u) * unit[:, 1]
    # Bracket the first crossing, limiting the search to the tabulated range.
    right = np.argmax(np.column_stack([dist[:, 1:-1] <= 0, np.ones(len(xy), bool)]), axis=1) + 1
    left = right - 1
    rows = np.arange(len(xy))
    a, b = dist[rows, left], dist[rows, right]
    frac = np.divide(a, a-b, out=np.ones_like(a), where=(left > 0) & (a != b)).clip(0, 1)

    def interpolate(values):
        return values[left] + frac[:, None] * (values[right] - values[left])

    normal = interpolate(unit)
    offset = uv - interpolate(LINES[:, 1:3])
    tint = -3000 * (offset * normal).sum(axis=1) / np.linalg.norm(normal, axis=1)
    r = mired[left] + frac * (mired[right] - mired[left])
    return np.column_stack([np.minimum(0.0015*r, 1), tint / 200])


def weights(xy, anchors=None):
    points = white_coordinates(xy)
    if anchors is None:
        # SDK calibration temperatures for standard illuminants A and D65.
        g = ((points[:, 0] - 1500/6500) / (1500/2850 - 1500/6500)).clip(0, 1)
        return np.column_stack([g, 1-g])
    delta = points[:, None, :] - white_coordinates(anchors)
    w = 1.0 / (np.sum(delta**2, axis=2) + 1e-8)
    w /= w.sum(axis=1, keepdims=True)
    w = np.maximum(w*w*(3-2*w) - 0.02, 0)
    return w / w.sum(axis=1, keepdims=True)


def xyz(xy):
    return np.column_stack([xy, 1-xy.sum(axis=1)]) / xy[:, 1, None]


def solve_white(wbs, cm, anchors=None):
    """Solve neutral -> xy as in DNG chapter 6, assuming unit AB and CC."""
    neutral = np.column_stack([256/wbs[:, 0], np.ones(len(wbs)), 256/wbs[:, 1]])
    xy = np.tile(D50, (len(wbs), 1))
    scale = (cm @ xyz(D50[None])[0]).max(axis=1)
    cm = cm / np.where(np.abs(scale-1) > 0.01, scale, 1)[:, None, None]
    cm = np.round(cm, 4)
    for _ in range(30):
        mixed = np.einsum("ni,ijk->njk", weights(xy, anchors), cm)
        pos = np.linalg.solve(mixed, neutral[..., None])[..., 0]
        new_xy = pos[:, :2] / pos.sum(axis=1, keepdims=True)
        if np.abs(new_xy - xy).sum(axis=1).max() < 1e-7:
            return new_xy, weights(new_xy, anchors)
        xy = new_xy
    raise ValueError("White balance did not converge for the supplied camera presets")


def fit_triple(matrices, wbs, dual_cm):
    """Preserve dual-profile WB coordinates, then fit color at the solved whites."""
    xy, dual_weights = solve_white(wbs, dual_cm)
    points = xyz(xy)
    # Regularize the underdetermined off-axis response towards the old CM pair.
    # D50 constraints keep the scale stable across all three CMs.
    dual_cm = dual_cm / (dual_cm @ xyz(D50[None])[0]).max(axis=1)[:, None, None]
    prior = np.stack([*dual_cm, dual_cm.mean(axis=0)]).transpose(0, 2, 1).reshape(9, 3)
    native = np.einsum("ni,ijk,nk->nj", dual_weights, dual_cm, points)
    design = (weights(xy, ANCHORS)[:, :, None] * points[:, None, :]).reshape(-1, 9)
    constraints = np.vstack([0.1*np.eye(9), np.kron(np.eye(3), xyz(D50[None]))])
    # Keep the first two transforms close near the middle of their shared edge.
    # Otherwise the neutral-to-xy iteration can oscillate at strongly negative tint.
    middle = xyz(ANCHORS[:2].mean(axis=0, keepdims=True))
    edge = 0.4 * np.kron([[1, -1, 0]], middle)
    solution = np.linalg.lstsq(np.vstack([design, constraints, edge]),
                               np.vstack([native, constraints @ prior, np.zeros((1, 3))]), rcond=None)[0]
    cm = solution.reshape(3, 3, 3).transpose(0, 2, 1).round(4)
    _, w = solve_white(wbs, cm, ANCHORS)
    # Residual weights follow ALL_PRESETS, with an emphasis on daylight and
    # the bend at 3600–4300 K. The three fluorescent presets have equal weight.
    importance = np.array([2, 1, 1.55, 1, 1.75, 1.25, 2.8, 4, 1.15, 1, 1, 1])[:, None]
    fitted = np.linalg.lstsq(w * importance, matrices.reshape(-1, 9) * importance, rcond=None)[0]
    return cm, fitted.reshape(3, 3, 3)
