# Self-hosting milestone 1: a real lexer written in DUR

`examples/genesis/selfhost/lexer.dur` implements a bounded lexical scanner in
DUR Next, not a call to the existing Rust lexer. Reusable pure
`lex_ascii(Bytes data)` reads bytes, classifies tokens and calculates offsets
using DUR loops, conditions, arithmetic and text primitives. The Rust bootstrap
compiler generates the native executable; main adapts one local storage-read
capability with fixed key `source.dur`. No input is executed, no network,
arbitrary paths or input writes.

```sh
dur-next check examples/genesis/selfhost/lexer.dur
dur-next build examples/genesis/selfhost/lexer.dur my-lexer
mkdir lexer-input
printf 'int main(){return 42;}' > lexer-input/source.dur
DUR_STORAGE_ROOT="$PWD/lexer-input" ./my-lexer
```
Expected output:
```
OK
keyword 0 3
name 4 8
symbol 8 9
symbol 9 10
symbol 10 11
keyword 11 17
decimal 18 20
symbol 20 21
symbol 21 22
eof 22 22
0
```
Last 0 is established native main result, not a token. Missing read
authority/file yields -1/-2. On lexical error a report is ERR reason offset,
then main result 0. No partial token list on rejection.

Bounds and subset: 4096 bytes ASCII (preflight rejects non-ASCII and controls
except ASCII whitespace 9..13), 96 non-EOF tokens. Skips ASCII whitespace,
line comments to LF/end, nonnested block comments. Names
[A-Za-z_][A-Za-z_0-9]*; keywords int bool true false if else return pure mut while.
Decimal digit spans (not numerical conversion), rejecting letter/underscore
suffix. Single symbols ()[]{}.,:;+*/%=!<>&|^~- and longest two-character
== != <= >= && || << >>. No general Unicode, quotes, escapes, additional
compound operators, hex/float numeric semantics, or parsing. Offsets are
zero-based half-open spans including zero-length EOF. Errors: source_limit,
invalid_byte, unterminated_comment, numeric_suffix, unsupported_character,
token_limit. The first 512-token cap hit the native host's 4096-handle arena;
96 was adopted and tested instead. Single-scan primitive, not an unbounded
runtime session.

Independent acceptance:
```
python3 tools/genesis/qa/selfhost_lexer_oracle.py path/to/dur-next
```
Builds actual DUR source, compares dynamic byte fixtures with independent
Python regex oracle. Exact positions, limits, malformed byte/mixed cases,
missing read authority and file. Reports SHA256 of compiler/source/scanner.
Rust bootstrap/host/parser remain, no self-compilation or stable claim.

Add `--boundary-sweep` to test every byte value both after an ASCII token and
inside a block comment, and token counts 95–97 for four token classes. This
is a native differential test, not a proof. Under `--existing-binary` the
source hash identifies a reference, not proven provenance of that binary.
The oracle rejects Python's optimized mode, which disables assertions.
