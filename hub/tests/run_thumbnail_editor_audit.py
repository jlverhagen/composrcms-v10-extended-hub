"""Exercise the isolated Thumbnail Editor and compare package payloads with the historical baseline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile


MODES = ['helpers', 'normal', 'denied', 'missing_file_param', 'missing_thumb_param', 'array_file', 'bad_path', 'traversal', 'missing_source', 'corrupt_source', 'default_size', 'zero_thumb', 'negative_thumb', 'crop', 'zero_crop', 'missing_crop', 'array_crop', 'partial_preview', 'post_size', 'large_get']


def run_probe(probe, root, scratch):
    results = []
    for mode in MODES:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(root), str(scratch / mode), mode], text=True, capture_output=True)
        assert not run.stderr, (mode, run.stdout, run.stderr)
        result = json.loads(run.stdout)
        assert bool(run.returncode) == bool(result['failures']), (mode, result)
        results.append(result)
    result = dict(results[0])
    result.update(assertions=sum(x['assertions'] for x in results), cases=sum(x['cases'] for x in results),
                  failures=[f for x in results for f in x['failures']], process_results=results)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/thumbnail-editor-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/thumbnail_editor.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    symbol = 'sources_custom/hooks/systems/symbols/THUMBNAIL_EDITOR.php'
    original = [p for p in files if p != symbol]
    assert len(original) == 9 and len(files) == len(set(files))
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    with tempfile.TemporaryDirectory(prefix='thumbnail_editor-fixtures-') as temp:
        result = run_probe(probe, core, Path(temp))
    (output / 'native.json').write_text(json.dumps(result, indent=2)+'\n')
    assert not result['failures'], result
    historical = 'b57b8590cb3ba3f3b516d820a4eb2d273a946b7c'
    with tempfile.TemporaryDirectory(prefix='thumbnail_editor-baseline-') as temp:
        baseline = Path(temp) / 'core'
        for path in original + ['sources/images.php']:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        old = run_probe(probe, baseline, Path(temp) / 'scratch')
        (output / 'baseline.json').write_text(json.dumps(old, indent=2)+'\n')
        assert len(old['failures']) >= 15, old
        assert any('Undefined array key' in f['error'] for f in old['failures']), old
        assert any('crop destination' in f['case'] for f in old['failures']), old
    changed = [p for p in original if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected = {'data_custom/upload-crop/upload_crop_v1.2.php'}
    if symbol in files:
        changed.append(symbol)
        template = 'themes/default/templates_custom/MEDIA_IMAGE_WEBSAFE.tpl'
        expected.update({symbol, registry, template})
        installer = (core / 'sources/addons2.php').read_text()
        if 'function thumbnail_editor_template_conflict()' in installer:
            guard = installer.split('function thumbnail_editor_template_conflict()', 1)[1].split('\n}', 1)[0]
            historical_template = subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + template])
            for payload in [historical_template, (core / template).read_bytes()]:
                assert hashlib.sha256(payload).hexdigest() in guard, 'review the stock template fingerprints before packaging'
    assert set(changed) == expected, changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'thumbnail_editor'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'thumbnail_editor-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=len(files), baseline_failures=old['failures'], changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'thumbnail_editor')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('THUMBNAIL_EDITOR_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
