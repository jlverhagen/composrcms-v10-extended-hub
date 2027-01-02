"""Offline checksum preparation and opt-in pull-only archive replication (#288)."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
from time import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from build_catalogue import MAX_ARCHIVE_BYTES, MAX_CATALOGUE_BYTES, inspect_tar, validate_entry
from sync_pilot_catalogues import BASE, REPO
from update_canonical_catalogue import verify_pair

RAW = f'https://raw.githubusercontent.com/{REPO}/main/hub/manifests'
TAG = re.compile(r'addons-[1-9][0-9]{3}\.(?:0[1-9]|1[0-2])\.[1-9][0-9]*(?:-(?:alpha|beta|rc)\.[1-9][0-9]*)?')


def inventory(catalogue):
    lines = []
    tag = None
    for entry in catalogue['addons']:
        url = entry['download_url']
        release = url.split('/')[-2]
        filename = entry['id'] + '-10.x.tar'
        if (not TAG.fullmatch(release) or tag not in (None, release)
                or url != f'{BASE}/{release}/{filename}'):
            raise ValueError('unexpected release or archive')
        tag = release
        lines.append(f"{entry['sha256']}  {tag}/{filename}\n")
    if not tag:
        raise ValueError('empty release')
    return tag, ''.join(sorted(lines)).encode('ascii')


def verify_archive(entry, folder):
    name = entry['id'] + '-10.x.tar'
    checked = validate_entry(dict(entry, package_file=name), folder)
    if checked['sha256'] != entry['sha256']:
        raise ValueError('archive digest mismatch')
    info = inspect_tar(folder / name)
    for key in ('name', 'version'):
        value = re.escape(entry['id' if key == 'name' else key])
        if (len(re.findall(rf'^[ \t]*{key}[ \t]*=', info, re.I | re.M)) != 1
                or not re.search(rf'''^[ \t]*{key}[ \t]*=[ \t]*(?:"{value}"|'{value}'|{value})[ \t]*\r?$''', info, re.M)):
            raise ValueError('archive metadata mismatch')


def prepare(manifests, archives, pin):
    raw = (manifests / 'addons.json').read_bytes()
    if len(raw) > MAX_CATALOGUE_BYTES:
        raise ValueError('oversized catalogue')
    sig = (manifests / 'addons.sig.json').read_bytes()
    if len(sig) > 4096:
        raise ValueError('oversized signature')
    cat = verify_pair(raw, json.loads(sig), pin)
    tag, sums = inventory(cat)
    for entry in cat['addons']:
        verify_archive(entry, archives)
    path = manifests / 'releases' / tag / 'SHA256SUMS'
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != sums:
            raise ValueError('release inventory changed')
    else:
        with path.open('xb') as stream:
            stream.write(sums)
    return path


class AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (code != 302 or not req.full_url.startswith(BASE + '/')
                or target.scheme != 'https' or target.netloc != 'release-assets.githubusercontent.com'):
            raise ValueError('unexpected redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, cap):
    with build_opener(ProxyHandler({}), AssetRedirect()).open(url, timeout=30) as response:
        data = response.read(cap + 1)
        if response.status != 200 or not 0 < len(data) <= cap:
            raise ValueError('invalid response')
        return data


def sync(root, pin, get=fetch, clock=time):
    # Dedicated operator-owned root. Serve only current/archives via a read-only alias.
    if root.is_symlink() or root.stat().st_mode & 0o022:
        raise ValueError('unsafe mirror directory')
    with (root / 'sync.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        raw = get(RAW + '/addons.json', MAX_CATALOGUE_BYTES)
        sig = get(RAW + '/addons.sig.json', 4096)
        cat = verify_pair(raw, json.loads(sig), pin, int(clock()))
        if len(sig) > 4096:
            raise ValueError('oversized signature')
        tag, expected = inventory(cat)
        sums = get(f'{RAW}/releases/{tag}/SHA256SUMS', MAX_CATALOGUE_BYTES)
        if sums != expected:
            raise ValueError('GitHub checksum mismatch')
        current = root / 'current'
        reusable = None
        if current.is_symlink():
            previous = (current / 'addons.json').read_bytes()
            old_sig = json.loads((current / 'addons.sig.json').read_bytes())
            old = verify_pair(previous, old_sig, pin, json.loads(previous)['issued_at'])
            if raw != previous and cat['issued_at'] <= old['issued_at']:
                raise ValueError('stale or conflicting snapshot')
            old_tag, old_sums = inventory(old)
            if old_tag == tag and old_sums != sums:
                raise ValueError('release changed')
            if old_tag == tag:
                reusable = current / 'archives' / tag
                try:
                    for entry in cat['addons']:
                        verify_archive(entry, reusable)
                except (ValueError, OSError):
                    reusable = None
                if (reusable and previous == raw and (current / 'addons.sig.json').read_bytes() == sig
                        and (current / 'SHA256SUMS').read_bytes() == sums):
                    verify_pair(raw, json.loads(sig), pin, int(clock()))
                    return current.resolve()
        elif current.exists() or any(root.glob('generation-*')):
            raise ValueError('missing or invalid current link; inspect prior generations')
        stage = Path(tempfile.mkdtemp(prefix='staging-', dir=root))
        folder = stage / 'archives' / tag
        folder.mkdir(parents=True)
        for entry in cat['addons']:
            path = folder / (entry['id'] + '-10.x.tar')
            if reusable:
                os.link(reusable / path.name, path)
            else:
                path.write_bytes(get(entry['download_url'], MAX_ARCHIVE_BYTES))
            verify_archive(entry, folder)
        for name, data in [('addons.json', raw), ('addons.sig.json', sig), ('SHA256SUMS', sums)]:
            (stage / name).write_bytes(data)
        verify_pair(raw, json.loads(sig), pin, int(clock()))
        generation = root / stage.name.replace('staging-', 'generation-')
        stage.rename(generation)
        link = root / ('next-' + generation.name)
        link.symlink_to(generation.name)
        os.replace(link, current)
        return generation


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pin', type=Path, required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    offline = commands.add_parser('prepare')
    offline.add_argument('manifests', type=Path)
    offline.add_argument('archives', type=Path)
    commands.add_parser('sync').add_argument('root', type=Path)
    args = parser.parse_args()
    trusted = json.loads(args.pin.read_bytes())
    if args.command == 'prepare':
        print(prepare(args.manifests, args.archives, trusted))
    else:
        print(sync(args.root, trusted))
