"""Synthetic, CPU-only bonnet texture and sidecar preservation regressions."""

import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image

import shadow_bonnet_texture as texture

KEY = (17, texture.BONNET_SIZE)
OTHER_KEY = (12000, texture.BONNET_SIZE)


def gradient(scale=1):
    yy, xx = np.mgrid[:35 * scale, :65 * scale]
    image = np.empty((35 * scale, 65 * scale, 4), dtype=np.uint8)
    image[:, :, 0] = np.rint(120 + xx / scale + yy / scale)
    image[:, :, 1] = np.rint(15 + yy / scale)
    image[:, :, 2] = np.rint(5 + xx / scale)
    image[:, :, 3] = (xx * 7 + yy * 11) % 256
    return image


def marked(scale=1):
    image = gradient(scale)
    image[texture.repair_mask(image.shape[1], image.shape[0]), :3] = (12, 8, 4)
    return image


def write_pair(scrm, *, scale=1, records=None, header=None, image=None):
    width, height = 180 * scale, 60 * scale
    if records is None:
        records = [(*KEY, 8 * scale, 8 * scale, 65 * scale, 35 * scale),
                   (*OTHER_KEY, 98 * scale, 8 * scale, 65 * scale, 35 * scale)]
    if header is None:
        header = (b'SCHD', 1, scale, width, height, len(records))
    if image is None:
        image = np.empty((height, width, 4), dtype=np.uint8)
        image[:] = (40, 35, 29, 251)
        image[8 * scale:43 * scale, 8 * scale:73 * scale] = marked(scale)
        image[8 * scale:43 * scale, 98 * scale:163 * scale] = gradient(scale)
    png, binary = texture._sidecars(scrm)
    Image.fromarray(image).save(png)
    binary.write_bytes(struct.pack('<4s5I', *header)
                       + b''.join(struct.pack('<6I', *record) for record in records))
    return png, binary, image


