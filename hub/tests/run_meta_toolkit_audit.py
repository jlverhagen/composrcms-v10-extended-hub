"""Offline Meta Toolkit fixtures; never use a live site, SQL connection or shell export."""
import argparse
import sys
from w15_payload import current_payload, verify_members
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import tarfile

BASELINE = '0cd821b8fa661725956dda2791564ed8591c708f'
CHANGED = ['sources_custom/database_relations.php', 'sources_custom/string_scan.php',
           'adminzone/pages/minimodules_custom/sql_dump.php',
           'adminzone/pages/minimodules_custom/admin_generate_adhoc_upgrade.php',
           'sources_custom/install_headless.php']
SUPPORT = ['sources/database_relations.php', 'sources/database/shared/mysql.php']


def fixtures(root):
    files = {
        'site/top.php': "<?php do_lang('PUBLIC'); // {!TEMPLATE}\n",
        'site/nested/deep.php': "<?php do_lang_tempcode('DEEP');\n",
        'site/custom/ignored.php': "<?php do_lang('IGNORED');\n",
        'lang/EN/fixture.ini': '[strings]\nPUBLIC=Public\nDEEP=Deep\nTEMPLATE=Template\nCONFIG_OPTION_FIXTURE=Option\n',
        'lang/ZZ/fixture.ini': '[strings]\nPUBLIC=Translated\n',
        'sources/blocks/fixture.php': "<?php $db->create_table('sample', array());\n",
        'sources_custom/blocks/fixture.php': "<?php $db->create_table('custom_table', array());\n",
        'scan/alien.txt': 'owned fixture',
        'scan/nested/child.php': '<?php // owned fixture\n',
        '_config.php': 'original fixture config',
        'sources/version.php': '<?php // fixture version\n',
    }
    for path, data in files.items():
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(data)
    for path in ['safe_mode_temp', 'exports/addons']:
        (root / path).mkdir(parents=True)


