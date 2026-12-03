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
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(baseline), str(output / 'baseline-state'), '--baseline'], text=True, capture_output=True)
        (output / 'baseline.stdout').write_text(run.stdout)
        (output / 'baseline.stderr').write_text(run.stderr)
        assert run.returncode != 0 and not run.stderr, (run.stdout, run.stderr)
        baseline_result = json.loads(run.stdout)
        assert len(baseline_result['failures']) >= 8, baseline_result
        assert any('parse_ini_file' in f['error'] or 'foreach' in f['error'] or 'Undefined array key' in f['error'] for f in baseline_result['failures']), baseline_result
        result['baseline_failures'] = baseline_result['failures']
    result['changed_payloads'] = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert len(result['changed_payloads']) == 7, result['changed_payloads']
    php_files = [core / p for p in files if p.endswith('.php')] + [probe] + [core / p for p in support]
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
        assert entry['sha256']==result['package_sha256']
        result['full_candidate_identity_matches']=True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('REFERRALS_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
