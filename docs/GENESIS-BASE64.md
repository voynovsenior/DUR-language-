# Experimental bounded canonical Base64 codecs

Native pure DUR `base64_codec` adds RFC 4648 standard padded Base64 (alphabet A–Z/a–z/0–9/+/ and mandatory final `=` padding when needed) and explicit Base64URL unpadded (alphabet A–Z/a–z/0–9/-_, no `=`). Separate named encode/decode APIs, opaque bytes in/out, no whitespace ignoring, alphabet mixing, misplaced or excessive padding, incomplete quantum or nonzero unused pad bits accepted. Empty valid. Decoders reject noncanonical alternative encodings rather than silently normalizing; exact input/output, no Unicode transformation. Bound raw 0..256 bytes, standard text 0..344 bytes, URL-safe unpadded 0..342 bytes, decoded bytes ≤256. Error160 size limit (checked before character validation when length implies an oversized output),161 malformed/noncanonical. No encryption, hashing, compression, authentication, streaming or arbitrary-size claim.

Read-only native adapter `base64.db6`: ASCII DB61, mode byte 1 standard encode,2 standard decode,3 URL-safe encode unpadded,4 URL-safe decode unpadded; remaining bytes payload, total ≤350. Error162 malformed adapter. Output ENCODED/DECODED lowercase hex or ERR, missing capability/file -1/-2. Native never writes fixture. Independent Python base64 codec with strict canonical re-encoding checks, seven RFC4648 test vectors, all bytes/lengths up to 256, actual native encoder output passed into decoder, noncanonical final bits, whitespace, mixed alphabets, padding, random malformed and size boundaries.

```sh
python3 tools/genesis/qa/base64_oracle.py path/to/dur-next
```
