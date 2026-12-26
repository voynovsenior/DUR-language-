# Canonical component percent encoding

The pure DUR module `examples/genesis/serialization/percent_codec.dur` implements a bounded byte-component codec using the RFC 3986 unreserved ASCII alphabet (`A-Z a-z 0-9 - . _ ~`). Every other byte is encoded as percent plus two uppercase hexadecimal digits. The maximum raw component is 256 bytes and maximum encoded length is 768 bytes. Empty input is accepted and invalid UTF-8 bytes round-trip as raw bytes; no text transcoding occurs.

The decoder accepts only exact canonical encoder outputs: lowercase/malformed escapes, escaped unreserved characters, raw spaces or delimiters and raw non-ASCII bytes are rejected. A plus sign is encoded as %2B and never interpreted as a space. Errors 193 and 194 indicate size and invalid canonical syntax respectively. The decoder applies guards left to right with aggregate input limit checked first.

These functions do not parse URLs, implement HTML form escaping, grant authorization or validate paths or network destinations. The demo reads a bounded local fixture through a scoped storage capability, with error 195 for invalid demo framing.

Test: `python3 tools/genesis/qa/percent_codec_oracle.py PATH_TO_DUR_NEXT`.
