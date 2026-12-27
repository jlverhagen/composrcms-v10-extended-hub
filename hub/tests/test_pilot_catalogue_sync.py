"""Publication identity gates; no network, credentials, signing or approval writes."""
import os
import stat
import tempfile
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from sync_pilot_catalogues import BASE, REPO, recent_releases, assets_for, validate_candidate, public_directory


class PilotSyncTests(unittest.TestCase):
    def test_release_pages_are_lazy_and_bounded(self):
        with patch('sync_pilot_catalogues.get_url', return_value=json.dumps([{}] * 10)) as fetch:
            releases = recent_releases()
            next(releases)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(len(list(releases)), 29)
            self.assertEqual(fetch.call_args_list, [
                call(f'https://api.github.com/repos/{REPO}/releases?per_page=10&page={page}', 4 * 1024 * 1024)
                for page in range(1, 4)
            ])

    def test_short_release_page_finishes_search_in_order(self):
        data = [{'id': i} for i in range(12)]
        with patch('sync_pilot_catalogues.get_url', side_effect=[json.dumps(data[:10]), json.dumps(data[10:])]):
            self.assertEqual(list(recent_releases()), data)
        with patch('sync_pilot_catalogues.get_url', return_value='[]'):
            self.assertEqual(list(recent_releases()), [])

    def test_invalid_release_page_stops_publication(self):
        for bad in ({}, [None], [{}] * 11):
            with patch('sync_pilot_catalogues.get_url', return_value=json.dumps(bad)):
                with self.assertRaises(ValueError):
                    list(recent_releases())

    def setUp(self):
        self.tag = 'addons-2026.12.1-alpha.87'
        self.selection = {'schema_version': 1, 'reviewed_core_commit': 'a' * 40,
                          'addons': [{'id': 'better_mail', 'name': 'Better Mail'}], 'excluded': ['excel_support']}
        self.info = {'reviewed_core_commit': 'a' * 40, 'core_commit': 'a' * 40,
                     'tag': self.tag, 'catalogue_signed': False, 'catalogue_source_id': 'extended-hub',
                     'addon_ids': ['better_mail']}
        source = json.loads((Path(__file__).resolve().parents[1] / 'manifests/addons.json').read_text())
        self.catalogue = {**source, 'source_id': 'extended-hub', 'addons': [next(e for e in source['addons'] if e['id'] == 'better_mail')]}
        self.catalogue['addons'][0]['download_url'] = BASE + '/' + self.tag + '/better_mail-10.x.tar'

    def check(self):
        return validate_candidate(self.selection, self.info, self.catalogue, self.tag)

    def test_public_directory_under_restricted_service_mask(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'public'
            previous = os.umask(0o077)
            try:
                public_directory(directory)
                self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o755)
                directory.chmod(0o700)
                public_directory(directory)
                self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o755)
                linked = Path(tmp) / 'linked'
                linked.symlink_to(directory, target_is_directory=True)
                with self.assertRaises(ValueError): public_directory(linked)
            finally:
                os.umask(previous)

    def test_current_exact_selection(self):
        self.assertEqual(self.check(), {'better_mail'})

    def test_stale_pin_and_duplicate_info(self):
        for field, value in [('core_commit', 'b' * 40), ('reviewed_core_commit', 'b' * 40),
                             ('addon_ids', ['better_mail', 'better_mail']), ('catalogue_signed', True),
                             ('catalogue_source_id', 'another-source')]:
            with self.subTest(field=field):
                original = self.info[field]; self.info[field] = value
                with self.assertRaises(ValueError): self.check()
                self.info[field] = original

    def test_removed_or_unreviewed_addon(self):
        self.selection['excluded'].append('better_mail')
        with self.assertRaises(ValueError): self.check()
        self.selection['excluded'].pop()
        self.catalogue['addons'].append({**self.catalogue['addons'][0], 'id': 'unreviewed'})
        with self.assertRaises(ValueError): self.check()

    def test_missing_and_duplicate_catalogue_entry(self):
        entry = self.catalogue['addons'][0]
        self.catalogue['addons'] = []
        with self.assertRaises(ValueError): self.check()
        self.catalogue['addons'] = [entry, entry]
        with self.assertRaises(ValueError): self.check()

    def test_unexpected_download_identity(self):
        self.catalogue['addons'][0]['download_url'] = 'https://example.com/better_mail.tar'
        with self.assertRaises(ValueError): self.check()

    def test_release_assets(self):
        asset = {'name': 'catalogue.json', 'state': 'uploaded', 'size': 200,
                 'digest': 'sha256:' + '0' * 64,
                 'browser_download_url': BASE + '/' + self.tag + '/catalogue.json'}
        release = {'tag_name': self.tag, 'published_at': '2026-12-05T22:00:00Z', 'assets': [asset]}
        self.assertEqual(set(assets_for(release)), {'catalogue.json'})
        for field, value in [('name', '../catalogue.json'), ('size', 0), ('size', 3 * 1024 * 1024),
                             ('digest', None), ('browser_download_url', 'https://example.com/catalogue.json')]:
            bad = copy.deepcopy(release); bad['assets'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError): assets_for(bad)
        release['assets'].append(asset)
        with self.assertRaises(ValueError): assets_for(release)


if __name__ == '__main__': unittest.main()
