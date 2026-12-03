"""Diagnostic-only unchanged stress loader, with all side effects captured. Not compatibility acceptance."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/stress-test-diagnostic.php'
    registry = 'sources_custom/hooks/systems/addon_registry/stress_test.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 2
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    historical = 'feb2c44e1776ab0d36c9e7ad5057e29c38ffb0d9'
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        assert (core / path).read_bytes() == subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]), path
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['harness_failures'] and result['compatibility_accepted'] is False, result
    assert len(result['observed_unsupported_behaviors']) == 7, result
    php_files = [core / p for p in files] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    # Owner excluded publication. The diagnostic no longer builds even a provisional archive.
    rejected = output / 'rejected-package'
    rejected.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(rejected), 'stress_test'], text=True, capture_output=True)
    assert run.returncode == 2 and 'excluded by Extended maintenance policy' in run.stderr, (run.stdout, run.stderr)
    assert not list(rejected.iterdir())
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=0, unchanged_from=historical, changed_payloads=[],
                  maintenance_decision='owner_excluded', publication_rejected=True, published=False)
    selection = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'stress_test' not in {a['id'] for a in selection['addons']}
    assert 'stress_test' in selection['excluded']
    core_export_modes = ['ALL', 'fixture', 'stress_test']
    for mode in core_export_modes:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(core / '_tests/addon_export_exclusions_probe.php'), str(core / 'adminzone/pages/minimodules_custom/build_addons.php'), mode], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr and 'CORE_EXPORT_PASS ' + mode in run.stdout, (mode, run.stdout, run.stderr)
    result['core_export_fixture_processes'] = len(core_export_modes)
    result['reviewed_selection_unchanged'] = True
    result['package_scope'] = 'owner-excluded; export rejected before source execution; no archive generated'
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('STRESS_TEST_DIAGNOSTIC_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
