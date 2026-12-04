"""Owner-excluded User Sync paths must not reach release packages or installers."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from check_release_staging import check_staging
from build_release_package import build_package
from verify_composr_packages import validate_names
from build_composr_installers import build
from unittest.mock import patch

PATHS = ('sources_custom/hooks/systems/addon_registry/user_sync.php', 'sources_custom/hooks/systems/cron/user_sync.php', 'sources_custom/hooks/systems/upon_query/user_sync.php', 'sources_custom/user_sync.php', 'sources_custom/user_sync__customise.php.example', 'sources_custom/user_sync__customise.php')

class UserSyncScopeTests(unittest.TestCase):
    def test_all_payloads_rejected_from_staging_packages_and_installers(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                entries = {entry['path']: entry for entry in check_staging(source)}
                self.assertIn('excluded user_sync addon payload', entries[name]['findings'])
                with self.assertRaisesRegex(ValueError, 'Excluded user_sync addon payload'):
                    build_package(source, root / 'package', '2026.12.1-alpha.1')
                self.assertFalse((root / 'package').exists())
                with self.assertRaisesRegex(ValueError, 'Excluded release member'):
                    validate_names([name])

    def test_injected_installer_inventory_rejected_before_file_reads(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                source.mkdir()
                with patch('build_composr_installers.inventory', return_value=[name]):
                    with self.assertRaisesRegex(ValueError, 'Excluded user_sync addon payload'):
                        build(source, root / 'output', '2026.12.1-alpha.1')
                self.assertFalse((root / 'output').exists())

    def test_unrelated_source_still_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            source.mkdir()
            (source / 'index.html').write_text('fixture')
            self.assertFalse(any(e['findings'] for e in check_staging(source)))
            self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())

    def test_separate_csv_sync_stays_allowed(self):
        from addon_maintenance_policy import is_excluded_user_sync_payload
        for name in ('sources_custom/hooks/systems/addon_registry/user_simple_csv_sync.php', 'sources_custom/user_import.php', 'sources_custom/user_export.php'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                self.assertFalse(is_excluded_user_sync_payload(name))
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                self.assertFalse(any(e['findings'] for e in check_staging(source)))
                self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())
