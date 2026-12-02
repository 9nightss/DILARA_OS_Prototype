#!/usr/bin/env python3
# =============================================================================
# KOD8 STREAM  —  chunked AES-256-GCM container for large files (GB-TB scale)
# =============================================================================
# Why this exists (and why it's a separate format, not a patch to kod8_engine):
#
#   kod8_engine.run_kod8_pipeline() operates on a single Python `str`/`bytes`
#   object from end to end. Every one of its 8 steps builds a brand-new
#   full-size copy (pure-Python per-byte loops for the XOR/shift ops, plus a
#   whole-string reverse and a base64 encode/decode). For a 1GB file that's
#   already ~8-10x the file size in peak RAM, and the per-byte Python loops
#   mean the CPU time scales the same way: this is not just a memory problem,
#   it would not finish in any reasonable time at TB scale even with
#   unlimited RAM. Reading the file in chunks and feeding the *same* pipeline
#   chunk-by-chunk wouldn't fix that - the bottleneck is the per-byte Python
#   loop, not the read() call.
#
#   So large files get a different, real cryptographic primitive:
#   AES-256-GCM (via the `cryptography` package, which calls into OpenSSL -
#   hardware-accelerated, not a Python loop), applied independently to each
#   fixed-size chunk, streamed straight from the input file to the output
#   file. Peak memory is O(chunk_size) regardless of file size. Throughput is
#   OpenSSL's, not Python's.
#
#   Key handling deliberately reuses the same legacy seed the rest of the
#   project already shares (KOD8_KEY / the CHAOS password / "86247931"), the
#   same way ncia_cipher.py did: it is NOT treated as a real secret (the seed
#   is public in source), it is run through HKDF-SHA256 with a *per-file*
#   random salt stored in the container header, so every file still gets an
#   independent derived key even though the seed itself gives no real
#   confidentiality. This keeps all KOD8 subsystems on one shared root value,
#   per standing project constraint, without pretending that's a strong key.
#
# Container format (all integers big-endian):
#   magic        4 bytes   b"KD8S"
#   version      1 byte    0x01
#   salt         16 bytes  random, unique per file, used as HKDF salt
#   nonce_prefix 4 bytes   random, unique per file
#   chunk_size   4 bytes   plaintext bytes per chunk (last chunk may be short)
#   ---- then a sequence of frames until EOF ----
#   frame:
#     length     4 bytes   length of (ciphertext || 16-byte GCM tag)
#     payload    <length>  ciphertext || tag
#
# Per-chunk nonce = nonce_prefix (4 bytes) || chunk_index (8 bytes) = 12 bytes.
# The nonce prefix is random per file and the counter never repeats within a
# file, so no (key, nonce) pair is ever reused - required for GCM safety.
#
# Per-chunk AAD = magic || version || chunk_index (8 bytes) || is_last (1 byte)
# Binding the chunk index and an end-of-stream flag into the authenticated
# data means a tampered/reordered/truncated/duplicated/extended ciphertext
# stream fails decryption instead of silently producing wrong output -
# GCM's own tag only proves a chunk wasn't altered, not that it's in the
# right place or that the stream wasn't cut short, so that has to be added
# explicitly.
#
# This also sidesteps AES-GCM's own per-invocation data limit (NIST SP
# 800-38D recommends capping a single (key, nonce) encryption at ~64GB of
# plaintext): because every chunk is its own GCM invocation with its own
# nonce, a multi-TB file is just many small invocations, never one giant one.
# =============================================================================

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import BinaryIO, Callable, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

MAGIC = b"KD8S"
VERSION = 1

DEFAULT_CHUNK_SIZE = 16 * 1024 * 1024  # 16 MiB: small enough to bound RAM,
                                        # large enough to keep per-chunk
                                        # overhead (frame length prefix, GCM
                                        # tag, nonce/AAD setup) negligible.

_SALT_LEN = 16
_NONCE_PREFIX_LEN = 4
_TAG_LEN = 16
_HEADER_LEN = len(MAGIC) + 1 + _SALT_LEN + _NONCE_PREFIX_LEN + 4

# Large-file threshold: files at or below this size keep using the existing
# kod8_engine text pipeline (untouched - it already works, and small text is
# meant to stay human-pasteable/ciphertext-in-a-box). Anything bigger is
# routed through this streaming format instead of being force-fit into the
# string pipeline.
LARGE_FILE_THRESHOLD = 64 * 1024 * 1024  # 64 MiB

# Same shared legacy seed used across KOD8_KEY / CHAOS / ncia_cipher.py.
# Not a real secret on its own - see module docstring above.
_LEGACY_SEED = b"86247931"


class Kod8StreamError(Exception):
    """Raised for malformed containers, wrong keys, or tampered ciphertext."""


@dataclass(frozen=True)
class StreamHeader:
    version: int
    salt: bytes
    nonce_prefix: bytes
    chunk_size: int


def _derive_key(salt: bytes, seed: bytes = _LEGACY_SEED) -> bytes:
    """HKDF-SHA256(seed, salt) -> 32-byte AES-256 key. Per-file salt means
    every encrypted file gets an independent key even though the seed is
    shared and public."""
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt,
                info=b"KOD8-STREAM-v1")
    return hkdf.derive(seed)


def _write_header(out: BinaryIO, salt: bytes, nonce_prefix: bytes,
                   chunk_size: int) -> None:
    out.write(MAGIC)
    out.write(bytes([VERSION]))
    out.write(salt)
    out.write(nonce_prefix)
    out.write(struct.pack(">I", chunk_size))


