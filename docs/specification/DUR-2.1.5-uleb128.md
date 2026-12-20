# Hosted canonical unsigned LEB128 (draft)

### `DUR-ULEB-CANONICAL`

The ordinary hosted encoder requires exactly `uint64` and returns Bytes.
The decoder takes Bytes and returns `Option<uint64>` without consuming the
input. The least significant group comes first. The high bit of each
byte marks continuation. A valid input has one to ten bytes, fits uint64
and uses the shortest possible encoding. Empty, unterminated, nonminimal,
above-width or trailing inputs have no decoded value.
