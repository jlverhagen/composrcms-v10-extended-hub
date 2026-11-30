import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from build_reviewed_addons import select_addons, TAG


class ReviewedSelectionTests(unittest.TestCase):
    def setUp(self):
        self.selection = json.loads((Path(__file__).resolve().parents[1] / 'manifests/reviewed-addons.json').read_text())

    def test_default_is_complete_reviewed_set(self):
        selected = select_addons(self.selection)
        self.assertEqual(len(selected), 46)
        self.assertEqual(len({entry['id'] for entry in selected}), 46)

    def test_subset_keeps_requested_order(self):
        self.assertEqual([e['id'] for e in select_addons(self.selection, ['webdav', 'less'])], ['webdav', 'less'])

    def test_unreviewed_and_excluded_addons_rejected(self):
        for value in ['excel_support', 'nested_cpf_csv_lists', 'composr_homesite_support_credits', 'unknown']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                select_addons(self.selection, [value])

    def test_duplicate_selection_rejected(self):
        with self.assertRaises(ValueError):
            select_addons(self.selection, ['less', 'less'])

    def test_excluded_entry_cannot_be_added_to_config(self):
        self.selection['addons'].append({'id': 'excel_support', 'name': 'Excluded'})
        with self.assertRaises(ValueError):
            select_addons(self.selection)

    def test_release_tag_validation(self):
        self.assertIsNotNone(TAG.fullmatch('addons-2026.11.1-alpha.26'))
        self.assertIsNone(TAG.fullmatch('addons-2026x11x1-alpha.26'))
        self.assertIsNone(TAG.fullmatch('addons-2026.11.1-alpha.26/../bad'))


if __name__ == '__main__':
    unittest.main()
