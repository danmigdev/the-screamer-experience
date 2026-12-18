"""Sky generation checks with invented skies and a minimal atlas."""
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

import s1_sky


def track(panorama, row=3, rows=515):
    header = struct.pack("<4s8I6f", b"SCRM", 5, 3, 3, 1, 256, rows, 0, row, *([0.] * 6))
    prefix = bytes(64 + 48 * 3 + 3 * 4 + row * 256 * 4)
    rgba = np.full((256, 512, 4), 255, np.uint8)
    rgba[:, :, :3] = panorama
    return header + prefix + rgba[:, :256].tobytes() + rgba[:, 256:].tobytes()


def panorama():
    y, x = np.indices((256, 512))
    shape = np.exp(-((x - 190) / 57) ** 2 - ((y - 85) / 22) ** 2)
    source = np.full((256, 512, 3), (40, 100, 180), np.uint8)
    source[:, :, 0] += (x // 12).astype(np.uint8)
    source += np.rint(shape[:, :, None] * [135, 95, 40]).astype(np.uint8)
    source[225:, :] = (35, 18, 30)
    return source


class SkyTests(unittest.TestCase):
    def test_reads_both_tiles_in_direction_order(self):
        source = panorama()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.scrm"
            path.write_bytes(track(source))
            np.testing.assert_array_equal(s1_sky.read_sky(path), source)

    def test_missing_or_truncated_sky_is_an_error(self):
        source = panorama()
        valid = track(source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.scrm"
            for case in (valid[:12], b"NOPE" + valid[4:], track(source, row=0),
                         track(source, rows=514), valid[:-1]):
                path.write_bytes(case)
                with self.assertRaises(ValueError):
                    s1_sky.read_sky(path)

    def test_constant_sky_has_no_invented_clouds(self):
        source = np.full((256, 512, 3), (77, 123, 191), np.uint8)
        sky = s1_sky.render(source, scale=1)
        self.assertTrue(np.all(sky[:, :, :3] == source[0, 0]))

    def test_deterministic_cap_and_closed_wrap(self):
        source = panorama()
        sky = s1_sky.render(source, scale=2)
        self.assertEqual(sky.shape, (768, 1024, 4))
        self.assertTrue(np.all(sky[:, :, 3] == 255))
        np.testing.assert_array_equal(sky, s1_sky.render(source.copy(), scale=2))
        self.assertTrue(np.all(sky[0] == sky[0, 0]))
        seam = np.abs(sky[:, 0].astype(int) - sky[:, -1])
        self.assertLess(float(seam.mean()), 1)

    def test_cloud_and_horizon_keep_their_positions(self):
        source = panorama()
        core = s1_sky.render(source, scale=1)[128:, :, :3]
        self.assertGreater(float(core[80:90, 180:200, 0].mean()), 140)
        self.assertLess(float(core[80:90, 380:400, 0].mean()), 90)
        np.testing.assert_array_equal(core[224:226, 10:-10], source[224:226, 10:-10])


if __name__ == "__main__":
    unittest.main()
