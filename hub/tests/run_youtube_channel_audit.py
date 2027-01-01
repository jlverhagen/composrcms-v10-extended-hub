"""YouTube Channel block with captured transport, native date/templates and package identity."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tarfile
import tempfile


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
    probe = core / 'docs/extended/probes/youtube-channel-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/youtube_channel_integration_block.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    extra = {'sources_custom/youtube_channel.php', 'sources_custom/hooks/systems/cron/youtube_channel.php', 'themes/default/javascript_custom/youtube_channel.js'}
    modern = 'sources_custom/youtube_channel.php' in files
    original_probe = probe
    if modern:
        assert extra <= set(files)
        probe = core / 'docs/extended/probes/youtube-channel-cron.php'
    assert len(files) == len(set(files)) == (15 if modern else 12)
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    vectors = output / 'vectors.json'
    def probe_json(script, vector_path, source=None):
        cmd = ['php', '-d', 'display_errors=stderr', str(script), str(core), str(vector_path)]
        if source is not None:
            cmd.append(str(source))
        run = subprocess.run(cmd, text=True, capture_output=True, timeout=45)
        assert not run.stderr, (run.stdout, run.stderr)
        return run, json.loads(run.stdout)
    run, result = probe_json(probe, vectors)
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    template_probe = core / 'docs/extended/probes/youtube-channel-tempcode.php'
    run, templates = probe_json(template_probe, vectors)
    (output / 'templates.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not templates['failures'], templates
    result['native_tempcode'] = templates
    historical = 'd1b0949e895b226f2e2f9b995bb1279127cd6e5f'
    changed = [p for p in files if p in extra or (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected = {'sources_custom/blocks/youtube_channel.php', 'themes/default/templates_custom/BLOCK_YOUTUBE_CHANNEL_STYLE.tpl'}
    if modern:
        expected.update(extra | {registry, 'lang_custom/EN/youtube_channel.ini', 'themes/default/templates_custom/BLOCK_YOUTUBE_CHANNEL.tpl'})
    assert set(changed) == expected, changed
    with tempfile.TemporaryDirectory(prefix='youtube-baseline-') as temp:
        baseline = Path(temp)
        for path in files:
            if path not in extra and path.endswith(('.php', '.tpl')):
                dest = baseline / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        old_vectors = baseline / 'vectors.json'
        run, old = probe_json(original_probe, old_vectors, baseline)
        (output / 'baseline.stdout').write_text(run.stdout)
        names = {f['case'] for f in old['failures']}
        assert run.returncode != 0 and {'empty playlist', 'missing snippet thumbnails', 'invalid duration 1', 'malformed statistics'} <= names, old
        assert any('TypeError:' in f['error'] for f in old['failures']), old
        run, old_templates = probe_json(template_probe, old_vectors, baseline)
        (output / 'baseline-templates.stdout').write_text(run.stdout)
        assert run.returncode != 0 and any(f['case'] == 'embed condition contract' for f in old_templates['failures']), old_templates
    result['baseline_failures'] = old['failures']
    result['baseline_template_failures'] = old_templates['failures']
    from PIL import Image
    image_paths = [p for p in files if p.endswith(('.gif', '.png'))]
    for path in image_paths:
        with Image.open(core / path) as picture:
            picture.load()
            assert picture.width > 0 and picture.height > 0
    result['image_decodes'] = len(image_paths)
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, template_probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'youtube_channel_integration_block'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'youtube_channel_integration_block-10.01.x.tar' if modern else tars / 'youtube_channel_integration_block-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=len(files), changed_payloads=changed,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    if result['php'].startswith('8.2.') and not (output.parent / 'reviewed-candidate/catalogue.json').is_file():
        full = output.parent / 'reviewed-candidate'
        # Match target TAR metadata timestamps for the complete unsigned candidate.
        for item in core.rglob('*'):
            if item.is_file() and '.git' not in item.parts:
                os.utime(item, (snapshot_mtime, snapshot_mtime))
        run = subprocess.run(['python3', str(repo / 'hub/publisher/build_reviewed_addons.py'), '--core', str(core), '--output', str(full), '--tag', 'addons-2026.11.1-alpha.26'], text=True, capture_output=True)
        assert run.returncode == 0, (run.stdout, run.stderr)
        payloads = 0
        for tar in full.glob('*.tar'):
            with tarfile.open(tar) as archive:
                for member in archive.getmembers():
                    if member.isfile() and member.name != 'addon.inf':
                        assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                        payloads += 1
        catalogue = json.loads((full / 'catalogue.json').read_text())
        selection = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
        assert {a['id'] for a in catalogue['addons']} == {a['id'] for a in selection['addons']}
        result['full_candidate'] = dict(addons=len(catalogue['addons']), payloads=payloads, signed=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'youtube_channel_integration_block')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('YOUTUBE_CHANNEL_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