def probe_run(probe, source, mode, dest):
    with tempfile.TemporaryDirectory(prefix='meta-toolkit-owned-') as temp:
        owned = Path(temp)
        fixtures(owned)
        # PHP baseline cannot execute shell commands even if a source regression reintroduces one.
        cmd = ['php', '-d', 'display_errors=stderr', '-d', 'disable_functions=shell_exec,exec,system,passthru,popen,proc_open',
               str(probe), str(source), str(owned), mode]
        run = subprocess.run(cmd, text=True, capture_output=True, timeout=60)
        (dest / (mode + '.stdout')).write_text(run.stdout)
        (dest / (mode + '.stderr')).write_text(run.stderr)
        state = json.loads((owned / 'state.json').read_text()) if (owned / 'state.json').is_file() else {}
        return run, state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/meta-toolkit-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/meta_toolkit.php'
    files = json.loads(subprocess.check_output(['php', '-r', 'require $argv[1]; echo json_encode((new Hook_addon_registry_meta_toolkit())->get_file_list(), JSON_THROW_ON_ERROR);', str(registry)], text=True))
    current = current_payload(core, files, 15, 16)
    pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    epoch = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (epoch, epoch))
    if not current:
        with tempfile.TemporaryDirectory(prefix='meta-toolkit-baseline-') as temp:
            baseline = Path(temp)
            for path in files + SUPPORT:
                dest = baseline / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(core / path, dest)
            for path in CHANGED:
                (baseline / path).write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', BASELINE + ':' + path]))
            base_out = output / 'baseline'
            base_out.mkdir()
            old, _ = probe_run(probe, baseline, 'main', base_out)
            assert old.returncode != 0 and not old.stderr, (old.stdout, old.stderr)
            baseline_result = json.loads(old.stdout)
            assert len(baseline_result['failures']) >= 5, baseline_result
            old_upgrade, _ = probe_run(probe, baseline, 'upgrade', base_out)
            assert old_upgrade.returncode != 0 and 'filemtime()' in old_upgrade.stderr, (old_upgrade.stdout, old_upgrade.stderr)
            baseline_result['upgrade_diagnostic'] = old_upgrade.stderr
    native_out = output / 'native'
    native_out.mkdir()
    run, _ = probe_run(probe, core, 'main', native_out)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result
    mode_results = []
    modes = ['schema', 'schemas', 'tables', 'strings']
    if current:
        for test in ('test_meta_toolkit.py', 'test_meta_exports.py', 'test_meta_language_report.py'):
            run = subprocess.run([sys.executable, str(core / 'tools/extended' / test)],
                                 text=True, capture_output=True)
            assert run.returncode == 0 and not run.stderr, (test, run.stdout, run.stderr)
            mode_results.append({'mode': test, 'result': 'pass'})
    else:
        modes += ['sql', 'tar', 'upgrade']
    for mode in modes:
        run, state = probe_run(probe, core, mode, native_out)
        assert run.returncode == 0 and not run.stderr, (mode, run.stdout, run.stderr)
        assert state.get('checks', 0) > 0, (mode, state)
        if mode == 'sql':
            assert run.stdout == 'FIXTURE SQL\n'
        elif mode == 'tar':
            assert len(state['tar_folders']) == 1 and state['tar_folders'][0][0] == 'captured-tar'
        elif mode == 'schema':
            assert 'CREATE TABLE cms_sample' in run.stdout and 'InnoDB' in run.stdout
        elif mode == 'schemas':
            assert len(state['zip_files']) == 2 and all(f['name'].endswith('.sql') for f in state['zip_files'])
        elif mode == 'tables':
            assert 'sample' in run.stdout and 'AUTO' in run.stdout
        elif mode == 'strings':
            assert 'PUBLIC' in run.stdout
            if current:
                assert 'File coverage for EN' in run.stdout and 'fixture.ini' in run.stdout
                assert 'Core usage estimates' in run.stdout
            else:
                assert 'Summary' in run.stdout
        elif mode == 'upgrade':
            assert run.stdout == 'FIXTURE TAR' and len(state['tar_files']) == 1
            assert state['tar_files'][0][1] == 'sources/blocks/fixture.php'
        mode_results.append({'mode': mode, 'checks': state['checks'], 'result': 'pass', 'effects': 'fixture services only'})
    if not current:
        result['baseline_failures'] = baseline_result['failures']
        result['baseline_upgrade_diagnostic'] = baseline_result['upgrade_diagnostic']
    result['component_modes'] = mode_results
    php_files = [core / p for p in files if p.endswith('.php')] + [probe] + [core / p for p in SUPPORT]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    subprocess.run(['bash', '-n', str(core / 'line_count.sh')], check=True, capture_output=True)
    # Execute source counter only against the isolated text fixture, never against a site tree.
    with tempfile.TemporaryDirectory(prefix='meta-counter-owned-') as temp:
        Path(temp, 'sample.php').write_text('one\ntwo\n')
        count = subprocess.run(['bash', str(core / 'line_count.sh')], cwd=temp, text=True, capture_output=True)
        assert count.returncode == 0 and not count.stderr and int(count.stdout) == 2, (count.stdout, count.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'meta_toolkit'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'meta_toolkit-10.x.tar'
    payloads = 0
    with tarfile.open(tar_path) as archive:
        verify_members(archive, files)
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                payloads += 1
    assert payloads == len(files)
    result.update(core_commit=pin, snapshot_mtime_epoch=epoch, syntax_checks=len(php_files),
                  shell_syntax_checks=1, shell_fixture_lines=2, package_payloads=payloads,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'meta_toolkit')
        assert entry['sha256'] == result['package_sha256'], 'Audited TAR must match full-candidate identity'
        result['full_candidate_identity_matches'] = True
    result['payload_profile'] = 'current' if current else 'legacy'
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('META_TOOLKIT_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
