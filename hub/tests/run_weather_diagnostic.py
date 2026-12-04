"""Legacy Weather diagnostics with all transport, CMS and schema effects captured."""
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
    probe = core / 'docs/extended/probes/weather-diagnostic.php'
    registry = 'sources_custom/hooks/systems/addon_registry/weather.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    assert len(files) == len(set(files)) == 5
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run, result = run_probe(probe, core, 'diagnostic')
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['harness_failures'], result
    assert result['compatibility_accepted'] is False, result
    assert len(result['observed_unsupported_behaviors']) == 17, result
    historical = '6dfdc0ee3ca99713646e5efba2c31fdd10149d64'
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert changed == [], changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    selected = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'weather' not in {e['id'] for e in selected['addons']} and 'weather' in selected['excluded']
    dest = output / 'rejected-package'
    dest.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(dest), 'weather'], text=True, capture_output=True)
    assert run.returncode == 2 and 'excluded by Extended maintenance policy' in run.stderr, (run.stdout, run.stderr)
    assert not list(dest.iterdir())
    for mode in ['ALL', 'fixture', 'weather']:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(core / '_tests/addon_export_exclusions_probe.php'), str(core / 'adminzone/pages/minimodules_custom/build_addons.php'), mode], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr and 'CORE_EXPORT_PASS ' + mode in run.stdout, (mode, run.stdout, run.stderr)
    result.update(core_commit=source_pin, syntax_checks=len(php_files), package_built=False, published=False,
                  maintenance_decision='owner_excluded_pending_replacement', publication_rejected=True,
                  core_export_fixture_processes=3, diagnostic_only=True, reviewed_selection_unchanged=True,
                  source_unchanged_from=historical,
                  source_sha256={p: hashlib.sha256((core / p).read_bytes()).hexdigest() for p in files})
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('WEATHER_DIAGNOSTIC_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
