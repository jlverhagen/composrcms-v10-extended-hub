"""Unchanged Unslider block/template and package with native Core Tempcode, captured pages."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from PIL import Image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/unslider-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/unslider.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 17
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    historical = '2d3426e1aa2cb05af26c46728b271183cb908d56'
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        assert (core / path).read_bytes() == subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]), path
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result
    rows = result.pop('render_cases')
    # Empty page lists return empty Tempcode in the six omitted combinations.
    assert len(rows) == 60
    row_path = output / 'block-parameters.json'
    row_path.write_text(json.dumps(rows, indent=2)+'\n')
    template_probe = core / 'docs/extended/probes/unslider-tempcode.php'
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(template_probe), str(core), str(row_path), str(output / 'rendered-initializers.json')], text=True, capture_output=True)
    (output / 'tempcode.stdout').write_text(run.stdout)
    (output / 'tempcode.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    native = json.loads(run.stdout)
    assert not native['failures'] and native['cases'] == 60, native
    result['native_tempcode'] = native
    images = [core / p for p in files if p.endswith('.jpg')]
    assert len(images) == 4
    for path in images:
        with Image.open(path) as image:
            image.load()
            assert image.format == 'JPEG'
    result['jpeg_decodes'] = len(images)
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, template_probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'unslider'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'unslider-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=17, unchanged_from=historical, changed_payloads=[],
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'unslider')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('UNSLIDER_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
