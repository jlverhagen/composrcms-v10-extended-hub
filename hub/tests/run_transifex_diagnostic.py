"""Diagnostic-only retired API integration; all external/project/file effects isolated."""
import argparse
import hashlib
import json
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
    probe = core / 'docs/extended/probes/transifex-diagnostic.php'
    registry = 'sources_custom/hooks/systems/addon_registry/transifex.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 6
    historical = '35e555277d7651bbe454c26d912e2692d910fafb'
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        assert (core / path).read_bytes() == subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]), path
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True, timeout=20)
    (output / 'native.stdout').write_text(run.stdout)
    assert not run.stderr and run.returncode == 0, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['harness_failures'] and result['compatibility_accepted'] is False, result
    assert len(result['observed_unsupported_behaviors']) == 12, result
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    selection = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'transifex' not in {entry['id'] for entry in selection['addons']}
    assert 'transifex' in selection['excluded']
    rejected = output / 'rejected-package'
    rejected.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(rejected), 'transifex'], text=True, capture_output=True)
    assert run.returncode == 2 and 'excluded by Extended maintenance policy' in run.stderr, (run.stdout, run.stderr)
    assert not list(rejected.iterdir())
    for mode in ['ALL', 'fixture', 'transifex']:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(core / '_tests/addon_export_exclusions_probe.php'), str(core / 'adminzone/pages/minimodules_custom/build_addons.php'), mode], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr and 'CORE_EXPORT_PASS ' + mode in run.stdout, (mode, run.stdout, run.stderr)
    result.update(maintenance_decision='owner_excluded', publication_rejected=True, core_export_fixture_processes=3)
    result.update(syntax_checks=len(php_files), reviewed_selection_unchanged=True,
                  core_commit=subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip(),
                  source_unchanged_from=historical, source_sha256={p:hashlib.sha256((core / p).read_bytes()).hexdigest() for p in files},
                  package_built=False, published=False)
    (output / 'summary.json').write_text(json.dumps(result, indent=2)+'\n')
    print('TRANSIFEX_DIAGNOSTIC_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
