"""Offline mentorr baseline/native/package fixtures; never uses member data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import tarfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core = args.core.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/mentorr-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/mentorr.php'
    files = json.loads(subprocess.check_output(['php', '-r', 'require $argv[1]; echo json_encode((new Hook_addon_registry_mentorr())->get_file_list(), JSON_THROW_ON_ERROR);', str(registry)], text=True))
    assert len(files) == len(set(files)) == 5
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='mentorr-baseline-') as temp:
        baseline = Path(temp)
        for path in files + ['sources/comcode.php', 'sources/points.php', 'sources/points2.php']:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(core / path, dest)
        for path in ['sources_custom/points2.php', 'sources_custom/hooks/systems/upon_query/add_mentor.php']:
            original = subprocess.check_output(['git', '-C', str(core), 'show', '66a6d838f6ba90e5d98840d824d7d0b70266f2fb:' + path])
            (baseline / path).write_bytes(original)
        old = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(baseline)], text=True, capture_output=True)
        (output / 'baseline.stdout').write_text(old.stdout)
        (output / 'baseline.stderr').write_text(old.stderr)
        assert old.returncode != 0 and not old.stderr, (old.stdout, old.stderr)
        baseline_result = json.loads(old.stdout)
        assert any('Uninitialized string offset' in f['error'] for f in baseline_result['failures']), baseline_result
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result['failures']
    result['baseline_failures'] = baseline_result['failures']
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources/comcode.php', core / 'sources/points.php', core / 'sources/points2.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'mentorr'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'mentorr-10.x.tar'
    count = 0
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == 5
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=count,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        catalogue = json.loads(catalogue_path.read_text())
        entry = next(e for e in catalogue['addons'] if e['id'] == 'mentorr')
        assert entry['sha256'] == result['package_sha256'], 'Audited TAR must match full-candidate identity'
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('MENTORR_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
