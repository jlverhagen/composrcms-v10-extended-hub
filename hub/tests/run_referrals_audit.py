"""Offline Referrals fixture/package verification; no site bootstrap or effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import shutil
import tempfile
import PIL
from PIL import Image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core = args.core.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/referrals-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/referrals.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1].split('\n    }', 1)[0])
    assert len(files) == len(set(files)) == 17
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core), str(output / 'probe-state')], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result['failures']
    assert result['cases'] >= 116 and result['checks'] >= 332, 'incomplete referrals fixture'
    # Exercise the actual site/forum SQL adapters, lifecycle and privacy assertions separately.
    lifecycle = core / 'docs/extended/probes/referrals-report-198.php'
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(lifecycle)],
                         text=True, capture_output=True)
    (output / 'lifecycle.stdout').write_text(run.stdout)
    (output / 'lifecycle.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    match = re.fullmatch(re.escape(result['php']) + r' PASS (\d+) checks', run.stdout.strip())
    assert match and int(match[1]) >= 356, run.stdout
    result['lifecycle_checks'] = int(match[1])
    support = ['sources/global.php', 'sources/notifications.php', 'sources/cns_join.php', 'sources/hooks/systems/ecommerce/usergroup.php', 'sources/hooks/systems/ecommerce/cart_orders.php']
    historical = 'd3a70a87f9077964b88045765776c1f1f9a83946'
    with tempfile.TemporaryDirectory(prefix='referrals-baseline-') as temp:
        baseline = Path(temp)
        for path in files:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        for path in support:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(core / path, dest)
        # Keep the v10 negative control independent of changes to the 10.05 API.
        legacy = baseline / 'legacy-probe.php'
        legacy.write_bytes(subprocess.check_output([
            'git', '-C', str(core), 'show',
            '7b63d4c8cdf30e9184b6c5e370c3f17322980e89:docs/extended/probes/referrals-isolated.php']))
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(legacy), str(baseline), str(output / 'baseline-state'), '--baseline'], text=True, capture_output=True)
        (output / 'baseline.stdout').write_text(run.stdout)
        (output / 'baseline.stderr').write_text(run.stderr)
        assert run.returncode != 0 and not run.stderr, (run.stdout, run.stderr)
        baseline_result = json.loads(run.stdout)
        assert len(baseline_result['failures']) >= 8, baseline_result
        assert any('parse_ini_file' in f['error'] or 'foreach' in f['error'] or 'Undefined array key' in f['error'] for f in baseline_result['failures']), baseline_result
        result['baseline_failures'] = baseline_result['failures']
    result['changed_payloads'] = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected_changes = {
        'adminzone/pages/modules_custom/admin_referrals.php',
        'lang_custom/EN/referrals.ini',
        'sources_custom/cns_join.php',
        'sources_custom/hooks/modules/members/referrals.php',
        'sources_custom/hooks/systems/addon_registry/referrals.php',
        'sources_custom/hooks/systems/ecommerce/cart_orders.php',
        'sources_custom/hooks/systems/ecommerce/usergroup.php',
        'sources_custom/hooks/systems/notifications/referral_staff.php',
        'sources_custom/hooks/systems/page_groupings/referrals.php',
        'sources_custom/hooks/systems/startup/referrals.php',
        'sources_custom/referrals.php',
        'text_custom/referrals.txt',
    }
    assert set(result['changed_payloads']) == expected_changes, result['changed_payloads']
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, lifecycle] + [core / p for p in support]
    transformed = [output / 'probe-state' / (name + '-transformed.php') for name in ['join', 'usergroup', 'cart']]
    for path in php_files + transformed:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    result['transformed_syntax_checks'] = len(transformed)
    result['pillow_version'] = PIL.__version__
    result['decoded_assets'] = []
    for image_info in result['images']:
        with Image.open(core / image_info['path']) as asset:
            asset.load()
            assert asset.format == 'PNG' and asset.size == (image_info['width'], image_info['height'])
            result['decoded_assets'].append({'path': image_info['path'], 'size': list(asset.size), 'rgba_sha256': hashlib.sha256(asset.convert('RGBA').tobytes()).hexdigest()})
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'referrals'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'referrals-10.x.tar'
    count = 0
    with tarfile.open(tar_path) as archive:
        assert sorted(archive.getnames()) == sorted(files + ['addon.inf'])
        metadata = archive.extractfile('addon.inf').read().decode('utf-8')
        for field, value in {'name': 'referrals', 'version': '10.05',
                             'extended_distribution': 'composrcms-v10-extended',
                             'min_cms_version': '2026.12.1-alpha.45',
                             'extended_install_api': 'referrals-1'}.items():
            assert re.findall(r'^' + field + r'="([^"]*)"$', metadata, re.M) == [value], field
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == 17
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=count,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry=next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id']=='referrals')
        assert entry['sha256'] == result['package_sha256']
        assert entry['version'] == '10.05'
        assert entry['extended_compatibility'] == {
            'distribution': 'composrcms-v10-extended', 'minimum': '2026.12.1-alpha.45',
            'install_api': 'referrals-1'}
        result['full_candidate_identity_matches']=True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('REFERRALS_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
