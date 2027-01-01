"""Composer bridge synthetic startup, native SPL and site-owned manifest and package checks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tarfile
import tempfile


def run_probe(probe, root, scratch, legacy):
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(root), str(scratch)], text=True, capture_output=True)
    if legacy:
        assert not run.stderr, (run.stdout, run.stderr)
        return run, json.loads(run.stdout)
    errors = run.stderr.splitlines()
    for kind in ('ParseError', 'RuntimeException'):
        assert errors.count(f'Composr Composer bridge: root loader failed ({kind})') == 4, errors
    assert len(errors) == 8, errors
    return run, json.loads(run.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/composer-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/composer.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    # The reviewed catalogue stays on its approved snapshot until a separate release.
    # Only this exact historical checkout may exercise the old three-file contract.
    legacy = source_pin == '9f0fca284492f3d656dc9e29a62f0835649606f0'
    startup = 'sources_custom/hooks/systems/startup/composer.php'
    assert files == ([registry, 'composer.json', startup] if legacy else [registry, startup])
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='composer-fixture-') as temp:
        run, result = run_probe(probe, core, temp, legacy)
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    historical = 'e9a5b1c144a7589db46e42a835fdc3dc9d17d214'
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert changed == ([] if legacy else files), changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'composer'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'composer-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        assert sorted(archive.getnames()) == sorted(files + ['addon.inf'])
        expected = b'version="10"' if legacy else b'version="10.01"'
        assert expected in archive.extractfile('addon.inf').read()
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(legacy_snapshot=legacy, core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=len(files), changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    if result['php'].startswith('8.2.') and not (output.parent / 'reviewed-candidate/catalogue.json').is_file():
        full = output.parent / 'reviewed-candidate'
        # Match target TAR metadata timestamps for the complete unsigned candidate.
        for item in core.rglob('*'):
            if item.is_file() and '.git' not in item.parts:
                os.utime(item, (snapshot_mtime, snapshot_mtime))
        run = subprocess.run(['python3', str(repo / 'hub/publisher/build_reviewed_addons.py'), '--core', str(core), '--output', str(full), '--tag', 'addons-2026.11.1-alpha.26'], text=True, capture_output=True)
        assert run.returncode == 0, (run.stdout, run.stderr)
        payloads = 0
        for tar in full.glob('*.tar'):
            with tarfile.open(tar) as archive:
                for member in archive.getmembers():
                    if member.isfile() and member.name != 'addon.inf':
                        assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                        payloads += 1
        catalogue = json.loads((full / 'catalogue.json').read_text())
        selection = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
        assert {a['id'] for a in catalogue['addons']} == {a['id'] for a in selection['addons']}
        result['full_candidate'] = dict(addons=len(catalogue['addons']), payloads=payloads, signed=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'composer')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('COMPOSER_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
