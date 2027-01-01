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
        assert result['compatibility_accepted'] is False, result
        transforms = []
        for path in sorted(scratch.glob('*.php')):
            run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
            transforms.append(dict(path=path.name, syntax_ok=run.returncode == 0, diagnostic=run.stdout + run.stderr))
            (output / path.name).write_bytes(path.read_bytes())
        result['transformed_syntax'] = transforms
    historical = '3f41d3445b33ee4ad2fcffd5035cf76b38621ab1'
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    # Keep the historical negative controls. Only accept the reviewed repair files
    # and a matching probe as an alternative, without changing publication policy.
    candidate = {
        'lang_custom/EN/workflows.ini': '1d4dd29bfe71680bd0068141d0143b3faa59ca57',
        'sources_custom/workflows.php': '9ebe253a317d90e9339ca1302217d755af3549e2',
        'sources_custom/workflows2.php': '2466d2f86fae736cc6bdaa60248f92540211ba3c',
        'adminzone/pages/modules_custom/admin_workflow.php': '9a65b815c3df8e3276edadf0314e31bd61eb3557',
        'docs/extended/probes/workflows-diagnostic.php': 'a6af3c22c3126eae158f0f483a5f64ae577b959c',
        'sources_custom/galleries2.php': '1f64977be661a02fc321491a63ea4bb9d4bc0639'
}
    if changed:
        assert set(changed) == set(candidate) - {str(probe.relative_to(core))}, changed
        for path, expected in candidate.items():
            actual = subprocess.check_output(['git', '-C', str(core), 'hash-object', '--', path], text=True).strip()
            assert actual == expected, path
        assert result['observed_unsupported_behaviors'] == [], result
        assert result['cases'] >= 69 and result['assertions'] >= 306, result
        assert len(transforms) == 3 and all(t['syntax_ok'] for t in transforms), transforms
    else:
        assert len(result['observed_unsupported_behaviors']) == 6, result
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    selected = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'workflows' not in {e['id'] for e in selected['addons']} and 'workflows' in selected['excluded']
    dest = output / 'rejected-package'
    dest.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(dest), 'workflows'], text=True, capture_output=True)
    assert run.returncode == 2 and 'excluded by Extended maintenance policy' in run.stderr, (run.stdout, run.stderr)
    assert not list(dest.iterdir())
    for mode in ['ALL', 'fixture', 'workflows']:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(core / '_tests/addon_export_exclusions_probe.php'), str(core / 'adminzone/pages/minimodules_custom/build_addons.php'), mode], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr and 'CORE_EXPORT_PASS ' + mode in run.stdout, (mode, run.stdout, run.stderr)
    result.update(core_commit=source_pin, syntax_checks=len(php_files), package_built=False, published=False,
                  maintenance_decision='owner_excluded_pending_repair_or_replacement', publication_rejected=True,
                  core_export_fixture_processes=3, diagnostic_only=True, reviewed_selection_unchanged=True,
                  source_unchanged_from=None if changed else historical, changed_payloads=changed,
                  source_sha256={p: hashlib.sha256((core / p).read_bytes()).hexdigest() for p in files})
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('WORKFLOWS_DIAGNOSTIC_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
