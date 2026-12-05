#!/usr/bin/env python3
"""Verify the VPS's public signed snapshot before updating the two canonical files."""
import argparse
import base64
import json
from pathlib import Path
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from build_catalogue import validate_catalogue
from refresh_addon_catalogues import get_url
from sync_pilot_catalogues import BASE, TAG, validate_candidate


def verify_pair(payload, signature, pin, now=None):
    if signature.get('algorithm') != 'Ed25519' or signature.get('key_id') != pin['key_id']:
        raise ValueError('unapproved canonical signing identity')
    Ed25519PublicKey.from_public_bytes(base64.b64decode(pin['public_key'], validate=True)).verify(
        base64.b64decode(signature['signature'], validate=True), payload)
    return validate_catalogue(json.loads(payload), 'extended-hub', now)


def accept_snapshot(snapshot, selection, info, pin, previous, previous_signature, now=None):
    if snapshot.get('schema_version') != 1:
        raise ValueError('invalid canonical snapshot envelope')
    payload = base64.b64decode(snapshot['manifest_base64'], validate=True)
    if len(payload) > 2097152:
        raise ValueError('oversized canonical manifest')
    signature = snapshot['signature']
    current = verify_pair(payload, signature, pin, now)
    old = verify_pair(previous, previous_signature, pin, json.loads(previous)['issued_at'])
    if current['issued_at'] < old['issued_at'] or (current['issued_at'] == old['issued_at'] and payload != previous):
        raise ValueError('canonical rollback or same-time substitution')
    # The signature authenticates metadata; the release pin also must match the current reviewed selection.
    tag = info['tag']
    if not TAG.fullmatch(tag):
        raise ValueError('invalid reviewed release tag')
    validate_candidate(selection, info, current, tag)
    return payload, (json.dumps(signature, sort_keys=True, separators=(',', ':')) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot-url', required=True)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    root = args.root
    manifests = root / 'hub/manifests'
    snapshot = json.loads(get_url(args.snapshot_url, 4 * 1024 * 1024))
    raw = base64.b64decode(snapshot['manifest_base64'], validate=True)
    pin = json.loads((manifests / 'catalogue-public-key.json').read_bytes())
    catalogue = verify_pair(raw, snapshot['signature'], pin)
    # Derive only a strictly constrained release URL, never a URL from envelope metadata.
    path = urlsplit(catalogue['addons'][0]['download_url']).path.split('/')
    tag = path[-2]
    if not TAG.fullmatch(tag):
        raise ValueError('invalid release tag')
    info = json.loads(get_url(f'{BASE}/{tag}/build-info.json', 2097152))
    selection = json.loads((manifests / 'reviewed-addons.json').read_bytes())
    manifest, signature = accept_snapshot(snapshot, selection, info, pin,
        (manifests / 'addons.json').read_bytes(), json.loads((manifests / 'addons.sig.json').read_bytes()))
    # No writes occur until all signature, freshness, membership, release pin and rollback gates pass.
    (manifests / 'addons.json').write_bytes(manifest)
    (manifests / 'addons.sig.json').write_bytes(signature)
    print(f'Canonical extended-hub verified: {len(catalogue["addons"])} addons; {tag}')


if __name__ == '__main__':
    main()
