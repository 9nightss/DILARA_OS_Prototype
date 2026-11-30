"""KOD8 Stream v2: bounded-memory binary-file processing.

This is an independent engine. It does not alter or replace the legacy KOD8
pipeline. The active binary-file node path is represented as:
    Node 8 -> Node 6 -> Node 2 -> Node 4 -> Node 7 -> Node 9 -> Node 3
Node 1 is bypassed for binary files, matching the current kod8.py behavior.
Nodes 5 (Base32) and 10 (Affine) are intentionally not active.

Production encryption/decryption requires a real ML-KEM-768 provider. The
included OQS adapter uses liboqs-python when installed; tests may inject a
non-production fake provider. No placeholder KEM behavior is provided.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import shutil
import struct
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b"K8S2"
FORMAT_VERSION = 2
HEADER_PREFIX = struct.Struct(">4sI")
RECORD_PREFIX = struct.Struct(">II")  # chunk index, plaintext length
DIGEST_SIZE = hashlib.sha512().digest_size
HMAC_SIZE = hashlib.sha384().digest_size
DEFAULT_CHUNK_SIZE = 8 * 1024 * 1024
MAX_CHUNK_SIZE = 64 * 1024 * 1024
MAX_HEADER_SIZE = 1024 * 1024
HKDF_INFO = b"KOD8-NCIA-COMPLIANT-PIPELINE/STREAM-V2"
ACTIVE_NODES = [8, 6, 2, 4, 7, 9, 3, 1]


class KEMProvider(Protocol):
    algorithm: str

    def encapsulate(self, public_key: bytes) -> tuple[bytes, bytes]: ...
    def decapsulate(self, ciphertext: bytes, private_key: bytes) -> bytes: ...


class OQSKEM768:
    """ML-KEM-768 adapter for liboqs-python (package import name: oqs)."""
    algorithm = "ML-KEM-768"

    @staticmethod
    def _module():
        try:
            import oqs  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "ML-KEM-768 provider unavailable. Install/configure liboqs-python; "
                "KOD8 will not substitute a placeholder key wrapper."
            ) from exc
        return oqs

    def encapsulate(self, public_key: bytes) -> tuple[bytes, bytes]:
        oqs = self._module()
        with oqs.KeyEncapsulation(self.algorithm) as kem:
            ciphertext, shared_secret = kem.encap_secret(public_key)
        return bytes(ciphertext), bytes(shared_secret)

    def decapsulate(self, ciphertext: bytes, private_key: bytes) -> bytes:
        oqs = self._module()
        with oqs.KeyEncapsulation(self.algorithm, secret_key=private_key) as kem:
            return bytes(kem.decap_secret(ciphertext))


@dataclass(frozen=True)
class StreamResult:
    input_bytes: int
    output_bytes: int
    chunks: int
    compressed: bool
    format_version: int = FORMAT_VERSION


def _derive_keys(shared_secret: bytes, salt: bytes) -> tuple[bytes, bytes]:
    material = HKDF(
        algorithm=hashes.SHA384(), length=32 + 48, salt=salt, info=HKDF_INFO
    ).derive(shared_secret)
    return material[:32], material[32:]


def _write_compressed(source: Path, target: Path, enabled: bool,
                      io_size: int = DEFAULT_CHUNK_SIZE) -> int:
    total = 0
    if not enabled:
        with source.open("rb") as src, target.open("wb") as dst:
            while True:
                block = src.read(io_size)
                if not block:
                    break
                dst.write(block)
                total += len(block)
        return total

    compressor = zlib.compressobj(level=9)
    with source.open("rb") as src, target.open("wb") as dst:
        while True:
            block = src.read(io_size)
            if not block:
                break
            encoded = compressor.compress(block)
            if encoded:
                dst.write(encoded)
                total += len(encoded)
        tail = compressor.flush()
        if tail:
            dst.write(tail)
            total += len(tail)
    return total


def _copy_and_hash(src: BinaryIO, dst: BinaryIO, length: int,
                   digest, block_size: int) -> None:
    remaining = length
    while remaining:
        block = src.read(min(block_size, remaining))
        if not block:
            raise ValueError("KOD8 Stream: unexpected end of file.")
        dst.write(block)
        digest.update(block)
        remaining -= len(block)


def _atomic_temp_path(destination: Path) -> tuple[int, str]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    return tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".part",
                            dir=str(destination.parent))


def encrypt_file(source_path: str | os.PathLike, output_path: str | os.PathLike,
                 *, kem_public_key: bytes, kem: KEMProvider | None = None,
                 cipher_id: str = "CL6", extension: str | None = None,
                 chunk_size: int = DEFAULT_CHUNK_SIZE) -> StreamResult:
    """Encrypt a binary file using the v2 stream container.

    Output is written to a sibling temporary file and atomically committed.
    Node 6 is bypassed for CL4/CL5, matching the existing pipeline.
    """
    source, destination = Path(source_path), Path(output_path)
    if not source.is_file():
        raise FileNotFoundError(source)
    if not 1 <= chunk_size <= MAX_CHUNK_SIZE:
        raise ValueError(f"chunk_size must be between 1 and {MAX_CHUNK_SIZE} bytes")
    kem = kem or OQSKEM768()
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_stat = source.stat()
    original_size = source_stat.st_size
    compressed = cipher_id not in ("CL4", "CL5")
    kem_ciphertext, shared_secret = kem.encapsulate(kem_public_key)
    if not kem_ciphertext or not shared_secret:
        raise ValueError("KOD8 Stream: KEM provider returned empty key material.")

    salt = os.urandom(16)
    nonce_prefix = os.urandom(8)
    aes_key, hmac_key = _derive_keys(shared_secret, salt)
    temp_dir = tempfile.mkdtemp(prefix="kod8-stream-", dir=str(destination.parent))
    output_tmp = None
    try:
        compressed_path = Path(temp_dir) / "node6.bin"
        stage_path = Path(temp_dir) / "node4-stage.bin"
        compressed_size = _write_compressed(source, compressed_path, compressed, chunk_size)

        # Node 4 authenticates the Node 2 encapsulation metadata and Node 6 output.
        mac = hmac.new(hmac_key, digestmod=hashlib.sha384)
        mac.update(kem_ciphertext)
        with compressed_path.open("rb") as src, stage_path.open("wb") as dst:
            dst.write(b"\x00" * HMAC_SIZE)  # reserve Node 4 prefix
            while True:
                block = src.read(chunk_size)
                if not block:
                    break
                mac.update(block)
                dst.write(block)
            dst.seek(0)
            dst.write(mac.digest())

        stage_size = HMAC_SIZE + compressed_size
        chunk_count = (stage_size + chunk_size - 1) // chunk_size
        if chunk_count > 0xFFFFFFFF:
            raise ValueError("KOD8 Stream: chunk count exceeds nonce/index capacity.")
        body_length = stage_size + chunk_count * (RECORD_PREFIX.size + 16)
        padding_length = 1024 - (body_length % 1024)  # preserve legacy Node 9 rule
        header = {
            "version": FORMAT_VERSION,
            "container": "KOD8-STREAM",
            "cipher_id": cipher_id,
            "extension": extension or source.suffix,
            "binary": True,
            "nodes": ACTIVE_NODES,
            "node5_active": False,
            "node10_active": False,
            "node2_algorithm": kem.algorithm,
            "kem_ciphertext": base64.b64encode(kem_ciphertext).decode("ascii"),
            "salt": base64.b64encode(salt).decode("ascii"),
            "nonce_prefix": base64.b64encode(nonce_prefix).decode("ascii"),
            "chunk_size": chunk_size,
            "chunk_count": chunk_count,
            "original_size": original_size,
            "compressed_size": compressed_size,
            "stage_size": stage_size,
            "body_length": body_length,
            "padding_length": padding_length,
            "compression": compressed,
            "node1_binary_bypass": True,
        }
        header_bytes = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if len(header_bytes) > MAX_HEADER_SIZE:
            raise ValueError("KOD8 Stream: header exceeds size limit.")
        header_hash = hashlib.sha256(header_bytes).digest()

        fd, output_tmp = _atomic_temp_path(destination)
        body_hash = hashlib.sha512()
        with os.fdopen(fd, "w+b") as out, stage_path.open("rb") as stage:
            out.write(HEADER_PREFIX.pack(MAGIC, len(header_bytes)))
            out.write(header_bytes)
            digest_offset = out.tell()
            out.write(b"\x00" * DIGEST_SIZE)  # Node 3 digest, backfilled after Node 9
            aesgcm = AESGCM(aes_key)
            for index in range(chunk_count):
                plain = stage.read(chunk_size)
                if not plain:
                    raise ValueError("KOD8 Stream: staging file ended unexpectedly.")
                record = RECORD_PREFIX.pack(index, len(plain))
                nonce = nonce_prefix + index.to_bytes(4, "big")
                aad = header_hash + record
                encrypted = aesgcm.encrypt(nonce, plain, aad)
                out.write(record)
                out.write(encrypted)
                body_hash.update(record)
                body_hash.update(encrypted)
            if stage.read(1):
                raise ValueError("KOD8 Stream: staging file grew unexpectedly.")
            padding = b"\x80" + b"\x00" * (padding_length - 1)
            out.write(padding)
            body_hash.update(padding)
            end_pos = out.tell()
            out.seek(digest_offset)
            out.write(body_hash.digest())
            out.seek(end_pos)
            out.flush()
            os.fsync(out.fileno())

        # Refuse to commit if the source changed while it was being processed.
        after = source.stat()
        if (after.st_size, after.st_mtime_ns, after.st_ino) != (
            source_stat.st_size, source_stat.st_mtime_ns, source_stat.st_ino
        ):
            raise RuntimeError("KOD8 Stream: source file changed during encryption; output discarded.")
        os.replace(output_tmp, destination)
        output_tmp = None
        return StreamResult(original_size, destination.stat().st_size, chunk_count, compressed)
    finally:
        if output_tmp and os.path.exists(output_tmp):
            os.unlink(output_tmp)
        shutil.rmtree(temp_dir, ignore_errors=True)


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("KOD8 Stream: truncated container.")
    return data


def _validate_header(header: dict) -> None:
    required = {
        "version", "container", "cipher_id", "node2_algorithm", "kem_ciphertext",
        "salt", "nonce_prefix", "chunk_size", "chunk_count", "original_size",
        "compressed_size", "stage_size", "body_length", "padding_length", "compression",
    }
    if not required.issubset(header):
        raise ValueError("KOD8 Stream: required header field missing.")
    if header["version"] != FORMAT_VERSION or header["container"] != "KOD8-STREAM":
        raise ValueError("KOD8 Stream: unsupported container version.")
    if header["node2_algorithm"] != "ML-KEM-768":
        raise ValueError("KOD8 Stream: unsupported key encapsulation algorithm.")
    chunk_size = header["chunk_size"]
    if not isinstance(chunk_size, int) or not 1 <= chunk_size <= MAX_CHUNK_SIZE:
        raise ValueError("KOD8 Stream: invalid chunk size.")
    for key in ("chunk_count", "original_size", "compressed_size", "stage_size", "body_length", "padding_length"):
        if not isinstance(header[key], int) or header[key] < 0:
            raise ValueError(f"KOD8 Stream: invalid {key}.")
    expected_stage = HMAC_SIZE + header["compressed_size"]
    expected_chunks = (expected_stage + chunk_size - 1) // chunk_size
    expected_body = expected_stage + expected_chunks * (RECORD_PREFIX.size + 16)
    expected_padding = 1024 - (expected_body % 1024)
    if (header["stage_size"], header["chunk_count"], header["body_length"], header["padding_length"]) != (
        expected_stage, expected_chunks, expected_body, expected_padding
    ):
        raise ValueError("KOD8 Stream: inconsistent container lengths.")
    if expected_chunks > 0xFFFFFFFF:
        raise ValueError("KOD8 Stream: chunk count exceeds supported limit.")


def decrypt_file(source_path: str | os.PathLike, output_path: str | os.PathLike,
                 *, kem_private_key: bytes, kem: KEMProvider | None = None,
                 io_size: int = DEFAULT_CHUNK_SIZE) -> StreamResult:
    """Authenticate and decrypt a KOD8 Stream v2 binary file.

    No plaintext is committed to output_path until all chunk tags, Node 4 HMAC,
    Node 3 SHA-512, Node 9 framing, and the decompressed length are validated.
    """
    source, destination = Path(source_path), Path(output_path)
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if io_size <= 0:
        raise ValueError("io_size must be positive")
    kem = kem or OQSKEM768()
    temp_dir = tempfile.mkdtemp(prefix="kod8-stream-dec-", dir=str(destination.parent))
    output_tmp = None
    try:
        with source.open("rb") as container:
            magic, header_len = HEADER_PREFIX.unpack(_read_exact(container, HEADER_PREFIX.size))
            if magic != MAGIC or not 1 <= header_len <= MAX_HEADER_SIZE:
                raise ValueError("KOD8 Stream: invalid magic or header length.")
            header_bytes = _read_exact(container, header_len)
            try:
                header = json.loads(header_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("KOD8 Stream: malformed header.") from exc
            _validate_header(header)
            expected_digest = _read_exact(container, DIGEST_SIZE)
            body_and_padding = header["body_length"] + header["padding_length"]
            expected_file_size = HEADER_PREFIX.size + header_len + DIGEST_SIZE + body_and_padding
            if source.stat().st_size != expected_file_size:
                raise ValueError("KOD8 Stream: container size does not match authenticated lengths.")
            body_path = Path(temp_dir) / "node9-body.bin"
            digest = hashlib.sha512()
            with body_path.open("wb") as body_out:
                _copy_and_hash(container, body_out, body_and_padding, digest, io_size)
            if container.read(1):
                raise ValueError("KOD8 Stream: unexpected trailing data.")
            if not hmac.compare_digest(digest.digest(), expected_digest):
                raise ValueError("KOD8 Stream: Node 3 SHA-512 integrity check failed.")

        kem_ciphertext = base64.b64decode(header["kem_ciphertext"], validate=True)
        salt = base64.b64decode(header["salt"], validate=True)
        nonce_prefix = base64.b64decode(header["nonce_prefix"], validate=True)
        if len(salt) != 16 or len(nonce_prefix) != 8:
            raise ValueError("KOD8 Stream: invalid salt or nonce prefix.")
        shared_secret = kem.decapsulate(kem_ciphertext, kem_private_key)
        if not shared_secret:
            raise ValueError("KOD8 Stream: KEM provider returned an empty shared secret.")
        aes_key, hmac_key = _derive_keys(shared_secret, salt)
        header_hash = hashlib.sha256(header_bytes).digest()
        stage_path = Path(temp_dir) / "node4-stage.bin"
        body_hash_length = header["body_length"]
        with body_path.open("rb") as body, stage_path.open("wb") as stage:
            aesgcm = AESGCM(aes_key)
            stage_written = 0
            for index in range(header["chunk_count"]):
                record = _read_exact(body, RECORD_PREFIX.size)
                record_index, plain_len = RECORD_PREFIX.unpack(record)
                expected_len = min(header["chunk_size"], header["stage_size"] - stage_written)
                if record_index != index or plain_len != expected_len or plain_len <= 0:
                    raise ValueError("KOD8 Stream: chunk sequence or length invalid.")
                encrypted = _read_exact(body, plain_len + 16)
                nonce = nonce_prefix + index.to_bytes(4, "big")
                try:
                    plain = aesgcm.decrypt(nonce, encrypted, header_hash + record)
                except Exception as exc:
                    raise ValueError(f"KOD8 Stream: AES-GCM authentication failed on chunk {index}.") from exc
                stage.write(plain)
                stage_written += len(plain)
            if stage_written != header["stage_size"]:
                raise ValueError("KOD8 Stream: decrypted stage length mismatch.")
            padding = _read_exact(body, header["padding_length"])
            if padding != b"\x80" + b"\x00" * (header["padding_length"] - 1):
                raise ValueError("KOD8 Stream: Node 9 framing validation failed.")
            if body.read(1):
                raise ValueError("KOD8 Stream: unexpected body data.")

        # Node 4: verify HMAC over the Node 2 encapsulation and Node 6 stream.
        mac = hmac.new(hmac_key, digestmod=hashlib.sha384)
        mac.update(kem_ciphertext)
        with stage_path.open("rb") as stage:
            expected_mac = _read_exact(stage, HMAC_SIZE)
            while True:
                block = stage.read(io_size)
                if not block:
                    break
                mac.update(block)
        if not hmac.compare_digest(mac.digest(), expected_mac):
            raise ValueError("KOD8 Stream: Node 4 HMAC-SHA-384 verification failed.")

        fd, output_tmp = _atomic_temp_path(destination)
        written = 0
        with os.fdopen(fd, "wb") as out, stage_path.open("rb") as stage:
            stage.seek(HMAC_SIZE)
            if header["compression"]:
                decompressor = zlib.decompressobj()
                expected_size = header["original_size"]
                while True:
                    block = stage.read(io_size)
                    if not block:
                        break
                    pending = block
                    while pending:
                        # Bound decompression output to the authenticated original size.
                        allowance = expected_size - written + 1
                        plain = decompressor.decompress(pending, allowance)
                        pending = decompressor.unconsumed_tail
                        if written + len(plain) > expected_size:
                            raise ValueError("KOD8 Stream: Node 6 output exceeds authenticated original size.")
                        if plain:
                            out.write(plain)
                            written += len(plain)
                        if pending and not plain and written >= expected_size:
                            raise ValueError("KOD8 Stream: Node 6 output exceeds authenticated original size.")
                tail = decompressor.flush(expected_size - written + 1)
                if written + len(tail) > expected_size:
                    raise ValueError("KOD8 Stream: Node 6 output exceeds authenticated original size.")
                if tail:
                    out.write(tail)
                    written += len(tail)
                if not decompressor.eof or decompressor.unused_data:
                    raise ValueError("KOD8 Stream: Node 6 compressed stream is incomplete or has trailing data.")
            else:
                while True:
                    block = stage.read(io_size)
                    if not block:
                        break
                    out.write(block)
                    written += len(block)
            out.flush()
            os.fsync(out.fileno())
        if written != header["original_size"]:
            raise ValueError("KOD8 Stream: restored file size does not match authenticated header.")
        os.replace(output_tmp, destination)
        output_tmp = None
        return StreamResult(written, destination.stat().st_size,
                            header["chunk_count"], bool(header["compression"]))
    finally:
        if output_tmp and os.path.exists(output_tmp):
            os.unlink(output_tmp)
        shutil.rmtree(temp_dir, ignore_errors=True)
