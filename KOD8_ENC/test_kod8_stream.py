"""Round-trip and tamper tests. FakeKEM is TEST-ONLY and is not cryptographic."""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from kod8_stream import encrypt_file, decrypt_file


class FakeKEM:
    algorithm = "ML-KEM-768"
    def encapsulate(self, public_key: bytes):
        secret = hashlib.sha384(b"test-only" + public_key).digest()
        return b"TEST-KEM-CIPHERTEXT" + hashlib.sha256(public_key).digest(), secret
    def decapsulate(self, ciphertext: bytes, private_key: bytes):
        expected = b"TEST-KEM-CIPHERTEXT" + hashlib.sha256(private_key).digest()
        if ciphertext != expected:
            raise ValueError("test KEM key mismatch")
        return hashlib.sha384(b"test-only" + private_key).digest()


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.kem = FakeKEM()
        self.key = b"test keypair"

    def tearDown(self):
        self.tmp.cleanup()

    def round_trip(self, payload: bytes, cid="CL6"):
        src = self.root / "source.bin"
        enc = self.root / "encrypted.kod8"
        dec = self.root / "restored.bin"
        src.write_bytes(payload)
        enc_result = encrypt_file(src, enc, kem_public_key=self.key, kem=self.kem,
                                  cipher_id=cid, chunk_size=1024)
        dec_result = decrypt_file(enc, dec, kem_private_key=self.key, kem=self.kem)
        self.assertEqual(dec.read_bytes(), payload)
        self.assertEqual(enc_result.chunks, dec_result.chunks)

    def test_empty_file(self):
        self.round_trip(b"")

    def test_compressed_binary(self):
        self.round_trip(os.urandom(200_000))

    def test_compression_bypass(self):
        self.round_trip(os.urandom(50_000), cid="CL4")

    def test_tamper_detected(self):
        src = self.root / "source.bin"
        enc = self.root / "encrypted.kod8"
        dec = self.root / "restored.bin"
        src.write_bytes(os.urandom(40_000))
        encrypt_file(src, enc, kem_public_key=self.key, kem=self.kem,
                     chunk_size=1024)
        damaged = bytearray(enc.read_bytes())
        damaged[-1100] ^= 0x01
        enc.write_bytes(damaged)
        with self.assertRaises(ValueError):
            decrypt_file(enc, dec, kem_private_key=self.key, kem=self.kem)
        self.assertFalse(dec.exists())


if __name__ == "__main__":
    unittest.main()
