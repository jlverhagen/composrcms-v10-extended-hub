"""Offline CI replay for MediaElement; publishes nothing and uses no CMS secrets."""
import argparse
from w15_payload import current_payload, verify_members
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


def verify_reproducible_tar(core, publisher, files, reference, epoch):
    sys.path.insert(0, str(publisher))
    from build_catalogue import inspect_tar
    from build_reviewed_addons import metadata

    original_info = inspect_tar(reference)
    parsed = metadata(original_info, 'php')
    assert parsed['name'] == 'mediaelement' and parsed['version'] and parsed['licence']
    support = ['sources/' + name + '.php' for name in
               ('global', 'global3', 'zones', 'version', 'version2', 'addons', 'addons2', 'tar')]
    with tempfile.TemporaryDirectory(prefix='addon-repro-') as temp:
        root = Path(temp)
        source = root / 'source'
        for name in files + support:
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(core / name, target)

        def export(label, names, stamp, override):
            dest = root / label
            dest.mkdir()
            for name in names:
                os.utime(source / name, (stamp, stamp))
            env = os.environ.copy()
            env.pop('SOURCE_DATE_EPOCH', None)
            if override is not None:
                env['SOURCE_DATE_EPOCH'] = str(override)
            result = subprocess.run(['php', str(publisher / 'build_addon_tars.php'),
                                     str(source), str(dest), 'mediaelement'],
                                    env=env, text=True, capture_output=True)
            assert result.returncode == 0 and not result.stderr, (result.stdout, result.stderr)
            path = dest / reference.name
            assert inspect_tar(path) == original_info
            with tarfile.open(path) as archive:
                assert sorted(archive.getnames()) == sorted(names + ['addon.inf'])
                for member in archive:
                    assert member.isfile() and member.mtime == (override or 0)
                    assert member.uid == member.gid == 0
                    if member.name == 'addon.inf':
                        assert member.mode & 0o777 == 0o644
                        continue
                    target = source / member.name
                    assert member.mode & 0o7777 == target.stat().st_mode & 0o7777
                    assert archive.extractfile(member).read() == target.read_bytes()
                    assert target.stat().st_mtime_ns == stamp * 10**9
            return path.read_bytes()

        first = export('early', files, 946684800, epoch)
        assert first == reference.read_bytes() == export('late', files, 1672531200, epoch)
        # Core reads companion file times separately. Exercise standalone fallback too.
        companion = files[0] + '.editfrom'
        (source / companion).write_bytes(b'fixture\n')
        (source / companion).chmod(0o640)
        names = files + [companion]
        assert export('a', names, 946684800, None) == export('b', names, 1672531200, None)
        for bad in ('-1', 'invalid', '8589934592'):
            dest = root / bad
            dest.mkdir()
            result = subprocess.run(['php', str(publisher / 'build_addon_tars.php'),
                                     str(source), str(dest), 'mediaelement'],
                                    env=dict(os.environ, SOURCE_DATE_EPOCH=bad), capture_output=True)
            assert result.returncode == 2 and b'SOURCE_DATE_EPOCH' in result.stderr
            assert not list(dest.iterdir())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core = args.core.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    publisher = repo / 'hub/publisher'
    probe = core / 'docs/extended/probes/mediaelement-isolated.php'
    version = subprocess.check_output(['php', '-r', 'echo PHP_VERSION;'], text=True)
    minor = '.'.join(version.split('.')[:2])
    assert minor in ('8.2', '8.3', '8.4', '8.5')
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(
        ['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    if 'SOURCE_DATE_EPOCH' in os.environ:
        snapshot_mtime = int(os.environ['SOURCE_DATE_EPOCH'])
    registry = core / 'sources_custom/hooks/systems/addon_registry/mediaelement.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1])
    current = current_payload(core, files, 15, 9)

    support = ['sources/media_renderer.php',
               'sources/hooks/systems/media_rendering/audio_websafe.php',
               'sources/hooks/systems/media_rendering/video_websafe.php']
    if not current:
        # Reproduce the dependency defect on only the previous audio template.
        with tempfile.TemporaryDirectory(prefix='mediaelement-baseline-') as temp:
            baseline = Path(temp)
            for path in files + support:
                dest = baseline / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(core / path, dest)
            original = subprocess.check_output(['git', '-C', str(core), 'show',
                                               '0f115e0429b5ae3b82392aaff51ab5628065b2f0^:themes/default/templates_custom/MEDIA_AUDIO_WEBSAFE.tpl'])
            (baseline / 'themes/default/templates_custom/MEDIA_AUDIO_WEBSAFE.tpl').write_bytes(original)
            run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(baseline)], text=True, capture_output=True)
            (output / 'baseline.stdout').write_text(run.stdout)
            (output / 'baseline.stderr').write_text(run.stderr)
            assert run.returncode != 0 and 'jQuery declared before player' in run.stderr, (run.stdout, run.stderr)

    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    native = json.loads(run.stdout)
    syntax_files = [registry, probe] + [core / path for path in support]
    for path in syntax_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)

    if not current:
        # Inspect rather than execute the legacy plugin and vector assets.
        swf = (core / 'data_custom/mediaelement/flashmediaelement.swf').read_bytes()
        assert swf[:3] in (b'FWS', b'CWS', b'ZWS')
        with zipfile.ZipFile(core / 'data_custom/mediaelement/silverlightmediaelement.xap') as archive:
            assert archive.testzip() is None and archive.namelist()
    else:
        assert not any(p.endswith(('.swf', '.xap')) for p in files)
        assert (core / 'data_custom/mediaelement/8.0.2/LICENSE').stat().st_size > 0
    for path in files:
        if path.endswith('.svg'):
            assert '<svg' in (core / path).read_text()

    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(publisher / 'build_addon_tars.php'), str(core), str(tars), 'mediaelement'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'mediaelement-10.x.tar'
    verify_reproducible_tar(core, publisher, files, tar_path, snapshot_mtime)
    count = 0
    with tarfile.open(tar_path) as archive:
        verify_members(archive, files)
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == len(files)
    result = {'php': version, 'core_commit': source_pin, 'snapshot_mtime_epoch': snapshot_mtime,
              'assertions': native['checks'], 'cases': native['cases'], 'syntax_checks': len(syntax_files),
              'baseline_expected_failure': None if current else 'missing audio jQuery dependency',
              'reproducible_tar': True, 'package_payloads': count, 'package_sha256': hashlib.sha256(tar_path.read_bytes()).hexdigest(),
              'limits': native['limits'], 'published': False}
    if minor == '8.2':
        run = subprocess.run([sys.executable, str(repo / 'hub/tests/test_reviewed_addons.py')], text=True, capture_output=True)
        (output / 'selection.log').write_text(run.stdout + run.stderr)
        assert run.returncode == 0
        full = output / 'reviewed-candidate'
        run = subprocess.run([sys.executable, str(publisher / 'build_reviewed_addons.py'),
                              '--core', str(core), '--output', str(full), '--tag', 'addons-2026.11.1-alpha.26'], text=True, capture_output=True)
        (output / 'catalogue.stdout').write_text(run.stdout)
        (output / 'catalogue.stderr').write_text(run.stderr)
        assert run.returncode == 0, (run.stdout, run.stderr)
        assert (full / tar_path.name).read_bytes() == tar_path.read_bytes()
        assert json.loads((full / 'build-info.json').read_text())['tar_mtime_epoch'] == snapshot_mtime
        payloads = 0
        for tar_path in full.glob('*.tar'):
            with tarfile.open(tar_path) as archive:
                for member in archive.getmembers():
                    if member.isfile() and member.name != 'addon.inf':
                        assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                        payloads += 1
        catalogue = json.loads((full / 'catalogue.json').read_text())
        selection = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
        expected_ids = {entry['id'] for entry in selection['addons']}
        assert len(catalogue['addons']) == len(list(full.glob('*.tar'))) == len(expected_ids)
        assert {entry['id'] for entry in catalogue['addons']} == expected_ids
        assert payloads > 0
        result['full_candidate'] = {'addons': len(expected_ids), 'payloads': payloads, 'selection_tests_passed': True,
                                    'catalogue_sha256': hashlib.sha256((full / 'catalogue.json').read_bytes()).hexdigest(), 'signed': False}
        # Keep only compact evidence and the audited TAR in uploaded artifacts.
        for tar_path in full.glob('*.tar'):
            if tar_path.name != 'mediaelement-10.x.tar':
                tar_path.unlink()
    result['payload_profile'] = 'current' if current else 'legacy'
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
