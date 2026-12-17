"""Exact Shoutr source with named captured services; no CMS/chat/SQL effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile


def invoke(probe, root, *extra, timeout=30):
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(root), *extra], text=True, capture_output=True, timeout=timeout)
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
    probe = core / 'docs/extended/probes/shoutr-isolated.php'
    registry = 'sources_custom/hooks/systems/addon_registry/shoutr.php'
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 7
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run, result = invoke(probe, core)
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    run, negative = invoke(probe, core, '--negative-only', timeout=3)
    assert run.returncode == 0 and negative['negative_probe'] == 'terminated', negative
    historical = '3bcdf6a24c13c48642222ff06f371fe8c7f64b96'
    with tempfile.TemporaryDirectory(prefix='shoutr-baseline-') as temp:
        baseline = Path(temp)
        for path in files:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        run, old = invoke(probe, baseline, '--baseline')
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode == 0 and not old['failures'], old
        try:
            invoke(probe, baseline, '--negative-only', timeout=2)
        except subprocess.TimeoutExpired:
            baseline_negative = 'timeout_after_2_seconds'
        else:
            raise AssertionError('Historical negative max did not reproduce nontermination')
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    assert changed == [
        registry,
        'themes/default/javascript_custom/shake.js',
        'themes/default/javascript_custom/shoutbox.js',
        'themes/default/javascript_custom/text_ghosts.js',
        'sources_custom/blocks/side_shoutbox.php',
        'themes/default/templates_custom/BLOCK_SIDE_SHOUTBOX.tpl',
    ], changed
    php_files = [core / p for p in files if p.endswith('.php')] + [probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'shoutr'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'shoutr-10.x.tar'
    found = []
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=7, baseline_failures=old['failures'], baseline_passing_cases=old['cases'], changed_payloads=changed,
                  negative_limit_fixed=negative, baseline_negative_limit=baseline_negative,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'shoutr')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('SHOUTR_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
