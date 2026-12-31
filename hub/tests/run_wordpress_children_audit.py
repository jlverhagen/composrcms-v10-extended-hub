"""WordPress-style child-page template through actual Core Tempcode."""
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
    probe = core / 'docs/extended/probes/wordpress-children-tempcode.php'
    registry = 'sources_custom/hooks/systems/addon_registry/wordpress_style_page_children.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    helper = 'sources_custom/wordpress_style_page_children.php'
    modern = (core / helper).is_file()
    expected = {registry, 'themes/default/templates_custom/BLOCK_MAIN_COMCODE_PAGE_CHILDREN.tpl'}
    if modern:
        expected.add(helper)
    assert set(files) == expected and len(files) == len(expected)
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run, result = run_probe(probe, core, 'template')
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    historical = '8d1e94877184bf99780e6b319566f3c7f6d4b614'
    changed = [p for p in files if p == helper or
               (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    if modern:
        assert set(changed) == expected, changed
        access = core / 'docs/extended/probes/child-access-241.php'
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(access)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr and 'passed' in run.stdout, (run.stdout, run.stderr)
        result['access_probe'] = run.stdout.strip()
    else:
        assert changed == [], changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'wordpress_style_page_children'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'wordpress_style_page_children-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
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
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'wordpress_style_page_children')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('WORDPRESS_CHILDREN_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
