#!/usr/bin/env python3
"""Reconcile existing pilot identities with immutable, matrix-verified Hub releases.

Run from a protected operator checkout. No private key or trust pin is downloaded.
The GitHub repository and its reviewed selection remain the publication authority.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time

from build_catalogue import MAX_ARCHIVE_BYTES, validate_catalogue, validate_entry
from build_reviewed_addons import select_addons
from refresh_addon_catalogues import APPROVE, get_url
from renew_addon_catalogue import renew

REPO = 'jlverhagen/composrcms-v10-extended-hub'
BASE = f'https://github.com/{REPO}/releases/download'
SELECTION = f'https://raw.githubusercontent.com/{REPO}/main/hub/manifests/reviewed-addons.json'
PILOTS = {'extended-github-pilot', 'extended-mirror-pilot'}
TAG = re.compile(r'addons-[1-9][0-9]{3}\.(?:0[1-9]|1[0-2])\.[1-9][0-9]*-alpha\.[1-9][0-9]*')


def public_directory(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError('public directory must not contain symlinks')
    path.mkdir(mode=0o755, exist_ok=True)
    # The operator service deliberately has UMask=0077; public assets need explicit traversal.
    path.chmod(0o755)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate_candidate(selection, info, catalogue, tag):
    if not re.fullmatch(r'[a-f0-9]{40}', selection.get('reviewed_core_commit', '')):
        raise ValueError('invalid reviewed Core pin')
    reviewed = {entry['id'] for entry in select_addons(selection)}
    if reviewed & set(selection.get('excluded', [])):
        raise ValueError('selection includes an excluded addon')
    if (info.get('reviewed_core_commit') != selection['reviewed_core_commit'] or
            info.get('core_commit') != selection['reviewed_core_commit'] or
            info.get('tag') != tag or info.get('catalogue_signed') is not False or
            info.get('catalogue_source_id') != 'extended-hub' or
            set(info.get('addon_ids', [])) != reviewed or len(info['addon_ids']) != len(reviewed)):
        raise ValueError('release does not match the current reviewed Core pin and selection')
    validate_catalogue(catalogue, 'extended-hub', catalogue['issued_at'])
    if {entry['id'] for entry in catalogue['addons']} != reviewed:
        raise ValueError('catalogue membership differs from reviewed selection')
    for entry in catalogue['addons']:
        if entry['download_url'] != f"{BASE}/{tag}/{entry['id']}-10.x.tar":
            raise ValueError('unexpected package URL')
    return reviewed


def assets_for(release):
    tag = release['tag_name']
    if not TAG.fullmatch(tag) or release.get('draft') or not release.get('published_at'):
        raise ValueError('not a published reviewed addon prerelease')
    assets = {}
    for asset in release['assets']:
        name = asset['name']
        cap = MAX_ARCHIVE_BYTES if name.endswith('.tar') else 2 * 1024 * 1024
        if (name in assets or Path(name).name != name or asset.get('state') != 'uploaded' or
                asset.get('browser_download_url') != f'{BASE}/{tag}/{name}' or
                type(asset.get('size')) is not int or not 0 < asset['size'] <= cap or
                not re.fullmatch(r'sha256:[a-f0-9]{64}', asset.get('digest') or '')):
            raise ValueError('invalid or duplicate release asset')
        assets[name] = asset
    return assets


def download(asset, destination):
    if destination.exists():
        if destination.is_symlink() or destination.stat().st_size != asset['size'] or 'sha256:' + digest(destination) != asset['digest']:
            raise ValueError('immutable cached asset differs from GitHub')
        return
    # Stream the large tutorials TAR rather than holding it in memory.
    temporary = destination.with_name(destination.name + '.partial')
    if temporary.is_symlink():
        raise ValueError('download staging path is a symlink')
    try:
        subprocess.run(['curl', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
                        '--max-redirs', '1', '--max-time', '180', '--max-filesize', str(asset['size']),
                        '--output', str(temporary), asset['browser_download_url']], check=True)
        if temporary.stat().st_size != asset['size'] or 'sha256:' + digest(temporary) != asset['digest']:
            raise ValueError('downloaded release asset digest mismatch')
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)



def reconcile(settings):
    selection = json.loads(get_url(SELECTION, 262144))
    select_addons(selection)
    releases = json.loads(get_url(f'https://api.github.com/repos/{REPO}/releases?per_page=30', 4 * 1024 * 1024))
    cache = Path(settings['cache']); cache.mkdir(mode=0o700, exist_ok=True)
    candidate = None
    # Never select a draft, an old selection, or an arbitrary package URL.
    for release in releases:
        if not TAG.fullmatch(release.get('tag_name', '')) or release.get('draft'):
            continue
        assets = assets_for(release)
        if not {'build-info.json', 'catalogue.json'} <= assets.keys():
            continue
        folder = cache / release['tag_name']; folder.mkdir(mode=0o700, exist_ok=True)
        for name in ('build-info.json', 'catalogue.json'):
            download(assets[name], folder / name)
        info = json.loads((folder / 'build-info.json').read_bytes())
        catalogue = json.loads((folder / 'catalogue.json').read_bytes())
        try:
            reviewed = validate_candidate(selection, info, catalogue, release['tag_name'])
        except ValueError:
            continue
        candidate = release, assets, folder, catalogue, reviewed
        break
    if candidate is None:
        raise ValueError('no published release matches current reviewed selection; previous approvals unchanged')
    release, assets, folder, catalogue, reviewed = candidate
    for entry in catalogue['addons']:
        name = entry['id'] + '-10.x.tar'
        download(assets[name], folder / name)
        checked = validate_entry({**entry, 'package_file': name}, folder)
        if checked != entry:
            raise ValueError('archive identity or digest differs from catalogue')
    # Ensure the selection did not move during a potentially long download.
    if json.loads(get_url(SELECTION, 262144)) != selection:
        raise ValueError('reviewed selection changed during download; retry next timer run')
    browser = json.loads(Path(settings['browser_config']).read_bytes())
    configured = {s['id']: s for s in browser['sources'] if s['enabled']}
    if set(settings['sources']) != PILOTS or not PILOTS <= configured.keys():
        raise ValueError('only the two existing enabled pilot identities may be reconciled')
    published = Path(settings['publish_directory']) / release['tag_name']
    public_directory(published)
    mirror_base = settings['publish_base'].rstrip('/') + '/' + release['tag_name']
    for entry in catalogue['addons']:
        name = entry['id'] + '-10.x.tar'; target = published / name
        if target.exists():
            if target.is_symlink() or digest(target) != entry['sha256']:
                raise ValueError('immutable mirror package changed')
        else:
            shutil.copyfile(folder / name, target); target.chmod(0o644)
    subprocess.run(['/usr/sbin/restorecon', '-R', str(published)], check=True)
    state = Path(settings['state'])
    approvals = json.loads((state / 'catalogue-high-water.json').read_bytes())['sources']
    with tempfile.TemporaryDirectory(prefix='.pilot-reconcile-', dir=settings['staging_parent']) as tmp:
        stage = Path(tmp)
        for source_id in sorted(PILOTS):
            source = settings['sources'][source_id]
            entries = [dict(entry) for entry in catalogue['addons']]
            if source_id == 'extended-mirror-pilot':
                for entry in entries:
                    entry['download_url'] = mirror_base + '/' + entry['id'] + '-10.x.tar'
            old = state / (source_id + '-' + approvals[source_id]['sha256']) / 'catalogue.json'
            current = json.loads(old.read_bytes())
            if current['addons'] == entries and current['expires_at'] - time.time() > 3 * 86400:
                print(source_id + ': current reviewed catalogue unchanged', flush=True)
                continue
            payload = {**catalogue, 'source_id': source_id, 'addons': entries,
                       'issued_at': int(time.time()) - 1, 'expires_at': int(time.time()) + 7 * 86400 - 1}
            previous = stage / (source_id + '.json'); previous.write_text(json.dumps(payload))
            signed = stage / source_id
            renew(previous, digest(previous), folder, Path(source['private_key']), source['key_id'], signed, 7)
            # Confirm every advertised remote package before advancing either source's pointer.
            for entry in entries:
                remote = stage / 'remote.tar'
                download({**assets[entry['id'] + '-10.x.tar'], 'browser_download_url': entry['download_url']}, remote)
                remote.unlink()  # isolated temporary download only
            public = published / (source_id + '-' + digest(signed / 'catalogue.json'))
            public_directory(public)
            for name in ('catalogue.json', 'catalogue.sig.json'):
                target = public / name
                if target.exists() and target.read_bytes() != (signed / name).read_bytes():
                    raise ValueError('immutable public catalogue differs')
                shutil.copyfile(signed / name, target); target.chmod(0o644)
            subprocess.run(['/usr/sbin/restorecon', '-R', str(public)], check=True)
            for name, cap in [('catalogue.json', 2097152), ('catalogue.sig.json', 4096)]:
                if get_url(mirror_base + '/' + public.name + '/' + name, cap) != (signed / name).read_bytes():
                    raise ValueError('public catalogue bytes differ')
            subprocess.run([settings['php'], '-r', APPROVE, str(state), str(signed), source_id,
                            settings['browser_config']], cwd=settings['site'], check=True)
            print(f'{source_id}: approved {len(reviewed)} reviewed addons from {release["tag_name"]}', flush=True)
        publish_canonical_snapshot(settings, catalogue, info, folder, assets, stage)
        if (settings.get('canonical_snapshot') or {}).get('refresh_local') is True:
            pin = Path(__file__).resolve().parents[1] / 'manifests/catalogue-public-key.json'
            refresh_local_canonical(settings, selection, info, catalogue, stage, json.loads(pin.read_bytes()))


def publish_canonical_snapshot(settings, catalogue, info, folder, assets, stage):
    """Expose one atomically replaced public envelope; GitHub verifies it independently."""
    import base64
    from update_canonical_catalogue import verify_pair, accept_snapshot
    config = settings.get('canonical_snapshot')
    if config is None:
        return
    target = Path(config['path'])
    if target.resolve() != target or target.is_symlink() or not target.parent.is_dir():
        raise ValueError('canonical snapshot path must be unlinked with an existing parent')
    manifests = Path(__file__).resolve().parents[1] / 'manifests'
    pin = json.loads((manifests / 'catalogue-public-key.json').read_bytes())
    if target.exists():
        prior_snapshot = json.loads(target.read_bytes())
        previous = base64.b64decode(prior_snapshot['manifest_base64'], validate=True)
        previous_signature = prior_snapshot['signature']
    else:
        previous = (manifests / 'addons.json').read_bytes()
        previous_signature = json.loads((manifests / 'addons.sig.json').read_bytes())
    old = verify_pair(previous, previous_signature, pin, json.loads(previous)['issued_at'])
    if target.exists() and old['addons'] == catalogue['addons'] and old['expires_at'] - time.time() > 3 * 86400:
        if get_url(config['url'], 4 * 1024 * 1024) != target.read_bytes():
            raise ValueError('public canonical envelope differs')
        print('extended-hub: current canonical snapshot unchanged', flush=True)
        return
    for entry in catalogue['addons']:
        remote = stage / 'canonical-remote.tar'
        download(assets[entry['id'] + '-10.x.tar'], remote)
        remote.unlink()
    source = settings['sources']['extended-github-pilot']
    seed = stage / 'canonical-seed.json'
    seed.write_text(json.dumps({**catalogue, 'issued_at': int(time.time()) - 1,
                              'expires_at': int(time.time()) + 7 * 86400 - 1}))
    signed = stage / 'canonical-signed'
    renew(seed, digest(seed), folder, Path(source['private_key']), source['key_id'], signed, 7)
    snapshot = {'schema_version': 1,
                'manifest_base64': base64.b64encode((signed / 'catalogue.json').read_bytes()).decode('ascii'),
                'signature': json.loads((signed / 'catalogue.sig.json').read_bytes())}
    selection = json.loads(get_url(SELECTION, 262144))
    accept_snapshot(snapshot, selection, info, pin, previous, previous_signature)
    encoded = (json.dumps(snapshot, sort_keys=True) + '\n').encode()
    fd, name = tempfile.mkstemp(prefix='.canonical-', dir=target.parent)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(encoded); stream.flush(); os.fsync(stream.fileno()); os.fchmod(stream.fileno(), 0o644)
    os.replace(name, target)
    subprocess.run(['/usr/sbin/restorecon', str(target)], check=True)
    if get_url(config['url'], 4 * 1024 * 1024) != encoded:
        raise ValueError('published canonical envelope bytes differ')
    print(f'extended-hub: published signed canonical snapshot with {len(catalogue["addons"])} addons', flush=True)


def refresh_local_canonical(settings, selection, info, catalogue, stage, pin):
    """Advance only an explicitly enrolled site's existing canonical approval."""
    from update_canonical_catalogue import accept_snapshot
    config = settings.get('canonical_snapshot', {})
    if config.get('refresh_local', False) is not True:
        return
    identity = 'extended-hub'
    browser = json.loads(Path(settings['browser_config']).read_bytes())
    sources = [s for s in browser['sources'] if s['id'] == identity]
    if len(sources) != 1 or sources[0]['enabled'] is not True:
        raise ValueError('expected one enabled canonical browser source')
    state = Path(settings['state'])
    record = state / 'catalogue-high-water.json'
    approved = json.loads(record.read_bytes())['sources'][identity]
    digest_hex = approved['sha256']
    if not re.fullmatch('[0-9a-f]{64}', digest_hex):
        raise ValueError('invalid canonical approval digest')
    prior = state / (identity + '-' + digest_hex)
    previous = (prior / 'catalogue.json').read_bytes()
    previous_sig = json.loads((prior / 'catalogue.sig.json').read_bytes())
    if (hashlib.sha256(previous).hexdigest() != digest_hex or
            json.loads(previous)['issued_at'] != approved['issued_at']):
        raise ValueError('local snapshot differs from approval')
    snapshot = json.loads(Path(config['path']).read_bytes())
    payload, signature = accept_snapshot(snapshot, selection, info, pin, previous, previous_sig)
    if json.loads(payload)['addons'] != catalogue['addons']:
        raise ValueError('canonical entries differ from verified release')
    if payload == previous:
        print('extended-hub: local approval current', flush=True)
        return
    root = SELECTION.rsplit('/', 1)[0]
    github = get_url(root + '/addons.json', 2097152)
    if github != payload:
        if github == previous and json.loads(previous)['expires_at'] > time.time() + 86400:
            print('extended-hub: awaiting GitHub publication, retaining local approval', flush=True)
            return
        raise ValueError('canonical GitHub publication differs or renewal overdue')
    if json.loads(get_url(root + '/addons.sig.json', 4096)) != snapshot['signature']:
        raise ValueError('GitHub signature differs from canonical envelope')
    signed = stage / 'local-canonical'
    signed.mkdir(mode=0o700)
    (signed / 'catalogue.json').write_bytes(payload)
    (signed / 'catalogue.sig.json').write_bytes(signature)
    subprocess.run([settings['php'], '-r', APPROVE, str(state), str(signed), identity,
                    settings['browser_config']], cwd=settings['site'], check=True)
    current = json.loads(record.read_bytes())['sources'][identity]
    if current != {'issued_at': json.loads(payload)['issued_at'], 'sha256': digest(signed / 'catalogue.json')}:
        raise ValueError('canonical approval readback failed')
    print('extended-hub: approved local GitHub snapshot', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    args = parser.parse_args()
    info = args.config.stat()
    if args.config.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        parser.error('configuration must be operator-owned and protected')
    reconcile(json.loads(args.config.read_bytes()))


if __name__ == '__main__':
    main()
