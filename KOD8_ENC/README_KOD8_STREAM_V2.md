# KOD8 Stream v2 – first implementation milestone

This is an independent, bounded-memory binary-file engine. It deliberately does not modify the existing `kod8.py` legacy path.

## Active large-binary node path

`Node 8 -> Node 6 -> Node 2 -> Node 4 -> Node 7 -> Node 9 -> Node 3`

- Node 8: HKDF-SHA-384 derives separate AES-256 and HMAC-SHA-384 keys from the ML-KEM shared secret and per-file salt.
- Node 6: zlib streaming compression; bypassed for CL4/CL5, matching the current `kod8.py` behavior.
- Node 2: ML-KEM-768 encapsulation protects the per-file secret. The container stores the KEM ciphertext; no fake zero-prefix is used.
- Node 4: HMAC-SHA-384 authenticates the KEM ciphertext and compressed stream.
- Node 7: AES-256-GCM encrypts independently authenticated chunks. Each chunk has a unique nonce derived from a random per-file prefix and its chunk index; the header and record metadata are AAD.
- Node 9: preserves the current source's 0x80/zero padding to a 1024-byte boundary.
- Node 3: SHA-512 digest over the encrypted record stream and Node 9 padding.
- Node 1: bypassed for binary files, matching current `node_1_terminal_reverse(..., is_bin=True)` behavior.
- Nodes 5 (Base32) and 10 (Affine) are present only as inactive/future code nodes; they are not in the active sequence.

## Current limitations / integration status

- This is a new `K8S2` container, not a legacy `.kod8` format. It cannot decrypt old files and the legacy engine cannot decrypt K8S2 files.
- The engine is currently a standalone module. The Tkinter UI is not yet wired to it. UI integration must avoid loading large files into `_file_bytes`, retaining encrypted output in `_enc`, or rendering the payload in the text widget. It should prompt for an output path and stream directly to it.
- A real ML-KEM-768 provider is mandatory. `OQSKEM768` expects `liboqs-python` and a working liboqs ML-KEM-768 implementation. No production fallback exists. The exact liboqs-python API/version should be validated on the target Windows machine before deployment.
- The test suite uses `FakeKEM`, explicitly test-only and cryptographically insecure. Passing these tests validates streaming/container mechanics, not ML-KEM interoperability or production cryptographic assurance.
- This initial module handles binary file mode. Text-mode Node 1 (Base64 plus whole-script reversal) is not yet integrated into the large-file path.

## Basic API

```python
from kod8_stream import encrypt_file, decrypt_file, OQSKEM768

kem = OQSKEM768()

# public_key must be the recipient's actual ML-KEM-768 public key.
result = encrypt_file(
    "input.bin", "input.bin.kod8",
    kem_public_key=public_key,
    kem=kem,
    cipher_id="CL6",
    chunk_size=8 * 1024 * 1024,
)

# private_key must match the public key used above.
result = decrypt_file(
    "input.bin.kod8", "restored.bin",
    kem_private_key=private_key,
    kem=kem,
)
```

The destination is committed using an atomic rename only after the relevant validation succeeds. Decryption verifies the outer SHA-512, every GCM chunk tag, Node 4 HMAC, Node 9 padding, and restored file length before publishing the plaintext.

## Tests

Run:

```bash
python -m unittest -v test_kod8_stream.py
```

The tests use a test-only fake KEM provider and cover empty files, multiple chunks, compression bypass, round-trip equality, and tamper detection.
