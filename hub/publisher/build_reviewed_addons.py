#!/usr/bin/env python3
"""Build the explicitly reviewed addon selection and a catalogue candidate.

Signing stays with the existing offline publisher. Unsigned output is never a
replacement for a trusted signed catalogue.
"""
import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

import member_xlsx_export as export
from build_catalogue import build, encode_catalogue, inspect_tar

ID = re.compile(r'^[a-zA-Z0-9_]+$')
TAG = re.compile(r'^addons-[1-9][0-9]{3}\.(0[1-9]|1[0-2])\.[1-9][0-9]*(-(alpha|beta|rc)\.[1-9][0-9]*)?$')
BLOCKED = {'sheet72_pack', 'excel_support', 'nested_cpf_csv_lists', 'composr_homesite_support_credits', 'composr_release_build', 'git_status', 'performance_compile', 'stress_test', 'transcoder', 'transifex', 'twitter_feed_integration_block', 'user_sync', 'weather', 'workflows', 'addon_publish', 'cloudinary', 'composr_homesite'}


def select_addons(selection, requested=None):
    entries = selection.get('addons', [])
    if selection.get('schema_version') != 1 or not entries:
        raise ValueError('Missing reviewed addon selection')
    reviewed = {}
    for entry in entries:
        addon_id = entry.get('id', '')
        if not ID.fullmatch(addon_id) or addon_id in reviewed or addon_id in BLOCKED:
            raise ValueError('Invalid, duplicate or excluded reviewed addon')
        reviewed[addon_id] = entry
    ids = list(reviewed) if not requested else requested
    if len(ids) != len(set(ids)) or any(addon not in reviewed for addon in ids):
        raise ValueError('Only the explicitly reviewed addon IDs may be built')
    return [reviewed[addon] for addon in ids]


def check_referrals_version(addon_id, version):
    if addon_id == 'referrals' and version != '10.05':
        raise ValueError('Expected reviewed referrals version 10.05')


def referrals_compatibility(info):
    expected = {'extended_distribution': 'composrcms-v10-extended',
                'min_cms_version': '2026.12.1-alpha.45',
                'extended_install_api': 'referrals-1'}
    if any(info.get(key) != value for key, value in expected.items()):
        raise ValueError('Incorrect referrals Core requirements')
    return {'distribution': info['extended_distribution'], 'minimum': info['min_cms_version'],
            'install_api': info['extended_install_api']}


def metadata(info, php):
    code = "error_reporting(E_ALL); $m=parse_ini_string(stream_get_contents(STDIN), false, INI_SCANNER_RAW); if (!is_array($m)) exit(2); echo json_encode($m, JSON_THROW_ON_ERROR);"
    result = subprocess.run([php, '-r', code], input=info, text=True,
                            capture_output=True, check=True)
    if result.stderr:
        raise ValueError('Unexpected addon metadata diagnostic')
    return json.loads(result.stdout)


def build_reviewed(core, output, selection_path, tag, source_id, php='php', requested=None, now=None):
    if not TAG.fullmatch(tag):
        raise ValueError('Invalid addon release tag')
    if not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]*', source_id):
        raise ValueError('Invalid catalogue source ID')
    selection = json.loads(selection_path.read_text())
    entries = select_addons(selection, requested)
    reviewed_commit = selection.get('reviewed_core_commit', '')
    if not re.fullmatch(r'[0-9a-f]{40}', reviewed_commit):
        raise ValueError('Invalid reviewed Core pin')
    subprocess.run(['git', '-C', str(core), 'merge-base', '--is-ancestor', reviewed_commit, 'HEAD'], check=True)
    if output.exists() and any(output.iterdir()):
        raise ValueError('Output directory must be empty')
    output.mkdir(parents=True, exist_ok=True)
    commit = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    epoch = os.environ.get('SOURCE_DATE_EPOCH')
    if epoch is None:
        epoch = subprocess.check_output(
            ['git', '-C', str(core), 'show', '-s', '--format=%ct', commit], text=True).strip()
    ordinary = [entry['id'] for entry in entries if entry['id'] != export.NAME]
    if len(ordinary) != len(entries):
        if source_id != 'extended-hub':
            raise ValueError('Member export requires the canonical Hub source')
        export.build_export(core, output)
    if ordinary:
        subprocess.run([php, str(Path(__file__).with_name('build_addon_tars.php')),
                        str(core), str(output), *ordinary],
                       env=dict(os.environ, SOURCE_DATE_EPOCH=epoch), check=True)
    expected = {entry['id'] + '-10.x.tar' for entry in entries}
    if {p.name for p in output.glob('*.tar')} != expected:
        raise ValueError('Built archive selection differs from reviewed selection')
    catalogue_entries = []
    for entry in entries:
        filename = entry['id'] + '-10.x.tar'
        info = metadata(inspect_tar(output / filename), php)
        if info.get('name') != entry['id']:
            raise ValueError('Exported addon identity mismatch')
        check_referrals_version(entry['id'], info.get('version'))
        licence = info.get('licence', '')
        if not licence or not info.get('version'):
            raise ValueError('Missing exported licence/version')
        result = {
            'id': entry['id'], 'name': entry['name'], 'version': str(info['version']),
            'download_url': 'https://github.com/jlverhagen/composrcms-v10-extended-hub/releases/download/' + tag + '/' + filename,
            'license': licence, 'author': info.get('author', ''),
            'cms_compatibility': {'major': 10, 'minimum': '10.0.52'},
            'php_compatibility': {'minimum': '8.2'},
            'package_file': filename,
        }
        dependencies = [value.strip() for value in info.get('dependencies', '').split(',') if value.strip()]
        if dependencies:
            result['dependencies'] = dependencies
        if entry['id'] == export.NAME:
            result['extended_compatibility'] = export.COMPATIBILITY
        if entry['id'] == 'referrals':
            result['extended_compatibility'] = referrals_compatibility(info)
        catalogue_entries.append(result)
    issued = int(time.time()) if now is None else now
    source = {'schema_version': 1, 'source_id': source_id, 'issued_at': issued,
              'expires_at': issued + 7 * 86400, 'addons': catalogue_entries}
    source_path = output / 'catalogue-source.json'
    source_path.write_text(json.dumps(source, indent=2) + '\n')
    catalogue = build(source_path, output, now=issued)
    (output / 'catalogue.json').write_bytes(encode_catalogue(catalogue))
    (output / 'build-info.json').write_text(json.dumps({
        'core_commit': commit, 'reviewed_core_commit': selection['reviewed_core_commit'],
        'addon_ids': [entry['id'] for entry in entries], 'tag': tag,
        'tar_mtime_epoch': int(epoch), 'catalogue_source_id': source_id, 'catalogue_signed': False,
        'compatibility_evidence': selection['evidence'],
        'known_limitations': selection.get('known_limitations', {}),
    }, indent=2) + '\n')
    return catalogue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--selection', type=Path, default=Path(__file__).resolve().parents[1] / 'manifests/reviewed-addons.json')
    parser.add_argument('--tag', required=True)
    parser.add_argument('--source-id', default='extended-hub')
    parser.add_argument('--php', default='php')
    parser.add_argument('addon_ids', nargs='*')
    args = parser.parse_args()
    result = build_reviewed(args.core, args.output, args.selection, args.tag,
                            args.source_id, args.php, args.addon_ids or None)
    print('Built', len(result['addons']), 'reviewed addons and an unsigned catalogue candidate')


if __name__ == '__main__':
    main()
