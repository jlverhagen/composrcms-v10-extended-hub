"""Diagnostic account-sync evidence using native owned SQLite; no remote or CMS writes."""
import argparse
import hashlib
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
    script = core / 'docs/extended/probes/user-sync-diagnostic.php'
    files = re.findall(r"'([^']+)'", (core / 'sources_custom/hooks/systems/addon_registry/user_sync.php').read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 5
    pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    epoch = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    historical = '651c29cd58fb66100dd696256dae6c3296498fb4'
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        assert (core / path).read_bytes() == subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]), path
        os.utime(core / path, (epoch, epoch))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(script), str(core)], text=True, capture_output=True, timeout=30)
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['harness_failures'] and result['compatibility_accepted'] is False, result
    assert len(result['observed_unsupported_behaviors']) == 14, result
    syntax = [core / path for path in files] + [script]  # sample is PHP source, not activated
    for path in syntax:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    selected = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'user_sync' not in {e['id'] for e in selected['addons']} and 'user_sync' in selected['excluded']
    dest = output / 'rejected-package'
    dest.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(dest), 'user_sync'], text=True, capture_output=True)
    assert run.returncode == 2 and 'excluded by Extended maintenance policy' in run.stderr, (run.stdout, run.stderr)
    assert not list(dest.iterdir())
    for mode in ['ALL', 'fixture', 'user_sync']:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(core / '_tests/addon_export_exclusions_probe.php'), str(core / 'adminzone/pages/minimodules_custom/build_addons.php'), mode], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr and 'CORE_EXPORT_PASS ' + mode in run.stdout, (mode, run.stdout, run.stderr)
    result.update(core_commit=pin, source_unchanged_from=historical, syntax_checks=len(syntax),
                  source_sha256={path:hashlib.sha256((core / path).read_bytes()).hexdigest() for path in files},
                  maintenance_decision='owner_excluded_pending_replacement', reviewed_selection_unchanged=True,
                  core_export_fixture_processes=3, publication_rejected=True, package_built=False, published=False)
    (output / 'summary.json').write_text(json.dumps(result, indent=2)+'\n')
    print('USER_SYNC_DIAGNOSTIC_SUMMARY '+json.dumps(result))


if __name__ == '__main__':
    main()