class TextureTests(unittest.TestCase):
    def test_mask_is_same_local_silhouette_at_source_and_hd_sizes(self):
        for scale, count in ((1, 144), (4, 2324)):
            mask = texture.repair_mask(65 * scale, 35 * scale)
            self.assertEqual(mask.dtype, np.dtype(bool))
            self.assertEqual(int(mask.sum()), count)
            self.assertFalse(mask[:4 * scale].any())
            self.assertFalse(mask[22 * scale:].any())
            self.assertFalse(mask[:, :32 * scale].any())
            edge = int(np.floor(206 / 256 * 65 * scale - .5))
            self.assertFalse(mask[:, edge:edge + 2].any())
            self.assertTrue(mask[6 * scale:8 * scale, 55 * scale:59 * scale].all())
        self.assertEqual(texture.repair_mask(78, 42).shape, (42, 78))

    def test_mask_rejects_bad_dimensions_and_aspect(self):
        for dimensions in ((0, 0), (65, 36), (64, 35), (65., 35), (True, 35), (1105, 595)):
            with self.subTest(dimensions=dimensions), self.assertRaises(ValueError):
                texture.repair_mask(*dimensions)

    def test_harmonic_extension_retains_gradients_without_global_edits(self):
        original = marked()
        before = original.copy()
        clean, mask = texture.clean_texture(original)
        expected = gradient()
        np.testing.assert_array_equal(original, before)
        np.testing.assert_array_equal(clean[~mask], before[~mask])
        np.testing.assert_array_equal(clean[:, :, 3], before[:, :, 3])
        np.testing.assert_allclose(clean[mask, :3], expected[mask, :3], atol=1)
        self.assertGreater(int(np.ptp(clean[mask, 0])), 5)
        self.assertFalse(np.shares_memory(clean, original))

    def test_hd_cleanup_is_deterministic_and_idempotent(self):
        original = marked(4)
        first, mask = texture.clean_texture(original)
        second, second_mask = texture.clean_texture(first)
        np.testing.assert_array_equal(second, first)
        np.testing.assert_array_equal(mask, second_mask)
        np.testing.assert_array_equal(first[~mask], original[~mask])
        np.testing.assert_array_equal(first[:, :, 3], original[:, :, 3])
        np.testing.assert_allclose(first[mask, :3], gradient(4)[mask, :3], atol=1)

    def test_texture_validates_rgba_and_convergence(self):
        for image in (np.zeros((35, 65, 3), np.uint8), np.zeros((35, 65, 4), float),
                      np.zeros((0, 65, 4), np.uint8)):
            with self.assertRaises(ValueError):
                texture.clean_texture(image)
        with mock.patch.object(texture, '_MAX_ITERATIONS', 0), self.assertRaises(ValueError):
            texture.clean_texture(marked())

    def test_atlas_uses_linear_stride_and_exact_allowed_addresses(self):
        base = 231  # The 65-pixel tile crosses a physical 256-wide row boundary.
        atlas = np.full((10000, 4), 177, dtype=np.uint8)
        addresses = base + np.arange(35)[:, None] * 256 + np.arange(65)
        atlas[addresses] = marked()
        before = atlas.copy()
        clean, allowed = texture.clean_atlas(atlas, iter([(base, texture.BONNET_SIZE)] * 2))
        expected, mask = texture.clean_texture(marked())
        np.testing.assert_array_equal(clean[addresses], expected)
        np.testing.assert_array_equal(allowed, np.sort(addresses[mask]))
        untouched = np.ones(len(atlas), bool)
        untouched[allowed] = False
        np.testing.assert_array_equal(clean[untouched], before[untouched])
        np.testing.assert_array_equal(clean[:, 3], before[:, 3])
        np.testing.assert_array_equal(atlas, before)
        empty, no_addresses = texture.clean_atlas(atlas, [])
        self.assertEqual(len(no_addresses), 0)
        self.assertFalse(np.shares_memory(empty, atlas))

    def test_atlas_rejects_invalid_keys_bounds_and_overlapping_tiles(self):
        atlas = np.full((12000, 4), 255, dtype=np.uint8)
        for keys in ([(-1, texture.BONNET_SIZE)], [(0, 0)], [(2**32, texture.BONNET_SIZE)],
                     [(5000, texture.BONNET_SIZE)], [(0, texture.BONNET_SIZE), (1, texture.BONNET_SIZE)],
                     [(1,)], [(1.0, texture.BONNET_SIZE)]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                texture.clean_atlas(atlas, keys)
        with self.assertRaises(ValueError):
            texture.clean_atlas(atlas.astype(float), [KEY])


class SidecarTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.source = self.root / 'source.scrm'
        self.destination = self.root / 'candidate.scrm'

    def test_repair_preserves_source_binary_alpha_and_every_other_pixel(self):
        source_png, source_bin, original = write_pair(self.source, scale=4)
        old_png, old_bin = source_png.read_bytes(), source_bin.read_bytes()
        metrics = texture.repair_hd_sidecars(self.source, self.destination, [KEY])
        destination_png, destination_bin = texture._sidecars(self.destination)
        self.assertEqual(metrics['status'], 'repaired')
        self.assertEqual(metrics['allowed_pixels'], 2324)
        self.assertEqual(source_png.read_bytes(), old_png)
        self.assertEqual(source_bin.read_bytes(), old_bin)
        self.assertEqual(destination_bin.read_bytes(), old_bin)
        with Image.open(destination_png) as image:
            result = np.array(image)
        expected, mask = texture.clean_texture(original[32:172, 32:292])
        np.testing.assert_array_equal(result[32:172, 32:292], expected)
        allowed = np.zeros(original.shape[:2], dtype=bool)
        allowed[32:172, 32:292] = mask
        np.testing.assert_array_equal(result[~allowed], original[~allowed])
        np.testing.assert_array_equal(result[:, :, 3], original[:, :, 3])
        self.assertFalse(list(self.root.glob('*.tmp')))

    def test_replacing_destination_hardlinks_never_mutates_source(self):
        source_png, source_bin, _ = write_pair(self.source)
        original_png, original_bin = source_png.read_bytes(), source_bin.read_bytes()
        destination_png, destination_bin = texture._sidecars(self.destination)
        os.link(source_png, destination_png)
        os.link(source_bin, destination_bin)
        texture.repair_hd_sidecars(self.source, self.destination, [KEY])
        self.assertEqual(source_png.read_bytes(), original_png)
        self.assertEqual(source_bin.read_bytes(), original_bin)
        self.assertNotEqual(destination_png.read_bytes(), original_png)
        self.assertEqual(destination_bin.read_bytes(), original_bin)

    def test_inplace_requires_explicit_flag_then_second_repair_is_noop(self):
        source_png, source_bin, _ = write_pair(self.source)
        original_png, original_bin = source_png.read_bytes(), source_bin.read_bytes()
        with self.assertRaises(ValueError):
            texture.repair_hd_sidecars(self.source, self.source, [KEY])
        self.assertEqual(source_png.read_bytes(), original_png)
        texture.repair_hd_sidecars(self.source, self.source, [KEY], allow_inplace=True)
        repaired = source_png.read_bytes()
        metrics = texture.repair_hd_sidecars(self.source, self.source, [KEY])
        self.assertEqual(metrics['status'], 'unchanged')
        self.assertEqual(source_png.read_bytes(), repaired)
        self.assertEqual(source_bin.read_bytes(), original_bin)

    def test_no_hd_is_optional_but_one_missing_is_an_error(self):
        self.assertEqual(texture.repair_hd_sidecars(self.source, self.destination, [KEY])['status'], 'no_hd')
        png, binary, _ = write_pair(self.source)
        png.unlink()
        with self.assertRaises(ValueError):
            texture.repair_hd_sidecars(self.source, self.destination, [KEY])
        binary.unlink()
        png.write_bytes(b'not a PNG')
        with self.assertRaises(ValueError):
            texture.repair_hd_sidecars(self.source, self.destination, [KEY])

    def test_bad_header_record_count_and_png_dimensions_never_write_destination(self):
        png, binary, _ = write_pair(self.source)
        correct = binary.read_bytes()
        variants = [b'SCHD', b'FAIL' + correct[4:], correct[:-1], correct + b'x']
        for offset, value in ((4, 2), (8, 0), (12, 0), (12, 181), (20, 0), (20, 8192)):
            variant = bytearray(correct)
            struct.pack_into('<I', variant, offset, value)
            variants.append(bytes(variant))
        for variant in variants:
            with self.subTest(header=variant[:24]):
                binary.write_bytes(variant)
                with self.assertRaises(ValueError):
                    texture.repair_hd_sidecars(self.source, self.destination, [KEY])
                self.assertFalse(texture._sidecars(self.destination)[0].exists())
        binary.write_bytes(correct)
        Image.new('RGB', (180, 60)).save(png)
        with self.assertRaises(ValueError):
            texture.repair_hd_sidecars(self.source, self.destination, [KEY])

    def test_bad_rectangles_duplicate_and_missing_keys_fail(self):
        valid = (*KEY, 8, 8, 65, 35)
        for records in ([valid, valid], [(*KEY, 179, 8, 65, 35)], [(*KEY, 8, 8, 64, 35)],
                        [(*KEY, 8, 59, 65, 35)], [(*OTHER_KEY, 8, 8, 65, 35)]):
            with self.subTest(records=records):
                write_pair(self.source, records=records)
                with self.assertRaises(ValueError):
                    texture.repair_hd_sidecars(self.source, self.destination, [KEY])
                self.assertFalse(texture._sidecars(self.destination)[0].exists())

    def test_shared_hd_mask_cannot_change_another_material(self):
        write_pair(self.source, records=[(*KEY, 8, 8, 65, 35), (*OTHER_KEY, 8, 8, 65, 35)])
        with self.assertRaisesRegex(ValueError, 'aliases'):
            texture.repair_hd_sidecars(self.source, self.destination, [KEY])
        self.assertFalse(texture._sidecars(self.destination)[0].exists())

    def test_empty_keys_copy_valid_pair_without_pixel_changes(self):
        png, binary, original = write_pair(self.source)
        metrics = texture.repair_hd_sidecars(self.source, self.destination, [])
        self.assertEqual(metrics['status'], 'unchanged')
        self.assertEqual(metrics['changed_pixels'], 0)
        destination_png, destination_bin = texture._sidecars(self.destination)
        self.assertEqual(destination_bin.read_bytes(), binary.read_bytes())
        with Image.open(destination_png) as image:
            np.testing.assert_array_equal(np.array(image), original)

    def test_staging_failure_leaves_existing_pair_unchanged(self):
        write_pair(self.source)
        destination_png, destination_bin, _ = write_pair(self.destination)
        old_png, old_bin = destination_png.read_bytes(), destination_bin.read_bytes()
        stage = texture._stage

        def fail_second(path, **kwargs):
            if kwargs.get('data') is not None:
                raise OSError('synthetic binary staging failure')
            return stage(path, **kwargs)

        with mock.patch.object(texture, '_stage', side_effect=fail_second), self.assertRaises(OSError):
            texture.repair_hd_sidecars(self.source, self.destination, [KEY])
        self.assertEqual(destination_png.read_bytes(), old_png)
        self.assertEqual(destination_bin.read_bytes(), old_bin)
        self.assertFalse(list(self.root.glob('*.tmp')))


if __name__ == '__main__':
    unittest.main()
