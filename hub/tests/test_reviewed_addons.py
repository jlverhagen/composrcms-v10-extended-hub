import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from build_reviewed_addons import select_addons, TAG, check_referrals_version, referrals_compatibility


class ReviewedSelectionTests(unittest.TestCase):
    def setUp(self):
        self.selection = json.loads((Path(__file__).resolve().parents[1] / 'manifests/reviewed-addons.json').read_text())

    def test_referrals_requirements(self):
        fields = {'extended_distribution': 'composrcms-v10-extended',
                  'min_cms_version': '2026.12.1-alpha.45',
                  'extended_install_api': 'referrals-1'}
        self.assertEqual(referrals_compatibility(fields), {
            'distribution': 'composrcms-v10-extended', 'minimum': '2026.12.1-alpha.45',
            'install_api': 'referrals-1'})
        for key in fields:
            with self.assertRaises(ValueError):
                referrals_compatibility({k: v for k, v in fields.items() if k != key})
            with self.assertRaises(ValueError):
                referrals_compatibility(dict(fields, **{key: '2026.12.1-alpha.44'}))

    def test_default_is_complete_reviewed_set(self):
        selected = select_addons(self.selection)
        self.assertEqual(len(selected), 102)
        self.assertIn('member_xlsx_export', {entry['id'] for entry in selected})
        self.assertIn('addon_publish', self.selection['excluded'])
        self.assertIn('cloudinary', self.selection['excluded'])
        self.assertIn('composr_homesite', self.selection['excluded'])
        self.assertIn('community_billboard', {entry['id'] for entry in selected})
        self.assertIn('composer', {entry['id'] for entry in selected})
        self.assertEqual(len({entry['id'] for entry in selected}), 102)

    def test_subset_keeps_requested_order(self):
        self.assertEqual([e['id'] for e in select_addons(self.selection, ['webdav', 'less'])], ['webdav', 'less'])

    def test_unreviewed_and_excluded_addons_rejected(self):
        for value in ['composr_homesite', 'cloudinary', 'addon_publish', 'excel_support', 'sheet72_pack', 'nested_cpf_csv_lists', 'composr_homesite_support_credits', 'composr_release_build', 'git_status', 'performance_compile', 'stress_test', 'transcoder', 'transifex', 'twitter_feed_integration_block', 'user_sync', 'unknown']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                select_addons(self.selection, [value])

    def test_duplicate_selection_rejected(self):
        with self.assertRaises(ValueError):
            select_addons(self.selection, ['less', 'less'])

    def test_excluded_entry_cannot_be_added_to_config(self):
        for addon_id in ('composr_homesite', 'cloudinary', 'addon_publish', 'excel_support', 'composr_release_build', 'git_status', 'performance_compile', 'stress_test', 'transcoder', 'transifex', 'twitter_feed_integration_block', 'user_sync'):
            with self.subTest(addon_id=addon_id):
                selection = dict(self.selection, addons=self.selection['addons'] + [{'id': addon_id, 'name': 'Excluded'}])
                with self.assertRaises(ValueError):
                    select_addons(selection)

    def test_managed_export_contract(self):
        from build_catalogue import CATALOGUE_SCHEMA
        from jsonschema import Draft202012Validator
        from member_xlsx_export import COMPATIBILITY, DIGEST, NAME, INFO
        item = json.loads(CATALOGUE_SCHEMA.read_text())['properties']['addons']['items']
        validate = Draft202012Validator(item).is_valid
        entry = dict(id=NAME, name='Member XLSX export', version=INFO['version'],
                     license=INFO['licence'], sha256=DIGEST, extended_compatibility=COMPATIBILITY,
                     download_url='https://example.invalid/member_xlsx_export-10.x.tar',
                     cms_compatibility=dict(major=10, minimum='10.0.52'),
                     php_compatibility=dict(minimum='8.2'))
        self.assertTrue(validate(entry))
        # Keep the signed alpha.151 snapshot readable for verification and rollback.
        historical = dict(entry, version='10.01',
                          sha256='0fcc72792b3d51766c15b748cfb67694224a0319e0d6a7ab927da9ab6320a87f',
                          extended_compatibility=dict(COMPATIBILITY, minimum='2026.12.1-alpha.43',
                                                      maximum='2026.12.1-alpha.43'))
        previous = dict(entry, version='10.02',
                        sha256='1ed42f1acbf567d261d730378098acf8dd2540cd36c60f38b54e8e78fee5c221',
                        extended_compatibility=dict(COMPATIBILITY, minimum='2026.12.1-alpha.44',
                                                    maximum='2026.12.1-alpha.44'))
        self.assertTrue(validate(historical))
        self.assertTrue(validate(previous))
        for field in ('version', 'sha256', 'extended_compatibility'):
            self.assertFalse(validate({**entry, field: previous[field]}))
            self.assertFalse(validate({**previous, field: entry[field]}))
        previous = dict(entry, version='10.03',
                        sha256='8b7b87e2fd7c830f955b891dbd2e6639f7d4becf2d9bf84df7ad23bb5208efac',
                        extended_compatibility=dict(COMPATIBILITY, minimum='2026.12.1-alpha.45',
                                                    maximum='2026.12.1-alpha.45'))
        self.assertTrue(validate(previous))
        for field in ('version', 'sha256', 'extended_compatibility'):
            self.assertFalse(validate({**entry, field: previous[field]}))
            self.assertFalse(validate({**previous, field: entry[field]}))
        self.assertEqual(INFO['version'], '10.04')
        self.assertEqual(DIGEST, 'c0bb9f4f45cbb9c5c5619040505483c88d9b525ad66dc4624096987fc678a4b8')
        self.assertEqual(COMPATIBILITY['minimum'], '2027.01.1-alpha.46')
        self.assertEqual(COMPATIBILITY['maximum'], COMPATIBILITY['minimum'])
        for field in ('version', 'sha256', 'extended_compatibility'):
            self.assertFalse(validate({**entry, field: historical[field]}))
            self.assertFalse(validate({**historical, field: entry[field]}))
        self.assertFalse(validate(dict(entry, extended_compatibility=dict(
            COMPATIBILITY, minimum=historical['extended_compatibility']['minimum']))))
        for field, value in [('id', 'other'), ('version', '10'), ('sha256', '0' * 64),
                             ('dependencies', ['excel_support'])]:
            self.assertFalse(validate({**entry, field: value}))
        for field, value in [('scope', 'import'), ('maximum', '2099.01.1'),
                             ('csv_stream_api', 2), ('conflicts', [])]:
            self.assertFalse(validate(dict(entry, extended_compatibility={**COMPATIBILITY, field: value})))
        del entry['extended_compatibility']
        self.assertFalse(validate(entry))

    def test_referrals_upgrade_version(self):
        self.assertEqual(select_addons(self.selection, ['referrals'])[0]['id'], 'referrals')
        check_referrals_version('referrals', '10.05')
        for version in [None, '10', '10.04', '10.050', '10.06']:
            with self.assertRaises(ValueError):
                check_referrals_version('referrals', version)
        check_referrals_version('member_xlsx_export', '10.02')

    def test_release_tag_validation(self):
        self.assertIsNotNone(TAG.fullmatch('addons-2026.11.1-alpha.26'))
        self.assertIsNone(TAG.fullmatch('addons-2026x11x1-alpha.26'))
        self.assertIsNone(TAG.fullmatch('addons-2026.11.1-alpha.26/../bad'))


if __name__ == '__main__':
    unittest.main()
