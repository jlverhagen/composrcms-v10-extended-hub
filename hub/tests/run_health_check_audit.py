"""Verify the pinned Health Check package offline, including the release build."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

HUB = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HUB / 'hub/publisher'))
from build_catalogue import inspect_tar, validate_catalogue
from build_reviewed_addons import build_reviewed
from sync_pilot_catalogues import validate_candidate

SELECTION = HUB / 'hub/manifests/reviewed-addons.json'
PACKAGE = 'health_check-10.x.tar'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def git(directory, *args):
    return subprocess.check_output(['git', '-C', str(directory), *args])


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def php(*args):
    result = subprocess.run(['php', '-d', 'display_errors=stderr', *map(str, args)],
                            capture_output=True, text=True, timeout=120)
    require(result.returncode == 0 and not result.stderr, 'PHP diagnostic: ' + result.stderr[:500])
    return result.stdout.strip()


def verify_payload(core, pin, archive):
    registry = 'sources_custom/hooks/systems/addon_registry/health_check.php'
    source = git(core, 'show', pin + ':' + registry).decode()
    files = re.findall(r"'([^']+)'", source.split('function get_file_list()', 1)[1])
    require(len(files) == len(set(files)) == 72, 'Review changed Health Check inventory')
    inspect_tar(archive)
    with tarfile.open(archive, mode='r:') as package:
        require(set(package.getnames()) == set(files) | {'addon.inf'}, 'Unexpected TAR members')
        for name in files:
            payload = package.extractfile(name).read()
            require(payload == git(core, 'show', pin + ':' + name), 'Source mismatch: ' + name)
    php('-r', 'require $argv[1]; extended_verify_local_addon_package($argv[2], $argv[3], "health_check");',
        core / 'sources_custom/extended_addon_download.php', archive, digest(archive))
    return len(files)


def verify_release(selection, directory, tag):
    info = json.loads((directory / 'build-info.json').read_bytes())
    catalogue = json.loads((directory / 'catalogue.json').read_bytes())
    validate_catalogue(catalogue, 'extended-hub')
    ids = validate_candidate(selection, info, catalogue, tag)
    expected = {name + '-10.x.tar' for name in ids}
    require({p.name for p in directory.glob('*.tar')} == expected, 'Release archive set differs')
    for entry in catalogue['addons']:
        path = directory / (entry['id'] + '-10.x.tar')
        require(not path.is_symlink() and digest(path) == entry['sha256'], 'Archive mismatch: ' + path.name)
    return len(ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--hub-commit', required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output', type=Path)
    mode.add_argument('--packages', type=Path)
    parser.add_argument('--tag')
    args = parser.parse_args()
    core = args.core.resolve()
    selection = json.loads(SELECTION.read_bytes())
    pin = selection['reviewed_core_commit']
    require(git(core, 'rev-parse', 'HEAD').decode().strip() == pin, 'Wrong Core revision')
    require(git(HUB, 'rev-parse', 'HEAD').decode().strip() == args.hub_commit, 'Wrong Hub revision')
    require(SELECTION.read_bytes() == git(HUB, 'show', 'HEAD:hub/manifests/reviewed-addons.json'),
            'Uncommitted review manifest')
    ids = {item['id'] for item in selection['addons']}
    require('health_check' in ids and not ids.intersection(selection['excluded']), 'Selection conflict')
    result = dict(core_commit=pin, hub_commit=args.hub_commit)
    if args.packages:
        require(args.tag, 'Missing expected release tag')
        directory = args.packages
        result['release_count'] = verify_release(selection, directory, args.tag)
    else:
        directory = args.output / 'package'
        probes = core / 'docs/extended/probes'
        engine = json.loads(php(probes / 'health-check-isolated.php', core))
        require(engine['checks'] >= 348 and engine['cases'] >= 99 and not engine['diagnostics'],
                'Incomplete Health Check engine regression')
        require((engine['category_count'], engine['section_count'], engine['config_count']) == (22, 82, 31),
                'Review changed section inventory')
        focused = php(probes / 'health-check-161.php')
        match = re.fullmatch(r'(\S+) (\d+) checks passed', focused)
        require(match and int(match[2]) >= 65 and match[1] == engine['php'], 'Incomplete offline checks')
        result.update(php=engine['php'], engine_checks=engine['checks'], focused_checks=int(match[2]))
        catalogue = build_reviewed(core, directory, SELECTION, 'addons-2000.01.1-alpha.1',
                                   'extended-hub', requested=['health_check'])
        require(catalogue['addons'][0]['sha256'] == digest(directory / PACKAGE), 'Candidate digest mismatch')
    archive = directory / PACKAGE
    result.update(payloads=verify_payload(core, pin, archive), sha256=digest(archive))
    report = json.dumps(result, sort_keys=True)
    if args.output:
        (args.output / 'health-check.json').write_text(report + '\n')
    print(report)


if __name__ == '__main__':
    main()
