"""Offline CI replay for MediaElement; publishes nothing and uses no CMS secrets."""
import argparse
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
    # Fresh checkouts carry wall-clock mtimes. Normalize only this disposable CI
    # checkout to its commit timestamp so separate matrix jobs export equal TARs.
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for raw_path in subprocess.check_output(['git', '-C', str(core), 'ls-files', '-z']).split(b'\0'):
        if raw_path:
            path = core / os.fsdecode(raw_path)
            if path.is_file() and not path.is_symlink():
                os.utime(path, (snapshot_mtime, snapshot_mtime))
    registry = core / 'sources_custom/hooks/systems/addon_registry/mediaelement.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 15

    # Reproduce the dependency defect on only the previous audio template.
    with tempfile.TemporaryDirectory(prefix='mediaelement-baseline-') as temp:
        baseline = Path(temp)
        support = ['sources/media_renderer.php',
                   'sources/hooks/systems/media_rendering/audio_websafe.php',
                   'sources/hooks/systems/media_rendering/video_websafe.php']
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

    # Inspect rather than execute the legacy plugin and vector assets.
    swf = (core / 'data_custom/mediaelement/flashmediaelement.swf').read_bytes()
    assert swf[:3] in (b'FWS', b'CWS', b'ZWS')
    with zipfile.ZipFile(core / 'data_custom/mediaelement/silverlightmediaelement.xap') as archive:
        assert archive.testzip() is None and archive.namelist()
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
    count = 0
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == 15
    result = {'php': version, 'core_commit': source_pin, 'snapshot_mtime_epoch': snapshot_mtime,
              'assertions': native['checks'], 'cases': native['cases'], 'syntax_checks': len(syntax_files),
              'baseline_expected_failure': 'missing audio jQuery dependency',
              'package_payloads': count, 'package_sha256': hashlib.sha256(tar_path.read_bytes()).hexdigest(),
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
        result['full_candidate'] = {'addons': len(expected_ids), 'payloads': payloads, 'selection_tests': 6,
                                    'catalogue_sha256': hashlib.sha256((full / 'catalogue.json').read_bytes()).hexdigest(), 'signed': False}
        # Keep only compact evidence and the audited TAR in uploaded artifacts.
        for tar_path in full.glob('*.tar'):
            if tar_path.name != 'mediaelement-10.x.tar':
                tar_path.unlink()
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
