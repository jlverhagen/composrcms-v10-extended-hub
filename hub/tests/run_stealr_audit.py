"""Actual Stealr source and Core conventional group helper; no real points/database/messages effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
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
    probe = core / 'docs/extended/probes/stealr-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/stealr.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    destination = 'sources_custom/hooks/systems/config/stealr_destination.php'
    revised = destination in files
    extra = {'sources_custom/hooks/systems/page_groupings/stealr.php', 'adminzone/pages/minimodules_custom/stealr_history.php'}
    recovery = bool(extra.intersection(files))
    if recovery:
        assert revised and extra.issubset(files)
    assert len(files) == len(set(files)) == (10 if recovery else 8 if revised else 7)
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='stealr-fixtures-') as temp:
        run, result = run_probe(probe, core, Path(temp))
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    historical = '14398a2a542141b602d345652f9feb3ec629c556'
    with tempfile.TemporaryDirectory(prefix='stealr-baseline-') as temp:
        baseline = Path(temp) / 'core'
        for path in [p for p in files if p != destination and p not in extra] + ['sources/cns_groups2.php']:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        legacy_probe = Path(temp) / 'legacy.php'
        legacy_probe.write_bytes(subprocess.check_output([
            'git', '-C', str(core), 'show',
            '9f0fca284492f3d656dc9e29a62f0835649606f0:docs/extended/probes/stealr-isolated.php']))
        run, old = run_probe(legacy_probe, baseline, Path(temp) / 'scratch')
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode != 0 and len(old['failures']) >= 15, old
        assert any('array_rand()' in f['error'] and f['error'].startswith('ValueError:') for f in old['failures']), old
        assert any('count()' in f['error'] and f['error'].startswith('TypeError:') for f in old['failures']), old
        assert all(f['case'].startswith(('registry/', 'context guard ', 'strategy ', 'group selector ', 'empty group ', 'random query ')) for f in old['failures']), old
    changed = [p for p in files if p in extra or p == destination or (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected = {registry, 'sources_custom/hooks/systems/cron/stealr.php'}
    if revised:
        expected.update({destination, 'lang_custom/EN/stealr.ini'})
    if recovery:
        expected.update(extra)
    assert set(changed) == expected, changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources/cns_groups2.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'stealr'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / ('stealr-10.01.x.tar' if recovery else 'stealr-10.x.tar')
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    if revised:
        with tempfile.TemporaryDirectory(prefix='stealr-payload-') as temp:
            payload = Path(temp) / 'core'
            with tarfile.open(tar_path) as archive:
                for path in files:
                    target = payload / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.extractfile(path).read())
            helper = 'sources/cns_groups2.php'
            (payload / 'sources').mkdir()
            (payload / helper).write_bytes((core / helper).read_bytes())
            check, packaged = run_probe(probe, payload, Path(temp) / 'scratch')
            assert check.returncode == 0 and packaged == result, packaged
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=len(files), baseline_failures=old['failures'], changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'stealr')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('STEALR_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