def _read_header(inp: BinaryIO) -> StreamHeader:
    blob = inp.read(_HEADER_LEN)
    if len(blob) != _HEADER_LEN:
        raise Kod8StreamError("Not a KOD8 stream container (header too short).")
    magic = blob[:4]
    if magic != MAGIC:
        raise Kod8StreamError("Not a KOD8 stream container (bad magic).")
    version = blob[4]
    if version != VERSION:
        raise Kod8StreamError(f"Unsupported KOD8 stream version {version}.")
    off = 5
    salt = blob[off:off + _SALT_LEN]; off += _SALT_LEN
    nonce_prefix = blob[off:off + _NONCE_PREFIX_LEN]; off += _NONCE_PREFIX_LEN
    chunk_size = struct.unpack(">I", blob[off:off + 4])[0]
    if chunk_size <= 0 or chunk_size > 256 * 1024 * 1024:
        raise Kod8StreamError(f"Implausible chunk size in header: {chunk_size}.")
    return StreamHeader(version=version, salt=salt, nonce_prefix=nonce_prefix,
                         chunk_size=chunk_size)


def _chunk_nonce(nonce_prefix: bytes, chunk_index: int) -> bytes:
    return nonce_prefix + struct.pack(">Q", chunk_index)


def _chunk_aad(chunk_index: int, is_last: bool) -> bytes:
    return MAGIC + bytes([VERSION]) + struct.pack(">Q", chunk_index) + bytes([1 if is_last else 0])


def is_stream_container(path: str) -> bool:
    """Peek at a file's first bytes to tell whether it's a KOD8 stream
    container, without reading the rest of it."""
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


ProgressCB = Optional[Callable[[int, int], None]]  # (bytes_done, total_bytes) -> None


def encrypt_file(src_path: str, dst_path: str, *, seed: bytes = _LEGACY_SEED,
                  chunk_size: int = DEFAULT_CHUNK_SIZE,
                  progress_cb: ProgressCB = None) -> None:
    """Stream-encrypt src_path -> dst_path. Peak memory is O(chunk_size),
    independent of file size."""
    salt = os.urandom(_SALT_LEN)
    nonce_prefix = os.urandom(_NONCE_PREFIX_LEN)
    key = _derive_key(salt, seed)
    aesgcm = AESGCM(key)

    total = os.path.getsize(src_path)
    done = 0
    with open(src_path, "rb") as inp, open(dst_path, "wb") as out:
        _write_header(out, salt, nonce_prefix, chunk_size)
        chunk_index = 0
        chunk = inp.read(chunk_size)
        while True:
            next_chunk = inp.read(chunk_size)
            is_last = (len(next_chunk) == 0)
            nonce = _chunk_nonce(nonce_prefix, chunk_index)
            aad = _chunk_aad(chunk_index, is_last)
            ct = aesgcm.encrypt(nonce, chunk, aad)
            out.write(struct.pack(">I", len(ct)))
            out.write(ct)
            done += len(chunk)
            if progress_cb:
                progress_cb(done, total)
            if is_last:
                break
            chunk_index += 1
            chunk = next_chunk
        # Degenerate case: a zero-byte source file. The loop above always
        # writes at least one (possibly empty) final chunk, so an empty
        # input still produces a valid, decryptable empty-payload container.


def decrypt_file(src_path: str, dst_path: str, *, seed: bytes = _LEGACY_SEED,
                  progress_cb: ProgressCB = None) -> None:
    """Stream-decrypt src_path -> dst_path. Raises Kod8StreamError on a
    truncated, reordered, duplicated, or tampered container (wrong key looks
    the same as tampering: GCM can't tell them apart, by design)."""
    total = os.path.getsize(src_path)
    with open(src_path, "rb") as inp:
        header = _read_header(inp)
        key = _derive_key(header.salt, seed)
        aesgcm = AESGCM(key)
        done = _HEADER_LEN
        with open(dst_path, "wb") as out:
            chunk_index = 0
            while True:
                len_blob = inp.read(4)
                if len(len_blob) == 0:
                    raise Kod8StreamError(
                        "Truncated KOD8 stream container: stream ended before "
                        "a final chunk was marked complete.")
                if len(len_blob) != 4:
                    raise Kod8StreamError("Truncated KOD8 stream container (bad frame length).")
                frame_len = struct.unpack(">I", len_blob)[0]
                if frame_len < _TAG_LEN or frame_len > header.chunk_size + _TAG_LEN + 1024:
                    raise Kod8StreamError("Corrupted KOD8 stream container (implausible frame length).")
                payload = inp.read(frame_len)
                if len(payload) != frame_len:
                    raise Kod8StreamError("Truncated KOD8 stream container (short frame).")
                done += 4 + frame_len
                # Try this chunk as a non-final chunk first, then as final;
                # whichever AAD matches the tag is the truth, since the
                # sender commits to is_last via the AAD it authenticated.
                nonce = _chunk_nonce(header.nonce_prefix, chunk_index)
                plaintext = None
                is_last = False
                for candidate_last in (False, True):
                    try:
                        plaintext = aesgcm.decrypt(
                            nonce, payload, _chunk_aad(chunk_index, candidate_last))
                        is_last = candidate_last
                        break
                    except Exception:
                        continue
                if plaintext is None:
                    raise Kod8StreamError(
                        "Decryption failed: wrong key, or the file was "
                        "truncated, reordered, duplicated, or tampered with.")
                out.write(plaintext)
                if progress_cb:
                    progress_cb(done, total)
                if is_last:
                    break
                chunk_index += 1
            # If we broke out on a chunk claiming to be last but more bytes
            # remain in the input, that's extra trailing data stitched onto
            # a valid container - reject it rather than silently ignoring it.
            trailing = inp.read(1)
            if trailing:
                raise Kod8StreamError(
                    "Corrupted KOD8 stream container: data follows the "
                    "final chunk.")
