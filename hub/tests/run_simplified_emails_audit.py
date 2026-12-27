"""Reviewed simplified mail templates through native Core Tempcode in an isolated fixture environment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile

from w15_payload import verify_members


LEGACY = '9fc2ce489d39bdcd74319724507e4e8cf327829d'
REVISED = '51d9de464a72bd0d8f7feb9ab70392b21b75bb25'
REGISTRY = 'sources_custom/hooks/systems/addon_registry/simplified_emails.php'
HTML = 'themes/default/templates_custom/MAIL.tpl'
PLAIN = 'themes/default/text_custom/MAIL.txt'


def reviewed_payload(core, files):
    if not __debug__:
        raise RuntimeError('The W15 fixtures require Python assertions')
    if sorted(files) != sorted([REGISTRY, HTML, PLAIN]):
        raise ValueError('Unexpected simplified_emails inventory')
    for path in files:
        local = core / path
        if not local.is_file() or local.resolve() != local:
            raise ValueError('Unexpected payload path: ' + path)
    expected = {
        REGISTRY: '86cba95a33c3f063eeb8c3f8779c163ad9f562b4d9ac1552af7e6fd04bda5a82',
        HTML: '97729e1cf0b682f570e945bf73c5eac3a5d0a6e27d543a5b164bd7c68d0292a9',
        PLAIN: 'a471b36f73bfe0fbd61308b90d1a64e3fe8ffcbed58dd670d441d2ead4dfa091',
    }
    actual = {path: (core / path).read_bytes() for path in files}
    if all(data == subprocess.check_output(['git', '-C', str(core), 'show', LEGACY + ':' + path])
           for path, data in actual.items()):
        return LEGACY
    if all(hashlib.sha256(data).hexdigest() == expected[path] for path, data in actual.items()):
        return REVISED
    raise ValueError('Unreviewed or mixed simplified_emails payload')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/simplified-emails-isolated.php'
    registry = REGISTRY
    files = re.findall(r"'([^']+)'", (core / registry).read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 3
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    revision = reviewed_payload(core, files)
    for path in files:
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
    (output / 'native.stdout').write_text(run.stdout)
    (output / 'native.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    result = json.loads(run.stdout)
    assert not result['failures'], result
    support = ['sources/tempcode.php', 'sources/tempcode_compiler.php', 'sources/symbols.php', 'sources/symbols2.php', 'sources/global3.php', 'sources/mail.php']
    php_files = [core / registry, probe] + [core / p for p in support]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'simplified_emails'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'simplified_emails-10.x.tar'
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
                  syntax_checks=len(php_files), package_payloads=3, unchanged_from=revision,
                  baseline=LEGACY, changed_payloads=[] if revision == LEGACY else [REGISTRY, HTML],
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry = next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id'] == 'simplified_emails')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('SIMPLIFIED_EMAILS_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
