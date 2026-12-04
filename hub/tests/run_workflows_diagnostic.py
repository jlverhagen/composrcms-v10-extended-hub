"""Legacy Workflows diagnostics with exact Core override integration and captured effects."""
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
    probe = core / 'docs/extended/probes/workflows-diagnostic.php'
    registry = 'sources_custom/hooks/systems/addon_registry/workflows.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    assert len(files) == len(set(files)) == 18
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='workflows-transforms-') as temp:
        scratch = Path(temp)
        run, result = run_probe(probe, core, scratch)
        (output / 'native.stdout').write_text(run.stdout)
        assert run.returncode == 0 and not result['harness_failures'], result
        assert result['compatibility_accepted'] is False and len(result['observed_unsupported_behaviors']) == 6, result
        transforms = []
        for path in sorted(scratch.glob('*.php')):
            run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
            transforms.append(dict(path=path.name, syntax_ok=run.returncode == 0, diagnostic=run.stdout + run.stderr))
            (output / path.name).write_bytes(path.read_bytes())
        result['transformed_syntax'] = transforms
    historical = '3f41d3445b33ee4ad2fcffd5035cf76b38621ab1'
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert changed == [], changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'workflows'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'workflows-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=18, changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    selected = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'workflows' not in {e['id'] for e in selected['addons']} and 'workflows' not in selected['excluded']
    result.update(maintenance_decision='owner_decision_pending', diagnostic_only=True,
                  reviewed_selection_unchanged=True, source_unchanged_from=historical,
                  source_sha256={p: hashlib.sha256((core / p).read_bytes()).hexdigest() for p in files})
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('WORKFLOWS_DIAGNOSTIC_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
