"""Actual addon with captured services and owned disposable files; no CMS/network/SQL effects."""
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
    probe = core / 'docs/extended/probes/remote-content-grabber-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/remote_content_grabber.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 2
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='remote-content-fixtures-') as temp:
        run, result = run_probe(probe, core, Path(temp))
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    historical = '0e1d37e68c173df5be429806e2ecb2ce6cc18416'
    with tempfile.TemporaryDirectory(prefix='remote-content-baseline-') as temp:
        baseline = Path(temp) / 'core'
        for path in files:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        # Keep the baseline on its original test vocabulary. The current probe
        # above exercises newer features absent from the historical source.
        original_probe = Path(temp) / probe.name
        original_probe.write_bytes(subprocess.check_output([
            'git', '-C', str(core), 'show', '9f0fca284492f3d656dc9e29a62f0835649606f0:' + probe.relative_to(core).as_posix()]))
        run, old = run_probe(original_probe, baseline, Path(temp) / 'scratch')
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode != 0 and len(old['failures']) == 1, old
        assert old['failures'][0]['case'] == 'no matching content null'
        assert 'preg_match_all()' in old['failures'][0]['error'] and 'null' in old['failures'][0]['error'], old
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert changed == ['sources_custom/remote_content_grabber.php'], changed
    for path in [core / p for p in files] + [probe]:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'remote_content_grabber'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'remote_content_grabber-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=3, package_payloads=2, baseline_failures=old['failures'], changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'remote_content_grabber')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('REMOTE_CONTENT_GRABBER_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
