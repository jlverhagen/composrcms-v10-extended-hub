"""Community Billboard owned SQLite, captured services and native Core templates."""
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


def run_probe(probe, root, scratch):
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(root), str(scratch)], text=True, capture_output=True)
    assert not run.stderr, (run.stdout, run.stderr)
    return run, json.loads(run.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/community-billboard-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/community_billboard.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    assert len(files) == len(set(files)) == 20
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run, result = run_probe(probe, core, 'current')
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    historical = '3906e274f7d632f42b0d3e49f6c31b77dd8d83bd'
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected_changed = {'sources_custom/hooks/systems/symbols/COMMUNITY_BILLBOARD.php', 'sources_custom/hooks/modules/pointstore/community_billboard.php'}
    modern = 'billboard_orders' in (core / 'adminzone/pages/modules_custom/admin_community_billboard.php').read_text()
    if modern:
        expected_changed.update({
            'sources_custom/community_billboard.php',
            'adminzone/pages/modules_custom/admin_community_billboard.php',
            'sources_custom/hooks/blocks/main_staff_checklist/community_billboard.php',
            'lang_custom/EN/community_billboard.ini',
            'sources_custom/hooks/systems/notifications/pointstore_request_community_billboard.php',
            'sources_custom/hooks/systems/addon_registry/community_billboard.php',
        })
    assert set(changed) == expected_changed, changed
    with tempfile.TemporaryDirectory(prefix='community-billboard-baseline-') as temp:
        baseline = Path(temp)
        for path in expected_changed:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        legacy_probe = probe
        if modern:
            # The historical control predates the order ledger and duration editing.
            legacy_probe = baseline / probe.name
            legacy_probe.write_bytes(subprocess.check_output([
                'git', '-C', str(core), 'show',
                'ccd71b1463c9bd1b4ff9e8cf61220839c25a2951:' + probe.relative_to(core).as_posix(),
            ]))
        run, old = run_probe(legacy_probe, core, baseline)
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode != 0 and len(old['failures']) == 14, old
        count_errors = [f for f in old['failures'] if f['case'].startswith('symbol suppressed query failure')]
        duration_errors = [f for f in old['failures'] if f['case'].startswith('reject final nonpositive days')]
        assert len(count_errors) == 2 and len(duration_errors) == 12, old
        assert all('TypeError' in f['error'] and 'count()' in f['error'] for f in count_errors), old
        assert all('both actions reject invalid days' in f['error'] for f in duration_errors), old
    result['baseline_failures'] = old['failures']
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    from PIL import Image
    images = [p for p in files if p.endswith('.png')]
    assert len(images) == 2
    for path in images:
        with Image.open(core / path) as image:
            image.load()
            assert image.format == 'PNG' and image.width in (24, 48) and image.height == image.width
    result['native_image_checks'] = len(images)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'community_billboard'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'community_billboard-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=20, changed_payloads=changed,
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
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'community_billboard')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('COMMUNITY_BILLBOARD_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
