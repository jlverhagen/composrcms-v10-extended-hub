"""Run with an isolated Core copy and PHP binary as arguments on the operator host."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from test_canonical_catalogue import CanonicalTests
import sync_pilot_catalogues as sync


def exercise(site, php, state):
    fixture = CanonicalTests()
    fixture.setUp()
    identity = 'extended-hub'
    source = {'id': identity, 'enabled': True, 'allowed_key_ids': ['fixture-key'],
              'trusted_keys': {'fixture-key': fixture.pin['public_key']}}
    browser = state / 'browser.json'
    browser.write_text(json.dumps({'sources': [source]}))
    envelope = state / 'public.json'
    envelope.write_text(json.dumps(fixture.snapshot()))
    config = {'path': str(envelope)}
    settings = {'site': site, 'php': php, 'state': str(state),
                'browser_config': str(browser), 'canonical_snapshot': config}
    record = state / 'catalogue-high-water.json'
    old_hash = hashlib.sha256(fixture.old).hexdigest()
    prior = state / (identity + '-' + old_hash)
    prior.mkdir()
    (prior / 'catalogue.json').write_bytes(fixture.old)
    (prior / 'catalogue.sig.json').write_text(json.dumps(fixture.old_sig))
    old = {'issued_at': fixture.now - 7200, 'sha256': old_hash}
    pilots = {name: old for name in sync.PILOTS}
    record.write_text(json.dumps({'version': 1, 'sources': {**pilots, identity: old}}))
    before = record.read_bytes()
    raw, sig = fixture.accept()

    def run(*responses):
        with patch.object(sync, 'get_url', side_effect=responses):
            sync.refresh_local_canonical(settings, fixture.selection, fixture.info,
                                         fixture.catalogue, state, fixture.pin)

    run()
    fixture.assertEqual(record.read_bytes(), before)
    config['refresh_local'] = True
    for responses in [(fixture.old,), (raw, b'{}')]:
        with fixture.assertRaises(ValueError):
            run(*responses)
        fixture.assertEqual(record.read_bytes(), before)
    run(raw, sig)
    expected = {'issued_at': fixture.catalogue['issued_at'], 'sha256': hashlib.sha256(raw).hexdigest()}
    fixture.assertEqual(json.loads(record.read_bytes())['sources'], {**pilots, identity: expected})
    snapshot = state / (identity + '-' + expected['sha256'])
    fixture.assertEqual((snapshot / 'catalogue.json').read_bytes(), raw)
    after = record.read_bytes()
    run()
    for stamp in [fixture.now - 61, fixture.now - 60]:
        envelope.write_text(json.dumps(fixture.snapshot({**fixture.catalogue, 'issued_at': stamp,
                                                         'expires_at': fixture.now + 4000})))
        with fixture.assertRaisesRegex(ValueError, 'rollback'):
            run()
    fixture.assertEqual(record.read_bytes(), after)
    print(php, 'local canonical acceptance passed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        exercise(sys.argv[1], sys.argv[2], Path(directory))
