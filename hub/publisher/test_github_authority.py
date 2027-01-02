"""Offline fixture only. No production keys, requests or release operations."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import time
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from github_authority import BASE, RAW, prepare, sync


class Replica(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.pin = dict(key_id='fixture', public_key=base64.b64encode(public).decode())
        self.now = int(time.time())
        self.tag = 'addons-2027.01.1-alpha.1'
        self.name = 'fixture-10.x.tar'
        self.url = f'{BASE}/{self.tag}/{self.name}'
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w', format=tarfile.USTAR_FORMAT) as tar:
            data = b'name="fixture"\nversion="10.01"\n'
            info = tarfile.TarInfo('addon.inf')
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        archive = buf.getvalue()
        (self.root / self.name).write_bytes(archive)
        self.digest = hashlib.sha256(archive).hexdigest()
        self.entry = dict(id='fixture', name='Test', version='10.01', license='Test',
                          download_url=self.url, sha256=self.digest,
                          cms_compatibility=dict(major=10, minimum='10.0.52'),
                          php_compatibility=dict(minimum='8.2'))
        self.cat = dict(schema_version=1, source_id='extended-hub', issued_at=self.now-10,
                        expires_at=self.now+600, addons=[self.entry])
        self.files = {self.url: archive}
        self.sign()
        path = prepare(self.root, self.root, self.pin)
        self.sums = RAW + '/releases/' + self.tag + '/SHA256SUMS'
        self.files[self.sums] = path.read_bytes()
        self.assertEqual(path.read_bytes(), f'{self.digest}  {self.tag}/{self.name}\n'.encode())

    def sign(self):
        raw = json.dumps(self.cat).encode()
        sig = json.dumps(dict(algorithm='Ed25519', key_id='fixture',
                              signature=base64.b64encode(self.key.sign(raw)).decode())).encode()
        for name, data in [('addons.json', raw), ('addons.sig.json', sig)]:
            self.files[RAW + '/' + name] = data
            (self.root / name).write_bytes(data)

    def pull(self, clock=time.time):
        return sync(self.root, self.pin, lambda url, cap: self.files[url], clock)

    def test_atomic(self):
        old = self.pull()
        current = self.root / 'current'
        self.assertEqual((current / 'archives' / self.tag / self.name).read_bytes(), self.files[self.url])
        self.assertEqual(self.pull(), old)
        for url, error in [(self.sums, ValueError), (RAW + '/addons.json', InvalidSignature)]:
            self.files[url] += b'x'
            with self.assertRaises(error):
                self.pull()
            self.files[url] = self.files[url][:-1]
            self.assertEqual(current.resolve(), old)
        self.cat['issued_at'] += 1
        self.sign()
        new = self.pull()
        self.assertNotEqual(old, new)
        self.assertEqual(current.resolve(), new)
        self.assertEqual((current / 'addons.sig.json').read_bytes(), self.files[RAW + '/addons.sig.json'])

    def test_interruption(self):
        old = self.pull()
        self.tag = 'addons-2027.01.1-alpha.2'
        self.cat['issued_at'] += 1
        self.entry['download_url'] = f'{BASE}/{self.tag}/{self.name}'
        self.sign()
        self.files[f'{RAW}/releases/{self.tag}/SHA256SUMS'] = f'{self.digest}  {self.tag}/{self.name}\n'.encode()
        self.files[self.entry['download_url']] = b'bad'
        with self.assertRaises(ValueError):
            self.pull()
        self.assertEqual((self.root / 'current').resolve(), old)
        self.files[self.entry['download_url']] = self.files[self.url]
        self.assertNotEqual(self.pull(), old)

    def test_rollback(self):
        old = self.pull()
        self.cat['expires_at'] += 1
        for offset in (0, -1):
            self.cat['issued_at'] += offset
            self.sign()
            with self.assertRaisesRegex(ValueError, 'stale'):
                self.pull()
            self.assertEqual((self.root / 'current').resolve(), old)

    def test_version(self):
        self.entry['version'] = '10.02'
        self.sign()
        with self.assertRaisesRegex(ValueError, 'metadata'):
            self.pull()

    def test_expiry(self):
        ticks = iter([self.now, self.now + 600])
        with self.assertRaisesRegex(ValueError, 'validity'):
            self.pull(lambda: next(ticks))
        self.assertFalse((self.root / 'current').exists())

    def test_origin(self):
        self.entry['download_url'] = 'https://mirror.example.test/' + self.tag + '/' + self.name
        self.sign()
        with self.assertRaisesRegex(ValueError, 'unexpected'):
            self.pull()


if __name__ == '__main__':
    unittest.main()
