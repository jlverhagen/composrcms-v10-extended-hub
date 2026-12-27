"""Actual static export sources in a fixture namespace; application effects captured, native file reads owned scratch only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from w15_payload import verify_members


# Last reviewed pin using the original #211 fixture and generated mailer.
LEGACY = '9f0fca284492f3d656dc9e29a62f0835649606f0'


def run_probe(probe, root, scratch):
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(root), str(scratch)], text=True, capture_output=True)
    assert not run.stderr, (run.stdout, run.stderr)
    return run, json.loads(run.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/static-export-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/static_export.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 4
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    revised = any((core / path).read_bytes() != subprocess.check_output(
        ['git', '-C', str(core), 'show', LEGACY + ':' + path]) for path in files)
    with tempfile.TemporaryDirectory(prefix='static-export-fixtures-') as temp:
        scratch = Path(temp) / 'scratch'
        run, result = run_probe(probe, core, scratch)
        assert run.returncode == 0 and not result['failures'], result
        generated_count = len(result['generated_mailer_files'])
        if revised:
            assert result['confirmed_tar'] is True and generated_count == 0
            with tarfile.open(scratch / 'verified.tar', 'r:') as archive:
                assert archive.getnames() == ['page-1.htm', 'page-2.htm', 'image-1.png']
                assert all(m.isfile() and m.mode == 0o644 and m.mtime == 0 for m in archive)
                first = archive.extractfile('page-1.htm').read()
                assert b'href="page-2.htm"' in first and b'src="image-1.png"' in first
                assert b'Public news' in archive.extractfile('page-2.htm').read()
                image = archive.extractfile('image-1.png').read()
                assert image.startswith(b'\x89PNG\r\n\x1a\n') and b'unwanted-metadata' not in image
        else:
            assert not result.get('confirmed_tar') and generated_count > 0
        for generated in result['generated_mailer_files']:
            check = subprocess.run(['php', '-l', generated], text=True, capture_output=True)
            assert check.returncode == 0 and not check.stderr, (check.stdout, check.stderr)
        result['generated_mailer_syntax_checks'] = generated_count
        result.pop('generated_mailer_files')
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    historical = '48fd78a45e5ea6ce2b91497d63fabbd3d03d219c'
    with tempfile.TemporaryDirectory(prefix='static-export-baseline-') as temp:
        baseline = Path(temp) / 'core'
        for path in files:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        # Replay the historical source with its original assertions, never the new plan UI.
        legacy_probe = Path(temp) / 'legacy.php'
        legacy_probe.write_bytes(subprocess.check_output(
            ['git', '-C', str(core), 'show', LEGACY + ':' + probe.relative_to(core).as_posix()]))
        run, old = run_probe(legacy_probe, baseline, Path(temp) / 'scratch')
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode != 0 and len(old['failures']) >= 10, old
        assert all(f['case'].startswith(('registry/', 'dependency ', 'sitemap callback ', 'entry export ')) for f in old['failures']), old
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected = {registry, 'sources_custom/static_export.php', 'adminzone/pages/minimodules_custom/static_export.php'}
    if revised:
        expected.add('sources_custom/hooks/systems/page_groupings/static_export.php')
    assert set(changed) == expected, changed
    php_files = [core / p for p in files] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'static_export'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'static_export-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        verify_members(archive, files)
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=4, baseline_failures=old['failures'], changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'static_export')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('STATIC_EXPORT_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
