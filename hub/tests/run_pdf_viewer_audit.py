"""Offline PDF viewer fixture/package verification; no site bootstrap or effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile

from check_pdf_staging import LEGACY, MODERN, digest, identify


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--identify', action='store_true')
    args = parser.parse_args()
    core = args.core.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/pdf-viewer-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/pdf_viewer.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1])
    if len(files) != len(set(files)):
        raise ValueError('Duplicate viewer registry path')
    for name in files:
        path = core / name
        if not path.is_file() or path.resolve() != path or core not in path.parents:
            raise ValueError(f'Unexpected registry path: {name}')
    version = identify({name: digest((core / name).read_bytes()) for name in files})
    if args.identify:
        print(version)
        return
    if not __debug__:
        raise RuntimeError('Audit requires Python assertions')
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    if version == LEGACY:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
        (output / 'native.stdout').write_text(run.stdout)
        (output / 'native.stderr').write_text(run.stderr)
        assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
        result = json.loads(run.stdout)
        changed = []
        for path in files:
            old = subprocess.check_output(['git', '-C', str(core), 'show', '9701ec650adfdb2aeb5dd6c58587d62d00ed8147:' + path])
            if (core / path).read_bytes() != old:
                changed.append(path)
        assert changed == ['sources_custom/hooks/systems/addon_registry/pdf_viewer.php', 'data_custom/pdf_viewer/web/viewer.js']
        result['changed_payloads'] = changed
    elif version == MODERN:
        result = {'probe': 'reviewed inventory and native packaging only'}
    else:
        raise ValueError('Missing version audit')
    result['pdfjs_version'] = version
    php_files = [core / p for p in files if p.endswith('.php')] + ([probe] if version == LEGACY else []) + [core / 'sources/media_renderer.php', core / 'sources/hooks/systems/media_rendering/pdf.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'pdf_viewer'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'pdf_viewer-10.x.tar'
    seen = set()
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            assert member.isfile() and member.name not in seen
            seen.add(member.name)
            if member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
    assert seen == set(files) | {'addon.inf'}
    count = len(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=count,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry=next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id']=='pdf_viewer')
        assert entry['sha256']==result['package_sha256']
        result['full_candidate_identity_matches']=True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PDF_VIEWER_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
