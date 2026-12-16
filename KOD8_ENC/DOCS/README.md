# KOD8

KOD8 is the encrypt/decrypt tool in the DILARA toolset: a desktop app
(`kod8_ui.py`) plus two independent engines behind it, each handling a
different size of input. There is a third, larger pipeline in the repository
(`kod8.py`) that is **not** part of the running app see
[Not currently part of the app](#not-currently-part-of-the-app) below before
assuming anything described there applies to what a user actually runs.

For a function-by-function reference what every node actually does,
independent of what it's named see
[`DOCS/kod8_node_atlas.tex`](DOCS/kod8_node_atlas.tex). For the security
audit and its findings, see [`DOCS/kod8_cryptanalysis.tex`](DOCS/kod8_cryptanalysis.tex).

## What's actually running

### 1. Text and small files `kod8_engine.py` (CL1–CL8)

Used by the app for anything under 64 MiB, and by `services/kod8_adapter.py`
for programmatic text encrypt/decrypt from the rest of DILARA.

This is a **classical, reversible obfuscation pipeline**, not a
cryptographic one. Each `CLn` strategy runs eight fixed steps repeating
XOR keystreams derived from a hash of a shared key, constant byte shifts,
string reversal/splitting chosen automatically from the input (Turkish
text → CL8, all-digit input → CL2, otherwise CL1). Several of the step
functions are named after real algorithms (`op_mlkem_encap`,
`op_rocca_s_stream`, `op_aegis256x`, `op_ascon128_sponge`, …) but, as their
own code comments say, those are **labels only**: none of them implements
the named algorithm. There is no AES, no HKDF, and no authentication tag
anywhere in this path a `.kod8` text file carries a plaintext header
(`# KOD8  cipher_id: CLn  bin: 0/1  ext: ...`) naming the strategy that
produced it, and that's the only metadata attached. Treat this engine as
obfuscation against casual inspection, not as protection against a
deliberate attacker who can see the source (the whole point of Kerckhoffs's
principle, and the original finding this tool's own security audit started
from).

### 2. Large files and `.kod8s` containers `kod8_stream.py`

Used by the app for anything over 64 MiB, or anything already recognized
as a `.kod8s` container by its magic bytes.

This one is real cryptography: **AES-256-GCM**, one independent
authenticated-encryption invocation per 16 MiB chunk, streamed directly
between disk files so peak memory stays bounded regardless of file size (a
600 MiB round trip holds under ~150 MiB RSS; see
`kod8_stream_selftest.py`). Each chunk's nonce is a random per-file prefix
plus an incrementing counter, and the chunk index plus an end-of-stream
flag are bound into the authenticated data, so a truncated, reordered,
duplicated, or tampered stream fails decryption instead of silently
producing wrong output. Key material comes from **HKDF-SHA256** over the
same shared legacy seed (`86247931`) used elsewhere in the project, mixed
with a random 16-byte salt stored per-file in the container header the
seed alone is not a secret (it's public in source), but the salt gives
every file an independently derived key regardless.

This engine is **not yet wired into `services/kod8_adapter.py`** only
the desktop app calls it.

## Not currently part of the app

`kod8.py` is a complete, separate Tkinter application with its own
ten-node pipeline (`node_1` … `node_10`) and its own "OEM Disk Provisioning
(CL9)" tab. **Nothing in the running app imports it** not `kod8_ui.py`,
not `services/kod8_adapter.py`. It predates the current split between
`kod8_engine.py`, `kod8_stream.py`, and the UI, and is kept in the repo
because it's what `kod8_cryptanalysis.tex` was originally written against
and what `DOCS/kod8_node_atlas.tex` catalogs in detail. Its node pipeline
*does* use real AES-256-GCM, HKDF-SHA384, and keyed HMAC-SHA384 (unlike
`kod8_engine.py` above) but also a few steps that don't do what they're
named (an unkeyed SHA-512 "integrity" wrapper that provides no real
tamper protection, and a 32-zero-byte placeholder standing in for a future
post-quantum wrap). Its CL9 disk-provisioning code is explicitly
self-labeled "Demonstrative Logic" in its own docstring: it generates real
random key tokens and writes one to disk, but does not call `diskpart`,
`manage-bde`, or `cryptsetup` against any actual drive. See the atlas for
the full per-node breakdown before relying on, fixing, or re-wiring any of
this.

## Deployment & usage

```bash
pip install cryptography psutil
python3 KOD8_ENC/kod8_ui.py
```

`cryptography` is required by both live engines. `psutil` is only required
if you also run `kod8.py` directly (its drive-listing helper uses
it; the running app does not).
