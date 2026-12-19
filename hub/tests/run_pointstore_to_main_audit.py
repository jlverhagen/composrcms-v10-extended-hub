"""Offline Pointstore to main fixture/package verification; no site bootstrap or effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core = args.core.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/pointstore-to-main-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/pointstore_to_main.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 3
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result['failures']
    assert result['cases'] >= 292 and result['checks'] >= 5529, result
    result['baseline_modes'] = []
    # Reproduce the historical failures with the exact probe and support
    # files from the last reviewed release. The current probe above also
    # needs the pricing, permissions, wizard and PayPal implementation.
    fixture = '857b41a0e953bdaaf9ef6d0a1a1114a5399a3315'
    result['baseline_fixture'] = fixture
    historical = '575dca9f5fdcd632c97fc2edea8b8becc8d9e669'
    target = 'sources_custom/hooks/systems/ecommerce/custom.php'
    original = subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + target], text=True)
    for mode in ('original', 'query_only'):
        with tempfile.TemporaryDirectory(prefix='pointstore-baseline-') as temp:
            baseline = Path(temp)
            baseline_probe = baseline / probe.relative_to(core)
            for path in files + ['sources/ecommerce.php', probe.relative_to(core).as_posix()]:
                dest = baseline / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', fixture + ':' + path]))
            text = original
            if mode == 'query_only':
                text = text.replace("array('id', 'c_title', 'c_cost')", "array('id', 'c_title', 'c_cost', 'c_mail_subject', 'c_mail_body')")
            (baseline / target).write_text(text)
            run = subprocess.run(['php', '-d', 'display_errors=stderr', str(baseline_probe), str(baseline)], text=True, capture_output=True)
            (output / (mode + '.stdout')).write_text(run.stdout)
            (output / (mode + '.stderr')).write_text(run.stderr)
            assert run.returncode != 0 and not run.stderr, (run.stdout, run.stderr)
            failures = json.loads(run.stdout)['failures']
            # Historical callbacks also fulfilled every non-completed status.
            skipped = [f for f in failures if f['case'].startswith('skip ')]
            assert [f['case'] for f in skipped] == [
                'skip ' + status for status in ('Pending', 'Cancelled', 'SCancelled', 'Refunded', 'Failed', '')
            ], skipped
            expected_key = 'c_mail_subject' if mode == 'original' else 'cp_mail_body'
            assert all(expected_key in f['error'] for f in skipped), skipped
            mail_failures = [f for f in failures if f not in skipped]
            assert len(mail_failures) == (2 if mode == 'original' else 1), failures
            key = 'c_mail_subject' if mode == 'original' else 'cp_mail_body'
            assert all(key in f['error'] and f['case'].startswith('custom fulfillment mail') for f in mail_failures), failures
            result['baseline_modes'].append({'mode': mode, 'failures': failures})
    changed = [path for path in files if (core / path).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path])]
    assert changed == [registry.relative_to(core).as_posix(), target, 'sources_custom/hooks/systems/ecommerce/permission.php'], changed
    result['changed_payloads'] = changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources/ecommerce.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'pointstore_to_main'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'pointstore_to_main-10.x.tar'
    count = 0
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == 3
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=count,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry=next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id']=='pointstore_to_main')
        assert entry['sha256']==result['package_sha256']
        result['full_candidate_identity_matches']=True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('POINTSTORE_TO_MAIN_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
