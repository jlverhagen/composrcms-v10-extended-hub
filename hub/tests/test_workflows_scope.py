"""Owner-excluded Workflows paths must not reach release packages or installers."""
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

PATHS = ('themes/default/images_custom/icons/24x24/menu/workflows.png', 'themes/default/images_custom/icons/48x48/menu/workflows.png', 'sources_custom/hooks/systems/addon_registry/workflows.php', 'sources_custom/hooks/systems/notifications/workflow_step.php', 'lang_custom/EN/workflows.ini', 'cms/pages/modules_custom/cms_galleries.php', 'adminzone/pages/modules_custom/admin_workflow.php', 'sources_custom/workflows.php', 'sources_custom/workflows2.php', 'sources_custom/galleries2.php', 'sources_custom/form_templates.php', 'sources_custom/hooks/systems/page_groupings/workflows.php', 'sources_custom/hooks/modules/admin_unvalidated/images.php', 'sources_custom/hooks/modules/admin_unvalidated/videos.php', 'themes/default/templates_custom/FORM_SCREEN_INPUT_VARIOUS_TICKS.tpl', 'site/pages/modules_custom/galleries.php', 'adminzone/pages/modules_custom/admin_unvalidated.php', 'themes/default/templates_custom/WORKFLOW_BOX.tpl')

class WorkflowsScopeTests(unittest.TestCase):
    def test_all_payloads_rejected_from_staging_packages_and_installers(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                entries = {entry['path']: entry for entry in check_staging(source)}
                self.assertIn('excluded workflows addon payload', entries[name]['findings'])
                with self.assertRaisesRegex(ValueError, 'Excluded workflows addon payload'):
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
                    with self.assertRaisesRegex(ValueError, 'Excluded workflows addon payload'):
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

    def test_core_fallbacks_translation_and_unrelated_sources_stay_allowed(self):
        from addon_maintenance_policy import is_excluded_workflows_payload
        for name in ('lang_custom/ES/workflows.ini', 'sources/form_templates.php', 'sources/galleries2.php', 'cms/pages/modules/cms_galleries.php', 'site/pages/modules/galleries.php', 'adminzone/pages/modules/admin_unvalidated.php', 'sources/hooks/modules/admin_unvalidated/images.php', 'sources/hooks/modules/admin_unvalidated/videos.php', 'themes/default/templates/FORM_SCREEN_INPUT_VARIOUS_TICKS.tpl', 'sources_custom/workflows_extra.php'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                self.assertFalse(is_excluded_workflows_payload(name))
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                self.assertFalse(any(e['findings'] for e in check_staging(source)))
                self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())
