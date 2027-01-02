"""Actual report module with captured application services; no real CMS/SQL/posts/unvalidation effects."""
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
    probe = core / 'docs/extended/probes/reported-content-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/reported_content.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 5
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    current = core / 'docs/extended/probes/reported-content-request.php'
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(current)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    match = re.fullmatch(r'PASS (\S+) (\d+) report request cases\s*', run.stdout)
    assert match and int(match[2]) >= 432, run.stdout
    result = dict(php=match[1], cases=int(match[2]), failures=[])
    schema = subprocess.run(['php', str(Path(__file__).with_name('report_schema_46.php')), str(core)],
                            text=True, capture_output=True)
    assert schema.returncode == 0 and not schema.stderr and schema.stdout.strip() == 'PASS schema 6', schema
    result['schema'] = 6
    # Reproduce both sides of the previous regression with its own schema-3 fixture.
    with tempfile.TemporaryDirectory(prefix='reported-content-fixtures-') as temp:
        previous = Path(temp) / 'previous'
        for path in files + ['sources/content.php', probe.relative_to(core).as_posix()]:
            dest = previous / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show',
                                                       '9f0fca284492f3d656dc9e29a62f0835649606f0:' + path]))
        run, fixed = run_probe(previous / probe.relative_to(core), previous, Path(temp) / 'scratch')
        assert run.returncode == 0 and not fixed['failures'], fixed
        result['previous_cases'] = fixed['cases']
    historical = 'da77dc8ecfb3008173a3616004e450eab44832a8'
    with tempfile.TemporaryDirectory(prefix='reported-content-baseline-') as temp:
        baseline = Path(temp) / 'core'
        for path in files + ['sources/content.php']:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        run, old = run_probe(probe, baseline, Path(temp) / 'scratch')
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode != 0 and len(old['failures']) >= 145, old
        assert any(f['case'] == 'registry/config/language/template contracts' for f in old['failures'])
        assert any('Undefined variable $member' in f['error'] for f in old['failures'])
        assert all(f['case'].startswith(('form ', 'guard ', 'registry/')) for f in old['failures']), old
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert set(changed) == {'lang_custom/EN/report_content.ini', 'sources_custom/hooks/systems/addon_registry/reported_content.php', 'site/pages/modules_custom/report_content.php'}, changed
    php_files = [core / p for p in files if p.endswith('.php')] + [current, probe, core / 'sources/content.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'reported_content'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'reported_content-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=5, baseline_failures=old['failures'], changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'reported_content')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('REPORTED_CONTENT_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
