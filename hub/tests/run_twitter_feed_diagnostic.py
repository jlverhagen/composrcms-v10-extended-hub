"""Legacy Twitter feed diagnostic; no provider or CMS operations, no acceptance."""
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
    probe = core / 'docs/extended/probes/twitter-feed-diagnostic.php'
    registry = 'sources_custom/hooks/systems/addon_registry/twitter_feed_integration_block.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1].split(');', 1)[0])
    assert len(files) == len(set(files)) == 26
    historical = '714c9b2250e7becbfef3b7c098d3c435373dbc12'
    pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    epoch = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        assert (core / path).read_bytes() == subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]), path
        os.utime(core / path, (epoch, epoch))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True, timeout=30)
    (output / 'native.stdout').write_text(run.stdout)
    assert not run.stderr and run.returncode == 0, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['harness_failures'] and result['compatibility_accepted'] is False, result
    assert len(result['observed_unsupported_behaviors']) == 23, result
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources_custom/twitter.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    images = [core / p for p in files if p.endswith('.png')]
    assert len(images) == 18
    for path in images:
        with Image.open(path) as image:
            image.load()
            assert image.format == 'PNG'
    selection = json.loads((repo / 'hub/manifests/reviewed-addons.json').read_text())
    assert 'twitter_feed_integration_block' not in {entry['id'] for entry in selection['addons']}
    assert 'twitter_feed_integration_block' not in selection['excluded']  # owner decision pending
    dest = output / 'diagnostic-package'
    dest.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(dest), 'twitter_feed_integration_block'], text=True, capture_output=True)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = dest / 'twitter_feed_integration_block-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(syntax_checks=len(php_files), png_decodes=len(images), reviewed_selection_unchanged=True,
                  core_commit=pin, source_unchanged_from=historical,
                  source_sha256={p:hashlib.sha256((core / p).read_bytes()).hexdigest() for p in files},
                  maintenance_decision='pending_owner_keep_or_exclude', diagnostic_package_payloads=26,
                  diagnostic_package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    (output / 'summary.json').write_text(json.dumps(result, indent=2)+'\n')
    print('TWITTER_FEED_DIAGNOSTIC_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
