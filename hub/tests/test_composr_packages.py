"""Build real installer formats from a small source fixture and reject corruption."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from build_composr_installers import build
from bundled_newsletter import ARCHIVE_PATH, build_newsletter
from catalogue_enforcement import GUARDED_FILES
from verify_composr_packages import verify

VERSION = '2026.11.1-alpha.1'
PHP = shutil.which('php')


@unittest.skipUnless(PHP, 'PHP CLI required')
class ComposrPackageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / 'source'
        files = {name: b'<?php\n' for name in GUARDED_FILES}
        files.update({
            'sources/hooks/systems/addon_registry/core.php':
                b'<?php class Fixture { public function get_file_list()\n    {\n        return array(\n); }}',
            'sources_custom/extended_version.php':
                b"<?php function extended_distribution_version() { return 'dev'; }",
            'themes/default/templates_custom/EXTENDED_ADDON_INSTALL_CANCEL.tpl': b'fixture',
            'sources_custom/hooks/systems/page_groupings/extended_addons.php': b'<?php',
            'data/images/advertise_here.png': b'fixture image',
            'sources/version.php': b'<?php /* 1234567890 */',
            'sources/newsletter.php': b'<?php /* current CSV implementation */',
            'sources/hooks/systems/addon_registry/newsletter.php': b'''<?php
                class Hook_addon_registry_newsletter {
                    function get_file_list() { return [
                        'sources/newsletter.php',
                        'sources/hooks/systems/addon_registry/newsletter.php',
                        'sources_custom/hooks/modules/admin_newsletter/.htaccess',
                        'sources_custom/hooks/modules/admin_newsletter/index.html']; }
                    function get_description() { return 'Newsletter'; }
                    function get_version() { return 10.0; }
                    function get_dependencies() { return ['requires'=>[], 'conflicts_with'=>[]]; }
                }''',
            ARCHIVE_PATH: b'stale installed archive must not be reused',
        })
        for name, data in files.items():
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        custom = source / 'sources_custom/hooks/modules/admin_newsletter'
        custom.mkdir(parents=True)
        (custom / '.htaccess').write_bytes(b'order deny,allow\ndeny from all\n')
        (custom / 'index.html').write_bytes(b'')
        for name in ('install.php', 'install.sql', '_config.php.template', 'data_custom/builds/readme.txt'):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'fixture')
        (source / 'data/files.bin').write_bytes(subprocess.check_output([PHP, '-r',
            'echo serialize(array_fill_keys(json_decode(stream_get_contents(STDIN),true), []));'],
            input=json.dumps(list(files)).encode()))
        self.output = self.root / 'package'
        build(source, self.output, VERSION)

    def rehash(self):
        (self.output / 'SHA256SUMS').write_text(''.join(
            f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n'
            for path in sorted(self.output.iterdir()) if path.name != 'SHA256SUMS'))

    def test_real_formats_and_quick_index_pass(self):
        result = verify(self.output, VERSION, PHP)
        self.assertEqual(result['guarded_files'], len(GUARDED_FILES))
        self.assertEqual(result['core_payload_files'], result['integrity_entries'] + 1)

    def test_bundled_newsletter_replaces_stale_archive_without_editing_source(self):
        source = self.root / 'source'
        original = (source / ARCHIVE_PATH).read_bytes()
        with tarfile.open(self.output / f'composr_upgrader-{VERSION}.cms') as outer:
            data = outer.extractfile(ARCHIVE_PATH).read()
            registry = outer.extractfile('sources/hooks/systems/addon_registry/core.php').read()
        self.assertNotEqual(data, original)
        self.assertIn(ARCHIVE_PATH.encode(), registry)
        self.assertEqual((source / ARCHIVE_PATH).read_bytes(), original)
        self.assertEqual(data, build_newsletter(source))
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            self.assertEqual(len(archive.getmembers()), 5)
            for member in archive:
                self.assertTrue(member.isfile())
                self.assertEqual(member.mtime, 0)
                if member.name != 'addon.inf':
                    self.assertEqual(archive.extractfile(member).read(), (source/member.name).read_bytes())

    def test_fresh_installers_provision_log_but_upgrader_never_replaces_it(self):
        name = 'data_custom/errorlog.php'
        with tarfile.open(self.output / f'composr_upgrader-{VERSION}.cms') as archive:
            self.assertNotIn(name, archive.getnames())
        with zipfile.ZipFile(self.output / f'composr_manualextraction_installer-{VERSION}.zip') as archive:
            self.assertEqual(archive.read(name), b'<?php return; ?>\n')
        with zipfile.ZipFile(self.output / f'composr_quick_installer-{VERSION}.zip') as archive:
            with tarfile.open(fileobj=io.BytesIO(archive.read('data.cms'))) as inner:
                self.assertEqual(inner.extractfile(name).read(), b'<?php return; ?>\n')
        with tarfile.open(self.output / f'composr-{VERSION}.tar.gz') as archive:
            self.assertEqual(archive.extractfile(name).read(), b'<?php return; ?>\n')

    def test_rehashed_runtime_log_in_upgrader_is_rejected(self):
        path = self.output / f'composr_upgrader-{VERSION}.cms'
        with tarfile.open(path, 'a') as archive:
            data = b'<?php return; ?>\n'
            member = tarfile.TarInfo('data_custom/errorlog.php')
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        self.rehash()
        with self.assertRaisesRegex(ValueError, 'runtime error log'):
            verify(self.output, VERSION, PHP)

    def test_bundled_newsletter_rejects_missing_or_linked_source(self):
        source = self.root / 'source'
        guard = source / 'sources_custom/hooks/modules/admin_newsletter/.htaccess'
        guard.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing or linked Newsletter payload'):
            build_newsletter(source)
        guard.symlink_to(source/'sources/newsletter.php')
        with self.assertRaisesRegex(ValueError, 'Missing or linked Newsletter payload'):
            build_newsletter(source)

    def test_changed_archive_fails_digest(self):
        path = self.output / f'composr_upgrader-{VERSION}.cms'
        path.write_bytes(path.read_bytes() + b'corruption')
        with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
            verify(self.output, VERSION, PHP)

    def test_rehashed_manual_payload_change_still_fails(self):
        path = self.output / f'composr_manualextraction_installer-{VERSION}.zip'
        with zipfile.ZipFile(path) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        files['sources/version.php'] += b'changed'
        with zipfile.ZipFile(path, 'w') as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        self.rehash()
        with self.assertRaisesRegex(ValueError, 'Manual installer payload mismatch'):
            verify(self.output, VERSION, PHP)

    def test_rehashed_excluded_member_still_fails(self):
        path = self.output / f'composr_upgrader-{VERSION}.cms'
        with tarfile.open(path, 'a') as archive:
            member = tarfile.TarInfo('tracker/index.php')
            member.size = 1
            archive.addfile(member, io.BytesIO(b'x'))
        self.rehash()
        with self.assertRaisesRegex(ValueError, 'Excluded release member'):
            verify(self.output, VERSION, PHP)

    def test_legacy_release_inventory_rejected_before_export(self):
        source = self.root / 'source'
        path = source / 'sources_custom/hooks/systems/addon_registry/composr_release_build.php'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'<?php')
        inventory = source / 'data/files.bin'
        data = subprocess.check_output([PHP, '-r',
            '$a=unserialize(file_get_contents($argv[1])); $a[$argv[2]]=[]; echo serialize($a);',
            str(inventory), path.relative_to(source).as_posix()])
        inventory.write_bytes(data)
        with self.assertRaisesRegex(ValueError, 'Excluded legacy release addon payload'):
            build(source, self.root / 'rejected-package', VERSION)

    def test_rehashed_legacy_publisher_member_still_fails(self):
        path = self.output / f'composr_upgrader-{VERSION}.cms'
        with tarfile.open(path, 'a') as archive:
            member = tarfile.TarInfo('adminzone/pages/minimodules_custom/push_bugfix.php')
            member.size = 1
            archive.addfile(member, io.BytesIO(b'x'))
        self.rehash()
        with self.assertRaisesRegex(ValueError, 'Excluded release member'):
            verify(self.output, VERSION, PHP)

    def test_git_status_inventory_rejected_before_export(self):
        source = self.root / 'source'
        path = source / 'sources_custom/hooks/systems/addon_registry/git_status.php'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'<?php')
        inventory = source / 'data/files.bin'
        data = subprocess.check_output([PHP, '-r',
            '$a=unserialize(file_get_contents($argv[1])); $a[$argv[2]]=[]; echo serialize($a);',
            str(inventory), path.relative_to(source).as_posix()])
        inventory.write_bytes(data)
        with self.assertRaisesRegex(ValueError, 'Excluded git_status addon payload'):
            build(source, self.root / 'rejected-git-package', VERSION)

    def test_rehashed_git_status_member_still_fails(self):
        path = self.output / f'composr_upgrader-{VERSION}.cms'
        with tarfile.open(path, 'a') as archive:
            member = tarfile.TarInfo('adminzone/pages/minimodules_custom/admin_git_status.php')
            member.size = 1
            archive.addfile(member, io.BytesIO(b'x'))
        self.rehash()
        with self.assertRaisesRegex(ValueError, 'Excluded release member'):
            verify(self.output, VERSION, PHP)


if __name__ == '__main__':
    unittest.main()
