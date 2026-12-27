"""The proposed inventory cannot implicitly absorb changes in a developer worker."""
import json
from pathlib import Path
import tempfile
import unittest

import check_s2_product_sources as review


class ProductSources(unittest.TestCase):
    def test_inventory_matches_reviewed_setup_dependencies(self):
        self.assertEqual(review.check(), {'sources': 59, 'replace': 14, 'exclude': 6})

    def test_extra_missing_or_changed_worker_bytes_require_review(self):
        lock = json.loads((review.TOOLS / 's2/recipes/product_sources_v1.json').read_bytes())
        worker = review.developer.gpu_files(review.developer.files())
        for case in ('extra', 'missing', 'changed'):
            with self.subTest(case=case):
                altered = dict(worker)
                if case == 'extra':
                    altered['tools/preview.py'] = b'# invented preview\n'
                elif case == 'missing':
                    del altered['tools/s2/s2_checks.py']
                else:
                    altered['tools/s2/s2_setup.py'] = b'# changed entry point\n'
                with self.assertRaisesRegex(ValueError, 'Developer sources changed'):
                    review.check_inventory(lock, altered)

    def test_changed_manifest_is_rejected_before_loading_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 's2/recipes/product_sources_v1.json'
            path.parent.mkdir(parents=True)
            path.write_text('{"sources":["invented_preview.py"]}', encoding='ascii')
            with self.assertRaisesRegex(ValueError, 'Unexpected product source review'):
                review.check(Path(temp))
