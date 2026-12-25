"""Offline member-filedumps baseline/native/package fixtures; never uses member data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from w15_payload import LEGACY, current_payload, verify_members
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
    probe = core / 'docs/extended/probes/member-filedumps-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/member_filedumps.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1])
    current = current_payload(core, files, 5, 5)
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='member-filedumps-baseline-') as temp:
        baseline = Path(temp)
        # The historical failure predates page-access checks and stable folders.
        # Pair the old implementation with its own fixture and dependencies.
        legacy_probe = probe.relative_to(core).as_posix()
        for path in files + ['sources/files2.php', legacy_probe]:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', LEGACY + ':' + path]))
        for path in ['sources_custom/miniblocks/myfiles.php', 'sources_custom/hooks/modules/members/filedump.php']:
            original = subprocess.check_output(['git', '-C', str(core), 'show', 'b2f531a380aa210e284dbabc10459d719034b4d0:' + path])
            (baseline / path).write_bytes(original)
        old = subprocess.run(['php', '-d', 'display_errors=stderr', str(baseline / legacy_probe), str(baseline)], text=True, capture_output=True)
        (output / 'baseline.stdout').write_text(old.stdout)
        (output / 'baseline.stderr').write_text(old.stderr)
        assert old.returncode != 0 and not old.stderr, (old.stdout, old.stderr)
        baseline_result = json.loads(old.stdout)
        assert any('rawurlencode' in f['error'] and 'null' in f['error'].lower() for f in baseline_result['failures']), baseline_result
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result['failures']
    result['payload_profile'] = 'current' if current else 'legacy'
    result['baseline_failures'] = baseline_result['failures']
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources/files2.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'member_filedumps'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'member_filedumps-10.x.tar'
    count = 0
    with tarfile.open(tar_path) as archive:
        verify_members(archive, files)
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
        entry = next(e for e in catalogue['addons'] if e['id'] == 'member_filedumps')
        assert entry['sha256'] == result['package_sha256'], 'Audited TAR must match full-candidate identity'
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('MEMBER_FILEDUMPS_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
