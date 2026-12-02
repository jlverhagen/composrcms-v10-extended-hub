"""Offline Purrrr image seed fixture/package verification; no site bootstrap or effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import warnings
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
    probe = core / 'docs/extended/probes/purrrr-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/purrrr.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1].split('\n    }', 1)[0])
    assert len(files) == len(set(files)) == 83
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
    for path in files:
        assert (core / path).read_bytes() == subprocess.check_output(['git', '-C', str(core), 'show', '09140dc5cfa77a07f600b0f490d3db1549f711f7:' + path]), path
    result['production_source_unchanged'] = True
    result['pillow_version'] = PIL.__version__
    result['decoded_assets'] = []
    warnings.simplefilter('error')
    for info in result['images']:
        with Image.open(core / info['path']) as asset:
            asset.load()
            assert asset.format == 'JPEG' and asset.size == (info['width'], info['height'])
            result['decoded_assets'].append({'path': info['path'], 'format': 'JPEG', 'size': list(asset.size), 'rgb_sha256': hashlib.sha256(asset.convert('RGB').tobytes()).hexdigest()})
    assert len(result['decoded_assets']) == 80
    result['decoded_jpegs'] = 80
    result['decoding_limits'] = 'Pillow JPEG decoding and RGB hashes only; no thumbnail visual/semantic correctness, browser/CMS rendering or photo reuse-rights/security acceptance.'
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources_custom/iotds2.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'purrrr'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'purrrr-10.x.tar'
    count = 0
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == 83
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=count,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry=next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id']=='purrrr')
        assert entry['sha256']==result['package_sha256']
        result['full_candidate_identity_matches']=True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PURRRR_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
