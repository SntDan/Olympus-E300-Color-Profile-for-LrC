"""Regression tests that do not require local ORFs or OM Workspace."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import ImageCms
import tifffile

import build_profile as bp
import compare
from check_white_balance import transition_points
import white_balance as wb


class ColorTests(unittest.TestCase):
    def test_signed_yc_and_rounding(self):
        # Includes both chroma limits and negative intermediate values.
        rgb = [[0, 0, 0], [0, 2313, 0], [65535, -65535, 65535], [-50000, 20000, 60000],
               [60000, 20000, -100], [2048, 1111, 987], [5000, 3200, 1234]]
        expected = [[0, 0, 0], [928, 1657, 927], [39478, 0, 49896], [0, 14885, 54473],
                    [56998, 20937, 2817], [1542, 1309, 1278], [4951, 3208, 1298]]
        params = bp.ChromaParams(5120, -256, 47104, 128)
        np.testing.assert_array_equal(bp.yc_output(rgb, params) * 65535, expected)

    def test_illuminant_weights(self):
        np.testing.assert_allclose(wb.weights(wb.ANCHORS, wb.ANCHORS), np.eye(3))
        coords = wb.white_coordinates(wb.ANCHORS)
        np.testing.assert_allclose(coords, [[.58, -.29], [.10, -.47], [.09, .65]], atol=.0001)
        np.testing.assert_allclose(wb.weights(wb.D50[None], wb.ANCHORS).sum(), 1)

    def test_white_balance_transitions(self):
        gains = np.array([[300, 500], [400, 400], [500, 300]])
        points, nearest = transition_points(gains)
        self.assertEqual(points.shape, (40, 2))
        np.testing.assert_array_equal(np.bincount(nearest), [10, 20, 10])
        self.assertFalse(np.any(np.all(points[:, None] == gains, axis=2)))
        # Identity transforms recover the supplied neutral exactly.
        cm = np.tile(np.eye(3), (3, 1, 1))
        xy, weights = wb.solve_white(points, cm, wb.ANCHORS)
        np.testing.assert_allclose(wb.xyz(xy)[:, [0, 2]], 256 / points)
        np.testing.assert_allclose(weights.sum(axis=1), 1)
        self.assertTrue((weights >= 0).all())

    def test_dual_and_triple_roundtrip(self):
        # Use the original DCP to exercise both tag sets without a vendor DLL.
        tags = bp.read_ifd((bp.ROOT / "profiles/E-300 Standard.dcp").read_bytes(), 8)

        def matrix(key):
            pairs = np.frombuffer(tags[key][2], "<i4").reshape(3, 3, 2)
            return pairs[..., 0] / pairs[..., 1]

        cm = np.stack([matrix(50721), matrix(50722)])
        fm = np.stack([matrix(50964), matrix(50965)])
        xy = np.frombuffer(tags[50940][2], "<f4").reshape(-1, 2)
        hsm = np.frombuffer(tags[50938][2], "<f4").reshape(360, 33, 3)
        lut = np.frombuffer(tags[50982][2], "<f4").reshape(64, 144, 49, 3)
        for count in (2, 3):
            if count == 3:
                cm = np.stack([*cm, cm.mean(axis=0)])
                fm = np.stack([*fm, fm.mean(axis=0)])
            data, _ = bp.build_and_audit_dcp("Test", cm, fm, xy, hsm, lut)
            result = bp.read_ifd(data, 8)
            for tag in (52529, 52531, 52532, 52533, 52534, 52535, 52537):
                self.assertEqual(tag in result, count == 3)

    def test_tiff_preserves_low_bits(self):
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        rgb = np.arange(96 * 64 * 3, dtype=np.uint16).reshape(96, 64, 3)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ramp.tif"
            tifffile.imwrite(path, rgb, photometric="rgb", iccprofile=icc)
            image, meta, _ = compare.read_export(path)
        self.assertEqual(meta["bits"], 16)
        np.testing.assert_array_equal(np.rint(image * 257), rgb)


if __name__ == "__main__":
    unittest.main()
