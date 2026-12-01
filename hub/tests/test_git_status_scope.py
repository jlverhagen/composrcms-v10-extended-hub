"""Excluded Git viewer paths must not reach staged release packages."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from check_release_staging import check_staging
from build_release_package import build_package
from verify_composr_packages import validate_names

PATHS = (
    'sources_custom/hooks/systems/addon_registry/git_status.php',
    'sources_custom/hooks/systems/page_groupings/git_status.php',
    'sources_custom/git_status.php',
    'adminzone/pages/minimodules_custom/admin_git_status.php',
    'themes/default/templates_custom/GIT_STATUS_SCREEN.tpl',
    'themes/default/templates_custom/GIT_STATUS_DIFF_SCREEN.tpl',
)

class GitStatusScopeTests(unittest.TestCase):
    def test_all_payloads_rejected_from_staging_packages_and_installers(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                entries = {entry['path']: entry for entry in check_staging(source)}
                self.assertIn('excluded git_status addon payload', entries[name]['findings'])
                with self.assertRaisesRegex(ValueError, 'Excluded git_status addon payload'):
                    build_package(source, root / 'package', '2026.12.1-alpha.1')
                self.assertFalse((root / 'package').exists())
                with self.assertRaisesRegex(ValueError, 'Excluded release member'):
                    validate_names([name])

    def test_unrelated_source_still_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            source.mkdir()
            (source / 'index.html').write_text('fixture')
            self.assertFalse(any(e['findings'] for e in check_staging(source)))
            self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())
