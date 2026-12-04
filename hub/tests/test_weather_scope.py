"""Owner-excluded Weather paths must not reach release packages or installers."""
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

PATHS = ('sources_custom/hooks/systems/addon_registry/weather.php', 'sources_custom/hooks/systems/notifications/error_occurred_weather.php', 'themes/default/templates_custom/BLOCK_SIDE_WEATHER.tpl', 'sources_custom/blocks/side_weather.php', 'lang_custom/EN/weather.ini')

class WeatherScopeTests(unittest.TestCase):
    def test_all_payloads_rejected_from_staging_packages_and_installers(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                entries = {entry['path']: entry for entry in check_staging(source)}
                self.assertIn('excluded weather addon payload', entries[name]['findings'])
                with self.assertRaisesRegex(ValueError, 'Excluded weather addon payload'):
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
                    with self.assertRaisesRegex(ValueError, 'Excluded weather addon payload'):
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

    def test_shared_translation_and_unrelated_sources_stay_allowed(self):
        from addon_maintenance_policy import is_excluded_weather_payload
        for name in ('lang_custom/ES/weather.ini', 'sources_custom/hooks/systems/addon_registry/weather_station.php', 'sources_custom/blocks/side_weather_extra.php'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                self.assertFalse(is_excluded_weather_payload(name))
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                self.assertFalse(any(e['findings'] for e in check_staging(source)))
                self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())
