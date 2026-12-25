"""Offline full-distribution A/B rehearsal. Never contacts feeds or uses operator keys."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from check_pdf_staging import LEGACY, MODERN, check_candidate, inventory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from sync_pilot_catalogues import PILOTS, TAG, digest, renew, validate_candidate


def read(path):
    return json.loads(path.read_bytes())


def verify(root, selection, tag, expected):
    catalogue = read(root / 'catalogue.json')
    info = read(root / 'build-info.json')
    ids = validate_candidate(selection, info, catalogue, tag)
    if info['compatibility_evidence'] != selection['evidence']:
        raise ValueError('Evidence reference drifted')
    if len(ids) != len(catalogue['addons']) or 'excel_support' in ids:
        raise ValueError('Duplicate or excluded package')
    if {p.name for p in root.glob('*.tar')} != {i + '-10.x.tar' for i in ids}:
        raise ValueError('Unexpected TAR set')
    for entry in catalogue['addons']:
        path = root / (entry['id'] + '-10.x.tar')
        if path.is_symlink() or digest(path) != entry['sha256']:
            raise ValueError(f'Package mismatch: {path}')
    check_candidate(root, expected)
    return catalogue


def stage(work, phase, root, catalogue):
    folder = work / phase
    folder.mkdir()
    for source in sorted(PILOTS | {'extended-hub'}):
        rows = [dict(row) for row in catalogue['addons']]
        if source == 'extended-mirror-pilot':
            for row in rows:
                row['download_url'] = f"https://mirror.invalid/{phase}/{row['id']}-10.x.tar"
        now = int(time.time()) - 2
        previous = folder / (source + '.json')
        previous.write_text(json.dumps(dict(catalogue, source_id=source, addons=rows,
                                            issued_at=now, expires_at=now + 604800)))
        renew(previous, digest(previous), root, work / 'trial.pem', 'trial', folder / source, 7)
        if read(folder / source / 'catalogue.json')['addons'] != rows:
            raise ValueError('Signing changed catalogue entries')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('core', 'stock', 'legacy', 'payload', 'trial-selection'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--php', action='append', required=True)
    parser.add_argument('candidates', nargs='+', type=Path)
    args = parser.parse_args()
    selection = read(Path(__file__).resolve().parents[1] / 'manifests/reviewed-addons.json')
    trial = read(args.trial_selection)
    if trial == selection or trial != dict(selection, reviewed_core_commit=trial['reviewed_core_commit']):
        raise ValueError('Only the disposable Core pin may change')
    tag = read(args.stock / 'build-info.json')['tag']
    if not TAG.fullmatch(tag):
        raise ValueError('Invalid tag')
    old = verify(args.stock, selection, tag, inventory(args.legacy, LEGACY))
    expected = inventory(args.payload, MODERN)
    first = args.candidates[0]
    candidate = verify(first, trial, tag, expected)
    for root in args.candidates[1:]:
        if verify(root, trial, tag, expected)['addons'] != candidate['addons']:
            raise ValueError('Matrix builds differ')
    before = {e['id']: e for e in old['addons']}
    changed = [e['id'] for e in candidate['addons'] if before[e['id']] != e]
    if changed != ['pdf_viewer']:
        raise ValueError(f'Unexpected distribution delta: {changed}')
    try:
        validate_candidate(selection, read(first / 'build-info.json'), candidate, tag)
    except ValueError as exc:
        if 'reviewed Core pin and selection' not in str(exc):
            raise
    else:
        raise ValueError('Unapproved pin accepted')
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        key = work / 'trial.pem'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'Ed25519', '-out', key], check=True)
        key.chmod(0o600)
        public = subprocess.check_output(['openssl', 'pkey', '-in', key, '-pubout', '-outform', 'DER'])
        (work / 'public').write_bytes(base64.b64encode(public[-32:]))
        stage(work, 'old', args.stock, old)
        time.sleep(1.1)
        stage(work, 'new', first, candidate)
        for index, php in enumerate(args.php):
            subprocess.run([php, Path(__file__).with_suffix('.php'), args.core.resolve(), work,
                            str(index), args.stock.resolve(), first.resolve()], check=True)
    print(json.dumps(dict(addons=len(before), changed=changed, builds=len(args.candidates),
                          production_pin_rejected=True, published=False)))


if __name__ == '__main__':
    main()
