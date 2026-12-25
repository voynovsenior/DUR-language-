# Experimental DUR integrity SDK: payload commitments and record heads

`examples/genesis/integrity_sdk/integrity_sdk.dur` implements bounded pure
commitment and record hashing with the existing DUR Next `sha256` primitive.
No original cryptographic algorithm, networking, signatures, random generator
or blockchain consensus is implemented.

Exact version-one byte encodings:

- `payload_commitment(salt,payload)` = SHA-256(ASCII
  DUR-INTEGRITY-PAYLOAD-V1 || salt32 || signed LE i64 byte length ||
  raw payload), with length 0..256 inclusive. The salt must be exactly
  32 bytes. It is caller-provided, not automatically generated.
- `record_head(sequence,previous,commitment)` = SHA-256(ASCII
  DUR-INTEGRITY-RECORD-V1 || nonnegative signed LE i64 sequence ||
  previous32 || commitment32). Exact fixed field sizes. Only the
  commitment enters a record, not raw payload or salt.
- `verify_payload(expected,salt,payload)` and
  `verify_head(expected,sequence,previous,commitment)` return
  `Result<bool,int>`; false means a validly formed mismatch, not a
  parsing error.

Error 70 means wrong digest/salt length, 71 payload limit exceeded, 72
negative sequence. Expected digest length is checked before computing
verification. SHA-256 is applied to bounded canonical encodings, with
domain separation across record and payload inputs. Inputs are unchanged.

This is an integrity building block for local data, **not** authenticated
logging or a blockchain. A caller must separately obtain a trusted expected
head, enforce sequence and previous-head continuity, protect local storage,
and supply unpredictable non-reused salt if it wants to reduce guessing
of low-entropy payloads. A public/deterministic/reused salt does not hide
payloads from guessing. A digest is not encryption, a signature, proof of
authorship, or proof of time. Replacing both data and an untrusted expected
digest is outside this verifier's guarantees. The comparison uses the
existing byte equality helper; no constant-time claim. No network, hidden
mining or personal data publication occurs. The module does not claim
complete DURchain, complete privacy, or device/OS security.

The separate native local adapter reads only `integrity.dic` through explicit
read capability and never writes. Adapter DIC1 magic, mode byte:
1 salt32 + payload; 2 expected32 + salt32 + payload;
3 LE i64 sequence + previous32 + commitment32;
4 expected32 + LE i64 sequence + previous32 + commitment32.
Bad framing/op is error 73. Output HASH lowercase-hex, MATCH/MISMATCH,
or ERR code, then native main's 0; absent capability/file returns -1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/integrity_sdk_oracle.py path/to/dur-next
```
Actual native hash and verification outputs are compared with Python
hashlib over exact byte encodings for payload sizes 0..256. Payload, salt,
expected digest, sequence, previous head and commitment single-byte mutations
are rejected as mismatches, malformed frames and negative sequences are
refused, and an independent 20-record linkage fixture is checked. A separate
native pure client covers invalid digest lengths, with no external authority.
File bytes remain unchanged on every test invocation.
