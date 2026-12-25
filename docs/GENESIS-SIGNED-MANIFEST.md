# Experimental DUR local signed-artifact manifest verification

`examples/genesis/signed_manifest/signed_manifest.dur` implements a pure
verification-only SDK for a small local artifact. It uses existing DUR
Next `sha256` and `ed25519_verify` host primitives (Rust sha2 and
ed25519-dalek), not a newly invented cryptographic algorithm. No signing
operation, private-key storage or key generation is implemented.

Canonical DSM1 manifest exactly 84 bytes:

- ASCII DSM1 magic (4 bytes).
- Target identifier (32 opaque bytes).
- Nonnegative revision (signed i64 LE).
- Exact artifact byte length (signed i64 LE, 0..4096).
- SHA-256 digest of exact artifact bytes (32 bytes).

The Ed25519 signed message is ASCII DUR-SIGNED-MANIFEST-V1 followed by
these exact 84 bytes. Signature must be exactly 64 bytes; caller-pinned
public key and target identifier exactly 32 bytes each. The native pure
`verify(public_key,target,minimum_revision,manifest,signature,artifact)`
checks lengths, canonical magic, nonnegative revision/minimum, artifact size
bounds, exact target, revision >= minimum, actual artifact size and SHA-256,
then Ed25519 signature. A correctly formed mismatch returns Ok(false);
no execution/installation occurs. Errors: 90 invalid key/target/signature
length; 91 malformed manifest; 92 negative revision; 93 invalid size.
No private key is needed for verification.

**Trust boundary:** signer authenticity is relative to the independently
trusted public key. An untrusted key embedded alongside a signature cannot
establish publisher authenticity. The caller must independently obtain and
protect target and minimum-revision policy; the latter is not intrinsically
rollback-resistant storage. A matching signature does not establish safety,
license, functional correctness, confidentiality, timestamp, or secure
boot. No OS-level install, durable rollback protection, network activity,
revocation policy or device support is claimed. This bounded example is
not a general artifact package format or OTA implementation.

The separate native sample adapter reads only `signed.dsf` with explicit
read capability and never writes. Adapter DSF1 ASCII magic, key32, target32,
minimum revision i64 LE, 84-byte DSM1 manifest, signature64, remaining
artifact bytes. This fixture contains its own test pins for oracle convenience;
**never treat that as a trusted production key or revision source**.
Length 224..4321 (4097-byte artifact reaches module rejection), bad adapter
framing is error94. MATCH/MISMATCH or ERR code then main's 0; missing
capability/file returns -1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/signed_manifest_oracle.py path/to/dur-next
```
The Python harness requires the independently maintained `cryptography`
Ed25519 implementation and hashlib. It checks RFC 8032 section 7.1 TEST 1
public seed/key and empty-message signature, then creates deterministic
public test signatures in process memory only. These are intentionally
public non-secret test keys, not production signing keys. No key files.
Native verification is compared against independent exact manifest/target/
revision/hash/signature checks for empty and bounded artifacts, wrong
signer/domain, modified signature, payload or manifest, validly signed
wrong digest/target/size, stale and negative revisions, malformed frames,
separate pure client, and absent capability/file. Input fixture bytes are
checked unchanged on each execution.
