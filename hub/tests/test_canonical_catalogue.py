"""Real Ed25519 publication gates, using ephemeral keys and synthetic metadata only."""
import base64
import copy
import json
from pathlib import Path
import sys
import time
import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from update_canonical_catalogue import accept_snapshot, verify_pair
from sync_pilot_catalogues import BASE

class CanonicalTests(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.key = Ed25519PrivateKey.generate()
        self.pin = {'key_id':'fixture-key', 'public_key':base64.b64encode(self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()}
        self.tag = 'addons-2026.12.1-alpha.90'
        src = json.loads((Path(__file__).resolve().parents[1] / 'manifests/addons.json').read_bytes())
        entry = next(e for e in src['addons'] if e['id']=='better_mail')
        entry['download_url'] = BASE+'/'+self.tag+'/better_mail-10.x.tar'
        self.catalogue = {**src,'source_id':'extended-hub','issued_at':self.now-60,'expires_at':self.now+3600,'addons':[entry]}
        self.selection = {'schema_version':1,'reviewed_core_commit':'a'*40,'addons':[{'id':'better_mail'}],'excluded':['excel_support']}
        self.info = {'tag':self.tag,'core_commit':'a'*40,'reviewed_core_commit':'a'*40,'catalogue_signed':False,'catalogue_source_id':'extended-hub','addon_ids':['better_mail']}
        self.old = json.dumps({**self.catalogue,'issued_at':self.now-7200,'expires_at':self.now-3600}).encode()
        self.old_sig = self.signature(self.old)

    def signature(self, payload):
        return {'algorithm':'Ed25519','key_id':'fixture-key','signature':base64.b64encode(self.key.sign(payload)).decode()}

    def snapshot(self, catalogue=None):
        raw=json.dumps(self.catalogue if catalogue is None else catalogue).encode()
        return {'schema_version':1,'manifest_base64':base64.b64encode(raw).decode(),'signature':self.signature(raw)}

    def accept(self, snapshot=None):
        return accept_snapshot(self.snapshot() if snapshot is None else snapshot,self.selection,self.info,self.pin,self.old,self.old_sig,self.now)

    def test_current_snapshot_and_idempotence(self):
        raw,sig=self.accept()
        self.assertEqual(json.loads(raw),self.catalogue)
        result=accept_snapshot(self.snapshot(),self.selection,self.info,self.pin,raw,json.loads(sig),self.now)
        self.assertEqual(result,(raw,sig))

    def test_tampering_and_unapproved_key(self):
        for field,value in [('algorithm','RSA'),('key_id','another-key'),('signature',base64.b64encode(b'x'*64).decode())]:
            snapshot=self.snapshot();snapshot['signature'][field]=value
            with self.subTest(field=field),self.assertRaises(Exception):self.accept(snapshot)
        snapshot=self.snapshot();snapshot['manifest_base64']=base64.b64encode(b'{}').decode()
        with self.assertRaises(Exception):self.accept(snapshot)

    def test_expiry_and_wrong_source(self):
        for patch in [{'expires_at':self.now-1},{'source_id':'extended-github-pilot'},{'issued_at':self.now+400,'expires_at':self.now+1000}]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):self.accept(self.snapshot({**self.catalogue,**patch}))

    def test_rollback_and_same_time_substitution(self):
        self.old=json.dumps({**self.catalogue,'issued_at':self.now-30}).encode();self.old_sig=self.signature(self.old)
        with self.assertRaises(ValueError):self.accept()
        self.old=json.dumps({**self.catalogue,'expires_at':self.now+3000}).encode();self.old_sig=self.signature(self.old)
        with self.assertRaises(ValueError):self.accept()

    def test_mismatched_release_pin_and_exclusions(self):
        self.info['core_commit']='b'*40
        with self.assertRaises(ValueError):self.accept()
        self.info['core_commit']='a'*40;self.selection['excluded'].append('better_mail')
        with self.assertRaises(ValueError):self.accept()

    def test_invalid_previous_signature(self):
        self.old_sig['signature']=base64.b64encode(b'x'*64).decode()
        with self.assertRaises(Exception):self.accept()

    def test_invalid_envelope_and_base64(self):
        s=self.snapshot();s['schema_version']=2
        with self.assertRaises(ValueError):self.accept(s)
        s=self.snapshot();s['manifest_base64']='not base64!'
        with self.assertRaises(ValueError):self.accept(s)

if __name__=='__main__':unittest.main()
