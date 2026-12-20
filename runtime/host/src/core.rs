use ed25519_dalek::{Signature, VerifyingKey};
use serde_json::{Map, Value};
use sha2::{Digest, Sha256};
use std::cell::RefCell;
use std::io::{self as stdio, Write};

// The host manifest deliberately shares one pinned dependency set between
// ordinary and uint256 programs. A type alias makes that contract explicit
// without executing or linking arithmetic into programs that do not use it.
pub mod numeric {
    pub type U256 = ethnum::U256;
}


pub const BLOB_LIMIT: usize = 1 << 20;
const ARENA_LIMIT: usize = 16 << 20;
const HANDLE_LIMIT: usize = 4096;
const JSON_DEPTH_LIMIT: usize = 64;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Bytes(usize);

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Text(usize);

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Json(usize);

enum Item {
    Bytes(Box<[u8]>),
    Text(Box<str>),
    Json(Value),
}

#[derive(Default)]
struct Arena {
    items: Vec<Item>,
    charge: usize,
}

thread_local! {
    static ARENA: RefCell<Arena> = RefCell::new(Arena::default());
}

pub fn trap(message: &str) -> ! {
    let _ = writeln!(stdio::stderr().lock(), "DUR runtime error: {message}");
    std::process::exit(1);
}

fn bounded(len: usize) {
    if len > BLOB_LIMIT {
        trap("value exceeds 1 MiB");
    }
}

fn save(item: Item, charge: usize) -> usize {
    ARENA.with(|arena| {
        let mut arena = arena.borrow_mut();
        let budget = arena
            .charge
            .checked_add(charge)
            .and_then(|n| n.checked_add(64))
            .unwrap_or_else(|| trap("runtime arena limit"));
        if arena.items.len() >= HANDLE_LIMIT || budget > ARENA_LIMIT {
            trap("runtime arena limit");
        }
        let id = arena.items.len();
        arena.items.push(item);
        arena.charge = budget;
        id
    })
}

pub fn make_bytes(data: Vec<u8>) -> Bytes {
    bounded(data.len());
    let len = data.len();
    Bytes(save(Item::Bytes(data.into_boxed_slice()), len))
}

pub fn make_text(data: String) -> Text {
    bounded(data.len());
    let len = data.len();
    Text(save(Item::Text(data.into_boxed_str()), len))
}

pub fn text_literal(data: &str) -> Text {
    bounded(data.len());
    make_text(data.to_owned())
}

fn with_bytes<R>(handle: Bytes, f: impl FnOnce(&[u8]) -> R) -> R {
    ARENA.with(|arena| {
        let arena = arena.borrow();
        match arena.items.get(handle.0) {
            Some(Item::Bytes(value)) => f(value),
            _ => trap("invalid bytes handle"),
        }
    })
}

pub(crate) fn with_text<R>(handle: Text, f: impl FnOnce(&str) -> R) -> R {
    ARENA.with(|arena| {
        let arena = arena.borrow();
        match arena.items.get(handle.0) {
            Some(Item::Text(value)) => f(value),
            _ => trap("invalid text handle"),
        }
    })
}

pub fn read_bytes(handle: Bytes) -> Vec<u8> {
    with_bytes(handle, |data| data.to_vec())
}

pub fn read_text(handle: Text) -> String {
    with_text(handle, |data| data.to_owned())
}

pub(crate) fn read_bytes_exact_8(handle: Bytes) -> Option<[u8; 8]> {
    with_bytes(handle, |data| data.try_into().ok())
}

pub fn i64_to_le(value: i64) -> Bytes {
    make_bytes(value.to_le_bytes().to_vec())
}

pub fn u64_to_be(value: u64) -> Bytes {
    make_bytes(value.to_be_bytes().to_vec())
}

pub fn u64_to_le(value: u64) -> Bytes {
    make_bytes(value.to_le_bytes().to_vec())
}

pub fn try_u64_from_be(bytes: Bytes) -> Option<u64> {
    read_bytes_exact_8(bytes).map(u64::from_be_bytes)
}

pub fn try_u64_from_le(bytes: Bytes) -> Option<u64> {
    read_bytes_exact_8(bytes).map(u64::from_le_bytes)
}

const ULEB64_MAX_BYTES: usize = 10;

pub fn u64_to_uleb128(mut value: u64) -> Bytes {
    let mut buffer = [0u8; ULEB64_MAX_BYTES];
    for (index, slot) in buffer.iter_mut().enumerate() {
        let digit = (value & 0x7f) as u8;
        value >>= 7;
        if value == 0 {
            *slot = digit;
            return make_bytes(buffer[..=index].to_vec());
        }
        *slot = digit | 0x80;
    }
    unreachable!("64 bits fit in ten seven-bit groups")
}

pub fn try_u64_from_uleb128(value: Bytes) -> Option<u64> {
    with_bytes(value, |input| {
        if !(1..=ULEB64_MAX_BYTES).contains(&input.len()) {
            return None;
        }
        let mut result = 0u64;
        for (index, &byte) in input.iter().enumerate() {
            let digit = u64::from(byte & 0x7f);
            if index == ULEB64_MAX_BYTES - 1 && digit > 1 {
                return None;
            }
            result |= digit << (index * 7);
            if byte & 0x80 == 0 {
                return (index + 1 == input.len() && (index == 0 || digit != 0)).then_some(result);
            }
        }
        None
    })
}

pub fn bytes_len(value: Bytes) -> i64 {
    with_bytes(value, |data| data.len() as i64)
}

fn index(index: i64) -> usize {
    usize::try_from(index).unwrap_or_else(|_| trap("bytes index out of bounds"))
}

pub fn bytes_get(value: Bytes, at: i64) -> i64 {
    with_bytes(value, |data| match data.get(index(at)) {
        Some(&byte) => i64::from(byte),
        None => trap("bytes index out of bounds"),
    })
}

pub fn bytes_slice(value: Bytes, start: i64, end: i64) -> Bytes {
    let copied = with_bytes(value, |data| match data.get(index(start)..index(end)) {
        Some(slice) => slice.to_vec(),
        None => trap("bytes slice out of bounds"),
    });
    make_bytes(copied)
}

pub(crate) fn bytes_get_raw(value: Bytes, at: i64) -> Option<i64> {
    let at = usize::try_from(at).ok()?;
    with_bytes(value, |data| data.get(at).copied().map(i64::from))
}

pub(crate) fn bytes_slice_raw(value: Bytes, start: i64, end: i64) -> Option<Vec<u8>> {
    let (start, end) = (usize::try_from(start).ok()?, usize::try_from(end).ok()?);
    with_bytes(value, |data| data.get(start..end).map(<[u8]>::to_vec))
}

const BYTE_COMPOSITION_BUDGET: usize = 32 << 20;
thread_local! {
    static BYTE_WORK_LEFT: std::cell::Cell<usize> = const {
        std::cell::Cell::new(BYTE_COMPOSITION_BUDGET)
    };
}

fn with_byte_pair<R>(left: Bytes, right: Bytes, f: impl FnOnce(&[u8], &[u8]) -> R) -> R {
    with_bytes(left, |left| with_bytes(right, |right| {
        // Both immutable input values were already bounded to BLOB_LIMIT.
        let charge = (left.len() + right.len()).max(1);
        BYTE_WORK_LEFT.with(|fuel| {
            let remaining = fuel.get().checked_sub(charge)
                .unwrap_or_else(|| trap("byte operation work budget"));
            fuel.set(remaining);
        });
        f(left, right)
    }))
}

pub fn bytes_eq(left: Bytes, right: Bytes) -> bool {
    with_byte_pair(left, right, |left, right| left == right)
}

pub fn bytes_starts_with(value: Bytes, prefix: Bytes) -> bool {
    with_byte_pair(value, prefix, <[u8]>::starts_with)
}

pub fn bytes_ends_with(value: Bytes, suffix: Bytes) -> bool {
    with_byte_pair(value, suffix, <[u8]>::ends_with)
}

pub fn bytes_find(value: Bytes, pattern: Bytes) -> Option<i64> {
    with_byte_pair(value, pattern, |value, pattern| {
        first_byte_match(value, pattern).map(|offset| offset as i64)
    })
}

fn first_byte_match(value: &[u8], pattern: &[u8]) -> Option<usize> {
    match pattern.len() {
        0 => return Some(0),
        1 => return value.iter().position(|byte| *byte == pattern[0]),
        size if size > value.len() => return None,
        size if size == value.len() => return (value == pattern).then_some(0),
        _ => {}
    }
    // Longest matching prefix at each pattern offset. BLOB_LIMIT bounds
    // all entries to u32 and the entire temporary table to four MiB.
    let mut prefix = vec![0u32; pattern.len()];
    let mut matched = 0;
    for (i, &byte) in pattern.iter().enumerate().skip(1) {
        while matched != 0 && pattern[matched] != byte {
            matched = prefix[matched - 1] as usize;
        }
        if pattern[matched] == byte {
            matched += 1;
        }
        prefix[i] = matched as u32;
    }
    matched = 0;
    for (i, &byte) in value.iter().enumerate() {
        while matched != 0 && pattern[matched] != byte {
            matched = prefix[matched - 1] as usize;
        }
        if pattern[matched] == byte {
            matched += 1;
            if matched == pattern.len() {
                return Some(i + 1 - matched);
            }
        }
    }
    None
}

pub fn bytes_concat(left: Bytes, right: Bytes) -> Bytes {
    let copied = with_bytes(left, |left| {
        with_bytes(right, |right| {
            let len = left
                .len()
                .checked_add(right.len())
                .unwrap_or_else(|| trap("value exceeds 1 MiB"));
            bounded(len);
            let mut out = Vec::with_capacity(len);
            out.extend_from_slice(left);
            out.extend_from_slice(right);
            out
        })
    });
    make_bytes(copied)
}

fn nibble(digit: u8) -> Option<u8> {
    match digit {
        b'0'..=b'9' => Some(digit - b'0'),
        b'a'..=b'f' => Some(digit - b'a' + 10),
        b'A'..=b'F' => Some(digit - b'A' + 10),
        _ => None,
    }
}

pub fn bytes_from_hex(text: Text) -> Bytes {
    let bytes = with_text(text, |text| {
        if text.len() % 2 != 0 {
            trap("hex text must contain an even number of digits");
        }
        text.as_bytes()
            .chunks(2)
            .map(|pair| {
                let hi = nibble(pair[0]).unwrap_or_else(|| trap("invalid hex digit"));
                let lo = nibble(pair[1]).unwrap_or_else(|| trap("invalid hex digit"));
                hi << 4 | lo
            })
            .collect()
    });
    make_bytes(bytes)
}

pub fn bytes_to_hex(bytes: Bytes) -> Text {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let text = with_bytes(bytes, |bytes| {
        let len = bytes
            .len()
            .checked_mul(2)
            .unwrap_or_else(|| trap("value exceeds 1 MiB"));
        bounded(len);
        let mut out = String::with_capacity(len);
        for &byte in bytes {
            out.push(char::from(HEX[usize::from(byte >> 4)]));
            out.push(char::from(HEX[usize::from(byte & 15)]));
        }
        out
    });
    make_text(text)
}

pub fn bytes_from_utf8(text: Text) -> Bytes {
    make_bytes(with_text(text, |value| value.as_bytes().to_vec()))
}

pub fn bytes_is_utf8(value: Bytes) -> bool {
    with_bytes(value, |data| std::str::from_utf8(data).is_ok())
}

pub fn try_bytes_to_utf8(value: Bytes) -> Option<Text> {
    let text = with_bytes(value, |data| std::str::from_utf8(data).ok().map(str::to_owned))?;
    Some(make_text(text))
}

pub fn bytes_to_utf8(value: Bytes) -> Text {
    try_bytes_to_utf8(value).unwrap_or_else(|| trap("bytes are not valid UTF-8"))
}

pub fn try_code_point_to_text(value: i64) -> Option<Text> {
    let scalar = char::from_u32(u32::try_from(value).ok()?)?;
    Some(make_text(scalar.to_string()))
}

pub fn text_len(value: Text) -> i64 {
    with_text(value, |text| text.len() as i64)
}

pub fn text_scalar_count(value: Text) -> i64 {
    with_text(value, |text| text.chars().count() as i64)
}

pub fn try_text_char_at(value: Text, at: i64) -> Option<char> {
    let at = usize::try_from(at).ok()?;
    with_text(value, |text| {
        // A UTF-8 scalar occupies at least one byte.
        if at >= text.len() {
            return None;
        }
        text.chars().nth(at)
    })
}

pub(crate) fn text_scalar_at_raw(value: Text, at: i64) -> Option<i64> {
    try_text_char_at(value, at).map(|scalar| i64::from(u32::from(scalar)))
}

fn with_scalar_substring<R>(
    value: Text,
    start: i64,
    end: i64,
    copy: impl FnOnce(&str) -> R,
) -> Option<R> {
    let (start, end) = (usize::try_from(start).ok()?, usize::try_from(end).ok()?);
    if start > end {
        return None;
    }
    with_text(value, |text| {
        if end > text.len() {
            return None;
        }
        // One scan, and the final string length is an allowed empty boundary.
        let mut offsets = text
            .char_indices()
            .map(|(offset, _)| offset)
            .chain(std::iter::once(text.len()));
        let from = offsets.nth(start)?;
        let to = if start == end {
            from
        } else {
            offsets.nth(end - start - 1)?
        };
        text.get(from..to).map(copy)
    })
}

pub(crate) fn text_scalar_slice_raw(value: Text, start: i64, end: i64) -> Option<Vec<u8>> {
    with_scalar_substring(value, start, end, |text| text.as_bytes().to_vec())
}

pub fn try_text_scalar_slice(value: Text, start: i64, end: i64) -> Option<Text> {
    // Drop the arena's text borrow before saving a new value.
    with_scalar_substring(value, start, end, str::to_owned).map(make_text)
}

pub fn uint64_to_decimal_text(value: u64) -> Text {
    make_text(value.to_string())
}

pub fn try_decimal_text_to_uint64(value: Text) -> Option<u64> {
    with_text(value, |input| {
        let digits = input.as_bytes();
        if !(1..=20).contains(&digits.len()) || (digits.len() > 1 && digits[0] == b'0') {
            return None;
        }
        let mut result = 0u64;
        for &digit in digits {
            if !digit.is_ascii_digit() {
                return None;
            }
            result = result.checked_mul(10)?.checked_add(u64::from(digit - b'0'))?;
        }
        Some(result)
    })
}

fn canonical_wide_decimal(input: &str, signed: bool, max_digits: usize) -> bool {
    let (negative, digits) = match input.as_bytes().strip_prefix(b"-") {
        Some(remainder) if signed => (true, remainder),
        Some(_) => return false,
        None => (false, input.as_bytes()),
    };
    if digits.is_empty() || digits.len() > max_digits {
        return false;
    }
    if digits[0] == b'0' {
        return !negative && digits.len() == 1;
    }
    digits.iter().all(u8::is_ascii_digit)
}

macro_rules! wide_decimal_codec {
    ($format:ident, $parse:ident, $kind:ty, $signed:literal, $digits:literal) => {
        pub fn $format(value: $kind) -> Text {
            make_text(value.to_string())
        }

        pub fn $parse(value: Text) -> Option<$kind> {
            with_text(value, |input| {
                if !canonical_wide_decimal(input, $signed, $digits) {
                    return None;
                }
                input.parse::<$kind>().ok()
            })
        }
    };
}

wide_decimal_codec!(int128_to_decimal_text, try_decimal_text_to_int128, i128, true, 39);
wide_decimal_codec!(uint128_to_decimal_text, try_decimal_text_to_uint128, u128, false, 39);
wide_decimal_codec!(
    uint256_to_decimal_text,
    try_decimal_text_to_uint256,
    numeric::U256,
    false,
    78
);

pub fn int_to_decimal_text(value: i64) -> Text {
    make_text(value.to_string())
}

pub(crate) fn decimal_text_to_int_raw(value: Text) -> Option<i64> {
    with_text(value, |input| {
        // The largest permitted signed value in text occupies 20 bytes.
        // Check the whole grammar before invoking Rust's checked integer parser.
        if input.len() > 20 {
            return None;
        }
        if input == "0" {
            return Some(0);
        }
        let digits = input.strip_prefix('-').unwrap_or(input).as_bytes();
        let [first, rest @ ..] = digits else {
            return None;
        };
        if digits.len() > 19
            || !(b'1'..=b'9').contains(first)
            || !rest.iter().all(u8::is_ascii_digit)
        {
            return None;
        }
        input.parse::<i64>().ok()
    })
}

const TEXT_COMPOSITION_BUDGET: usize = 32 << 20;
thread_local! {
    static TEXT_WORK_LEFT: std::cell::Cell<usize> = const {
        std::cell::Cell::new(TEXT_COMPOSITION_BUDGET)
    };
}

fn text_pair_charge(left: &str, right: &str) -> usize {
    let both = left.len().checked_add(right.len())
        .unwrap_or_else(|| trap("text operation size overflow"));
    TEXT_WORK_LEFT.with(|fuel| {
        let remaining = fuel.get().checked_sub(both.max(1))
            .unwrap_or_else(|| trap("text operation byte budget"));
        fuel.set(remaining);
    });
    both
}

pub fn text_concat(left: Text, right: Text) -> Text {
    let data = with_text(left, |left| with_text(right, |right| {
        let len = text_pair_charge(left, right);
        bounded(len);
        let mut data = String::with_capacity(len);
        data.push_str(left);
        data.push_str(right);
        data
    }));
    make_text(data)
}

pub fn text_find(value: Text, pattern: Text) -> Option<i64> {
    with_text(value, |value| with_text(pattern, |pattern| {
        text_pair_charge(value, pattern);
        let byte = value.find(pattern)?;
        Some(value[..byte].chars().count() as i64)
    }))
}

pub fn text_starts_with(value: Text, prefix: Text) -> bool {
    with_text(value, |value| with_text(prefix, |prefix| {
        text_pair_charge(value, prefix);
        value.starts_with(prefix)
    }))
}

pub fn text_ends_with(value: Text, suffix: Text) -> bool {
    with_text(value, |value| with_text(suffix, |suffix| {
        text_pair_charge(value, suffix);
        value.ends_with(suffix)
    }))
}

pub fn text_eq(left: Text, right: Text) -> bool {
    with_text(left, |left| with_text(right, |right| left == right))
}

const PORTABLE_PATH_BYTES: usize = 256;
const PORTABLE_PATH_PARTS: usize = 8;

pub(crate) fn portable_key_component(key: &str) -> bool {
    let edge = |b: u8| b.is_ascii_lowercase() || b.is_ascii_digit();
    let bytes = key.as_bytes();
    if bytes.is_empty()
        || bytes.len() > 64
        || !edge(bytes[0])
        || !edge(bytes[bytes.len() - 1])
        || key.contains("..")
        || !bytes
            .iter()
            .all(|&b| edge(b) || matches!(b, b'_' | b'-' | b'.'))
    {
        return false;
    }
    let stem = key.split('.').next().unwrap_or("");
    !matches!(stem, "con" | "prn" | "aux" | "nul")
        && !(stem.len() == 4
            && (stem.starts_with("com") || stem.starts_with("lpt"))
            && stem.as_bytes()[3].is_ascii_digit())
}

fn portable_path_parts(value: &str) -> Option<usize> {
    let mut count = 0;
    for component in value.split('/') {
        count += 1;
        if count > PORTABLE_PATH_PARTS || !portable_key_component(component) {
            return None;
        }
    }
    Some(count)
}

pub fn portable_path_valid(value: Text) -> bool {
    with_text(value, |value| {
        if value.len() > PORTABLE_PATH_BYTES {
            return false;
        }
        text_pair_charge(value, "");
        portable_path_parts(value).is_some()
    })
}

pub fn try_portable_path_join(left: Text, right: Text) -> Option<Text> {
    let joined = with_text(left, |left| {
        with_text(right, |right| {
            let bytes = left.len().checked_add(right.len())?.checked_add(1)?;
            if bytes > PORTABLE_PATH_BYTES {
                return None;
            }
            text_pair_charge(left, right);
            if portable_path_parts(left)? + portable_path_parts(right)? > PORTABLE_PATH_PARTS {
                return None;
            }
            let mut output = String::with_capacity(bytes);
            output.push_str(left);
            output.push('/');
            output.push_str(right);
            Some(output)
        })
    })?;
    Some(make_text(joined))
}

fn portable_path_extract(value: Text, parent: bool) -> Option<Text> {
    let selected = with_text(value, |value| {
        if value.len() > PORTABLE_PATH_BYTES {
            return None;
        }
        text_pair_charge(value, "");
        portable_path_parts(value)?;
        match value.rsplit_once('/') {
            Some((head, tail)) => Some(if parent { head } else { tail }),
            None if parent => None,
            None => Some(value),
        }
        .map(str::to_owned)
    })?;
    Some(make_text(selected))
}

pub fn try_portable_path_parent(value: Text) -> Option<Text> {
    portable_path_extract(value, true)
}

pub fn try_portable_path_leaf(value: Text) -> Option<Text> {
    portable_path_extract(value, false)
}

pub fn print_text(value: Text) -> i64 {
    let result = with_text(value, |value| {
        let stdout = stdio::stdout();
        let mut lock = stdout.lock();
        writeln!(lock, "{value}")
    });
    if result.is_err() {
        trap("could not write stdout");
    }
    0
}

fn json_charge(value: &Value, depth: usize) -> Result<usize, &'static str> {
    if depth >= JSON_DEPTH_LIMIT {
        return Err("JSON nesting limit");
    }
    let payload = match value {
        Value::String(s) => s.capacity(),
        Value::Array(values) => values.iter().try_fold(
            values.capacity().saturating_mul(64),
            |sum, value| -> Result<_, &'static str> {
                Ok(sum.saturating_add(json_charge(value, depth + 1)?))
            },
        )?,
        Value::Object(object) => object.iter().try_fold(0_usize, |sum, (key, value)| -> Result<_, &'static str> {
            Ok(sum.saturating_add(128)
                .saturating_add(key.capacity())
                .saturating_add(json_charge(value, depth + 1)?))
        })?,
        _ => 0,
    };
    let charge = payload.saturating_add(64);
    if charge > BLOB_LIMIT {
        return Err("value exceeds 1 MiB");
    }
    Ok(charge)
}

fn make_json(value: Value) -> Json {
    let charge = json_charge(&value, 0).unwrap_or_else(|message| trap(message));
    Json(save(Item::Json(value), charge))
}

fn with_json<R>(handle: Json, f: impl FnOnce(&Value) -> R) -> R {
    ARENA.with(|arena| {
        let arena = arena.borrow();
        match arena.items.get(handle.0) {
            Some(Item::Json(value)) => f(value),
            _ => trap("invalid JSON handle"),
        }
    })
}

pub fn json_object() -> Json {
    make_json(Value::Object(Map::new()))
}

fn set_field(handle: Json, name: Text, value: Value) -> Json {
    let key = read_text(name);
    let mut object = with_json(handle, |json| {
        json.as_object()
            .unwrap_or_else(|| trap("JSON value is not an object"))
            .clone()
    });
    object.insert(key, value);
    make_json(Value::Object(object))
}

pub fn json_set_int(handle: Json, name: Text, value: i64) -> Json {
    set_field(handle, name, Value::from(value))
}

pub fn json_set_text(handle: Json, name: Text, value: Text) -> Json {
    set_field(handle, name, Value::String(read_text(value)))
}

fn with_field<R>(handle: Json, key: Text, f: impl FnOnce(&Value) -> R) -> R {
    with_text(key, |key| {
        with_json(handle, |value| {
            let object = value
                .as_object()
                .unwrap_or_else(|| trap("JSON value is not an object"));
            f(object
                .get(key)
                .unwrap_or_else(|| trap("missing JSON field")))
        })
    })
}

pub fn json_get_int(handle: Json, key: Text) -> i64 {
    with_field(handle, key, |field| {
        field
            .as_i64()
            .unwrap_or_else(|| trap("JSON field is not an int64"))
    })
}

pub fn json_get_text(handle: Json, key: Text) -> Text {
    let value = with_field(handle, key, |field| {
        field
            .as_str()
            .unwrap_or_else(|| trap("JSON field is not text"))
            .to_owned()
    });
    make_text(value)
}

pub fn try_json_get_int(handle: Json, key: Text) -> Option<i64> {
    with_text(key, |key| with_json(handle, |value| {
        value.as_object()?.get(key)?.as_i64()
    }))
}

pub fn try_json_get_text(handle: Json, key: Text) -> Option<Text> {
    let text = with_text(key, |key| with_json(handle, |value| {
        Some(value.as_object()?.get(key)?.as_str()?.to_owned())
    }));
    text.map(make_text)
}

struct BoundedWriter(Vec<u8>);

impl Write for BoundedWriter {
    fn write(&mut self, data: &[u8]) -> stdio::Result<usize> {
        if self.0.len().saturating_add(data.len()) > BLOB_LIMIT {
            return Err(stdio::Error::other("JSON text exceeds 1 MiB"));
        }
        self.0.extend_from_slice(data);
        Ok(data.len())
    }

    fn flush(&mut self) -> stdio::Result<()> {
        Ok(())
    }
}

pub fn json_encode(handle: Json) -> Text {
    let mut out = BoundedWriter(Vec::new());
    with_json(handle, |value| {
        serde_json::to_writer(&mut out, value)
            .unwrap_or_else(|_| trap("could not encode JSON within runtime limits"));
    });
    make_text(String::from_utf8(out.0).unwrap_or_else(|_| trap("invalid JSON encoding")))
}

// Use serde's JSON parser for the grammar, escapes and numbers. Charge values as
// they are parsed: a short JSON array of scalars can otherwise allocate a much
// larger temporary Value before its arena charge is checked. An object key
// denotes exactly one field, including after unescaping (no last-key-wins).
mod decoding {
    use super::{Map, Value, BLOB_LIMIT, JSON_DEPTH_LIMIT};
    use serde::de::{self, DeserializeSeed, Deserializer, MapAccess, SeqAccess, Visitor};
    use std::{cell::Cell, fmt};

    #[derive(Copy, Clone)]
    struct Seed<'a> {
        left: &'a Cell<usize>,
        depth: usize,
    }

    impl Seed<'_> {
        fn take<E: de::Error>(&self, amount: usize) -> Result<(), E> {
            let next = self
                .left
                .get()
                .checked_sub(amount)
                .ok_or_else(|| E::custom("JSON value budget exceeded"))?;
            self.left.set(next);
            Ok(())
        }
        fn child(self) -> Self {
            Self {
                depth: self.depth + 1,
                ..self
            }
        }
    }

    impl<'de> DeserializeSeed<'de> for Seed<'_> {
        type Value = Value;
        fn deserialize<D: Deserializer<'de>>(self, deserializer: D) -> Result<Value, D::Error> {
            if self.depth >= JSON_DEPTH_LIMIT {
                return Err(de::Error::custom("JSON nesting limit"));
            }
            self.take(64)?;
            deserializer.deserialize_any(self)
        }
    }

    impl<'de> Visitor<'de> for Seed<'_> {
        type Value = Value;
        fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
            f.write_str("a bounded JSON value with unique object keys")
        }
        fn visit_bool<E: de::Error>(self, v: bool) -> Result<Value, E> {
            Ok(v.into())
        }
        fn visit_i64<E: de::Error>(self, v: i64) -> Result<Value, E> {
            Ok(v.into())
        }
        fn visit_u64<E: de::Error>(self, v: u64) -> Result<Value, E> {
            Ok(v.into())
        }
        fn visit_f64<E: de::Error>(self, v: f64) -> Result<Value, E> {
            serde_json::Number::from_f64(v)
                .map(Value::Number)
                .ok_or_else(|| E::custom("non-finite JSON number"))
        }
        fn visit_unit<E: de::Error>(self) -> Result<Value, E> {
            Ok(Value::Null)
        }
        fn visit_str<E: de::Error>(self, v: &str) -> Result<Value, E> {
            self.take(v.len())?;
            Ok(Value::String(v.to_owned()))
        }
        fn visit_string<E: de::Error>(self, v: String) -> Result<Value, E> {
            self.take(v.len())?;
            Ok(Value::String(v))
        }
        fn visit_seq<A: SeqAccess<'de>>(self, mut a: A) -> Result<Value, A::Error> {
            let mut out = Vec::new();
            while let Some(value) = a.next_element_seed(self.child())? {
                self.take(64)?;
                out.push(value);
            }
            Ok(Value::Array(out))
        }
        fn visit_map<A: MapAccess<'de>>(self, mut a: A) -> Result<Value, A::Error> {
            let mut out = Map::new();
            while let Some(key) = a.next_key::<String>()? {
                self.take(128)?;
                self.take(key.len())?;
                if out.contains_key(&key) {
                    return Err(de::Error::custom("duplicate JSON object key"));
                }
                let value = a.next_value_seed(self.child())?;
                out.insert(key, value);
            }
            Ok(Value::Object(out))
        }
    }

    pub(super) fn parse(text: &str) -> Result<Value, serde_json::Error> {
        let left = Cell::new(BLOB_LIMIT);
        let mut deserializer = serde_json::Deserializer::from_str(text);
        let value = Seed {
            left: &left,
            depth: 0,
        }
        .deserialize(&mut deserializer)?;
        deserializer.end()?;
        Ok(value)
    }
}

pub fn json_decode(value: Text) -> Json {
    let parsed = with_text(value, |data| {
        decoding::parse(data)
            .unwrap_or_else(|_| trap("invalid JSON, duplicate key, or decoding limit"))
    });
    make_json(parsed)
}

const RECOVERABLE_JSON_BUDGET: usize = 16 * BLOB_LIMIT;
thread_local! {
    static JSON_WORK_LEFT: std::cell::Cell<usize> = const {
        std::cell::Cell::new(RECOVERABLE_JSON_BUDGET)
    };
}

pub fn try_json_decode(value: Text) -> Option<Json> {
    let parsed = with_text(value, |data| {
        JSON_WORK_LEFT.with(|left| {
            let remain = left.get().checked_sub(data.len().max(1))
                .unwrap_or_else(|| trap("recoverable JSON byte budget"));
            left.set(remain);
        });
        decoding::parse(data).ok()
    })?;
    let charge = json_charge(&parsed, 0).ok()?;
    Some(Json(save(Item::Json(parsed), charge)))
}

pub fn sha256(value: Bytes) -> Bytes {
    let hashed = with_bytes(value, |value| Sha256::digest(value).to_vec());
    make_bytes(hashed)
}

pub fn ed25519_verify(public_key: Bytes, message: Bytes, signature: Bytes) -> bool {
    with_bytes(public_key, |public_key| {
        with_bytes(signature, |signature| {
            let Ok(key_bytes) = <&[u8; 32]>::try_from(public_key) else {
                return false;
            };
            let Ok(key) = VerifyingKey::from_bytes(key_bytes) else {
                return false;
            };
            let Ok(signature) = Signature::from_slice(signature) else {
                return false;
            };
            with_bytes(message, |message| {
                key.verify_strict(message, &signature).is_ok()
            })
        })
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::process::Command;

    #[test]
    fn raw_byte_search_matches_naive_oracle_and_near_limit_prefixes() {
        fn words(up_to: u32) -> Vec<Vec<u8>> {
            (0..=up_to).flat_map(|len| (0..3usize.pow(len)).map(move |mut n| {
                (0..len).map(|_| {
                    let byte = [0, 0x80, 0xff][n % 3];
                    n /= 3;
                    byte
                }).collect()
            })).collect()
        }
        let patterns = words(4);
        for value in words(5) {
            for pattern in &patterns {
                let naive = if pattern.is_empty() {
                    Some(0)
                } else {
                    value.windows(pattern.len()).position(|window| window == pattern)
                };
                assert_eq!(first_byte_match(&value, pattern), naive, "{value:?}, {pattern:?}");
            }
        }

        let mut value = vec![0x80; BLOB_LIMIT];
        let mut pattern = vec![0x80; BLOB_LIMIT / 2];
        pattern[BLOB_LIMIT / 2 - 1] = 0xfe;
        assert_eq!(first_byte_match(&value, &pattern), None);
        value[BLOB_LIMIT - 1] = 0xfe;
        assert_eq!(first_byte_match(&value, &pattern), Some(BLOB_LIMIT / 2));
    }

    #[test]
    fn raw_byte_helpers_spend_budget_without_allocating_arena_values() {
        let empty = make_bytes(Vec::new());
        let binary = make_bytes(vec![0xff, 0, 0xff, 0, 0xfe]);
        let needle = make_bytes(vec![0xff, 0]);
        let suffix = make_bytes(vec![0xff, 0, 0xfe]);
        let absent = make_bytes(vec![0xfe, 0x80]);
        let before = BYTE_WORK_LEFT.with(std::cell::Cell::get);
        let arena_before = ARENA.with(|arena| {
            let arena = arena.borrow();
            (arena.items.len(), arena.charge)
        });
        assert!(bytes_eq(binary, binary));
        assert!(!bytes_eq(binary, suffix));
        assert!(bytes_starts_with(binary, needle));
        assert!(bytes_ends_with(binary, suffix));
        assert_eq!(bytes_find(binary, needle), Some(0));
        assert_eq!(bytes_find(binary, suffix), Some(2));
        assert_eq!(bytes_find(binary, absent), None);
        assert_eq!(bytes_find(empty, empty), Some(0));
        assert_eq!(BYTE_WORK_LEFT.with(std::cell::Cell::get), before - 56);
        assert_eq!(ARENA.with(|arena| {
            let arena = arena.borrow();
            (arena.items.len(), arena.charge)
        }), arena_before);
    }

    #[test]
    fn portable_path_boundaries_exact_text_and_no_allocation_on_error() {
        let sizes = [
            "x".repeat(64),
            "y".repeat(64),
            "z".repeat(64),
            "q".repeat(61),
        ];
        let exact = sizes.join("/");
        assert_eq!(exact.len(), PORTABLE_PATH_BYTES);
        assert!(portable_path_valid(text_literal(&exact)));
        assert!(!portable_path_valid(text_literal(&(exact + "q"))));
        let base = text_literal("a/b/c/d/e/f/g");
        let leaf = text_literal("data-01.log");
        let full = try_portable_path_join(base, leaf).unwrap();
        assert_eq!(read_text(full), "a/b/c/d/e/f/g/data-01.log");
        assert_eq!(
            read_text(try_portable_path_parent(full).unwrap()),
            "a/b/c/d/e/f/g"
        );
        assert_eq!(
            read_text(try_portable_path_leaf(full).unwrap()),
            "data-01.log"
        );
        assert_eq!(
            read_text(try_portable_path_leaf(leaf).unwrap()),
            "data-01.log"
        );
        assert_eq!(try_portable_path_parent(leaf), None);
        assert_eq!(try_portable_path_join(full, leaf), None);

        let invalid = [
            "",
            "a//b",
            "a/",
            "/a",
            "a/../b",
            "a/./b",
            "a/aux.txt",
            "a/COM1",
            "c:/a",
            "a\\b",
            "a/lpt0",
            "é",
            "a/_b",
            "a/b.",
            "a/a..b",
            "a/b/c/d/e/f/g/h/i",
        ]
        .map(text_literal);
        let before = ARENA.with(|arena| arena.borrow().items.len());
        for value in invalid {
            assert!(!portable_path_valid(value));
            assert_eq!(try_portable_path_join(base, value), None);
            assert_eq!(try_portable_path_parent(value), None);
            assert_eq!(try_portable_path_leaf(value), None);
        }
        assert_eq!(ARENA.with(|arena| arena.borrow().items.len()), before);
        assert!(portable_key_component("data-01.log"));
        assert!(!portable_key_component("dir/data-01.log"));
    }

    #[test]
    fn unicode_conversions_preserve_scalars_and_allocate_only_on_success() {
        let arena = || ARENA.with(|cell| {
            let arena = cell.borrow();
            (arena.items.len(), arena.charge)
        });
        let invalid = [[0x80].as_slice(), &[0xc0, 0x80], &[0xed, 0xa0, 0x80],
                       &[0xf0, 0x9f], &[0xf4, 0x90, 0x80, 0x80]]
            .map(|data| make_bytes(data.to_vec()));
        let initial = arena();
        for _ in 0..5_000 {
            for data in invalid {
                assert_eq!(try_bytes_to_utf8(data), None);
            }
            for value in [i64::MIN, -1, 0xd800, 0xdfff, 0x110000, 1 << 32, i64::MAX] {
                assert_eq!(try_code_point_to_text(value), None);
            }
        }
        assert_eq!(arena(), initial);

        for text in ["", "\0", "\u{feff}", "caf\u{e9}", "e\u{301}", "\u{10ffff}", "🦀"] {
            let data = make_bytes(text.as_bytes().to_vec());
            let before = arena();
            let decoded = try_bytes_to_utf8(data).unwrap();
            assert_eq!(arena(), (before.0 + 1, before.1 + 64 + text.len()));
            assert_eq!(read_text(decoded), text);
            assert_eq!(read_text(bytes_to_utf8(data)), text);
        }
        for (value, wanted) in [(0, "\0"), (0x7f, "\u{7f}"), (0x80, "\u{80}"),
                                (0x800, "\u{800}"), (0xd7ff, "\u{d7ff}"),
                                (0xe000, "\u{e000}"), (0x1f980, "🦀"),
                                (0x10ffff, "\u{10ffff}")] {
            let text = try_code_point_to_text(value).unwrap();
            assert_eq!(read_text(text), wanted);
            assert_eq!(text_scalar_at_raw(text, 0), Some(value));
            assert_eq!(text_scalar_at_raw(text, 1), None);
        }
    }

    #[test]
    fn typed_scalar_views_preserve_exact_bytes_and_charge_only_new_text() {
        let limits = || {
            ARENA.with(|cell| {
                let arena = cell.borrow();
                (arena.items.len(), arena.charge)
            })
        };
        let sample = "A\u{301}🦀\0\u{10ffff}";
        let value = text_literal(sample);
        let empty = text_literal("");
        let original = limits();
        let scalars: Vec<char> = sample.chars().collect();
        for (index, scalar) in scalars.iter().copied().enumerate() {
            assert_eq!(try_text_char_at(value, index as i64), Some(scalar));
            assert_eq!(text_scalar_at_raw(value, index as i64), Some(i64::from(u32::from(scalar))));
        }
        for _ in 0..5_000 {
            for at in [i64::MIN, -1, 5, 6, i64::MAX] {
                assert_eq!(try_text_char_at(value, at), None);
            }
            for (lower, upper) in [(-1, 0), (1, -1), (2, 1), (0, 6), (6, 6), (0, i64::MAX)] {
                assert_eq!(try_text_scalar_slice(value, lower, upper), None);
            }
            assert_eq!(try_text_char_at(empty, 0), None);
            assert_eq!(try_text_scalar_slice(empty, 0, 1), None);
        }
        assert_eq!(limits(), original);

        for lower in 0..=scalars.len() {
            for upper in lower..=scalars.len() {
                let expected: String = scalars[lower..upper].iter().collect();
                let before = limits();
                let slice = try_text_scalar_slice(value, lower as i64, upper as i64).unwrap();
                assert_eq!(limits(), (before.0 + 1, before.1 + 64 + expected.len()));
                assert_eq!(read_text(slice), expected);
                assert_eq!(text_scalar_slice_raw(value, lower as i64, upper as i64).unwrap(),
                           expected.into_bytes());
            }
        }
        assert_eq!(read_text(try_text_scalar_slice(empty, 0, 0).unwrap()), "");
        assert_eq!(read_text(value), sample);
    }

    #[test]
    fn wide_decimal_codec_checks_full_range_without_allocating_on_parse() {
        let arena = || ARENA.with(|cell| {
            let arena = cell.borrow();
            (arena.items.len(), arena.charge)
        });
        let signed: [(i128, &str); 4] = [
            (i128::MIN, "-170141183460469231731687303715884105728"),
            (-1, "-1"), (0, "0"),
            (i128::MAX, "170141183460469231731687303715884105727"),
        ];
        for (value, wanted) in signed {
            let text = text_literal(wanted);
            let before = arena();
            assert_eq!(try_decimal_text_to_int128(text), Some(value));
            assert_eq!(arena(), before);
            assert_eq!(read_text(int128_to_decimal_text(value)), wanted);
        }
        let max128 = "340282366920938463463374607431768211455";
        let max256 = "115792089237316195423570985008687907853269984665640564039457584007913129639935";
        let n128 = text_literal(max128);
        let n256 = text_literal(max256);
        let before = arena();
        assert_eq!(try_decimal_text_to_uint128(n128), Some(u128::MAX));
        assert_eq!(try_decimal_text_to_uint256(n256), Some(numeric::U256::MAX));
        assert_eq!(arena(), before);
        assert_eq!(read_text(uint128_to_decimal_text(u128::MAX)), max128);
        assert_eq!(read_text(uint256_to_decimal_text(numeric::U256::MAX)), max256);

        let invalid = ["", "00", "-0", "+1", " 1", "1\n", "0x1", "1e2", "1_2",
                       "１", "\0", "-", "−1", "1.2"].map(text_literal);
        let above128 = text_literal("340282366920938463463374607431768211456");
        let above256 = text_literal("115792089237316195423570985008687907853269984665640564039457584007913129639936");
        let overflow_signed = [
            "-170141183460469231731687303715884105729",
            "170141183460469231731687303715884105728",
        ].map(text_literal);
        let before = arena();
        for _ in 0..5_000 {
            for text in invalid {
                assert_eq!(try_decimal_text_to_int128(text), None);
                assert_eq!(try_decimal_text_to_uint128(text), None);
                assert_eq!(try_decimal_text_to_uint256(text), None);
            }
            assert_eq!(try_decimal_text_to_uint128(above128), None);
            assert_eq!(try_decimal_text_to_uint256(above256), None);
            for text in overflow_signed {
                assert_eq!(try_decimal_text_to_int128(text), None);
            }
        }
        assert_eq!(arena(), before);
    }

    #[test]
    fn canonical_unsigned_leb128_accepts_only_short_complete_values() {
        let known: &[(&[u8], u64)] = &[
            (&[0], 0),
            (&[0x7f], 127),
            (&[0x80, 1], 128),
            (&[0xff, 0x7f], 16_383),
            (&[0x80, 0x80, 1], 16_384),
            (&[0xe5, 0x8e, 0x26], 624_485),
            (
                &[0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 1],
                u64::MAX,
            ),
        ];
        for &(bytes, value) in known {
            assert_eq!(read_bytes(u64_to_uleb128(value)), bytes);
            assert_eq!(
                try_u64_from_uleb128(make_bytes(bytes.to_vec())),
                Some(value)
            );
        }
        for bytes in [
            vec![],
            vec![0x80],
            vec![0x80, 0],
            vec![0, 0],
            vec![0xff; 10],
            [vec![0xff; 9], vec![2]].concat(),
            [vec![0x80; 10], vec![1]].concat(),
        ] {
            assert_eq!(try_u64_from_uleb128(make_bytes(bytes)), None);
        }
        let mut value = u64::MAX;
        for _ in 0..128 {
            assert_eq!(try_u64_from_uleb128(u64_to_uleb128(value)), Some(value));
            value = value.wrapping_mul(1_000_003).wrapping_add(17);
        }
    }

    #[test]
    fn unsigned_decimal_encoding_preserves_maximum_and_has_one_canonical_spelling() {
        let mut value = u64::MAX;
        for _ in 0..256 {
            let from_model = value.to_string();
            assert_eq!(try_decimal_text_to_uint64(text_literal(&from_model)), Some(value));
            assert_eq!(read_text(uint64_to_decimal_text(value)), from_model);
            value = value.wrapping_mul(1_000_003).wrapping_add(17);
        }
        for (text, value) in [("0", 0), ("9223372036854775808", 1u64 << 63),
                              ("18446744073709551615", u64::MAX)] {
            assert_eq!(try_decimal_text_to_uint64(text_literal(text)), Some(value));
        }
        for invalid in ["", "+1", "-0", "00", "01", " 1", "1 ", "1\n", "1_2", "0x2",
                        "١", "18446744073709551616", "999999999999999999999"] {
            assert_eq!(try_decimal_text_to_uint64(text_literal(invalid)), None);
        }
        let oversized = text_literal(&"1".repeat(BLOB_LIMIT));
        assert_eq!(try_decimal_text_to_uint64(oversized), None);
    }

    #[test]
    fn exact_endian_byte_codecs() {
        for (number, big, little) in [
            (0, [0; 8], [0; 8]),
            (u64::MAX, [255; 8], [255; 8]),
            (0xfedcba9876543210, [254, 220, 186, 152, 118, 84, 50, 16],
                               [16, 50, 84, 118, 152, 186, 220, 254]),
        ] {
            assert_eq!(read_bytes(u64_to_be(number)), big);
            assert_eq!(read_bytes(u64_to_le(number)), little);
            assert_eq!(try_u64_from_be(make_bytes(big.to_vec())), Some(number));
            assert_eq!(try_u64_from_le(make_bytes(little.to_vec())), Some(number));
        }
        let signed = i64_to_le(i64::MIN);
        assert_eq!(read_bytes_exact_8(signed), Some([0, 0, 0, 0, 0, 0, 0, 128]));
        for length in [0, 1, 7, 9, 16, BLOB_LIMIT] {
            let input = make_bytes(vec![255; length]);
            assert_eq!(try_u64_from_be(input), None);
            assert_eq!(try_u64_from_le(input), None);
        }
    }

    #[test]
    fn bytes_utf8_and_slice() {
        let greeting = text_literal("é!");
        assert_eq!(text_len(greeting), 3);
        let bytes = bytes_from_utf8(greeting);
        assert_eq!(bytes_len(bytes), 3);
        assert_eq!(bytes_get(bytes, 2), 33);
        let removed = bytes_slice(bytes, 0, 2);
        let joined = bytes_concat(removed, bytes_from_hex(text_literal("21")));
        assert!(text_eq(bytes_to_utf8(joined), greeting));
        assert_eq!(
            read_text(bytes_to_hex(bytes_from_hex(text_literal("AaFf")))),
            "aaff"
        );
    }

    #[test]
    fn recoverable_json_leaves_parse_errors_and_absent_values_out_of_the_arena() {
        let missing = text_literal("missing");
        let text = text_literal(r#"{"n":42,"s":"yes","float":42.0,"big":9223372036854775808}"#);
        let object = try_json_decode(text).unwrap();
        let number = text_literal("n");
        let word = text_literal("s");
        let float = text_literal("float");
        let big = text_literal("big");
        let duplicate = text_literal(r#"{"a":1,"\u0061":2}"#);
        let tail = text_literal("{} []");
        let too_deep = make_text(format!("{}0{}", "[".repeat(64), "]".repeat(64)));
        let null = try_json_decode(text_literal("null")).unwrap();
        let initial_handles = ARENA.with(|arena| arena.borrow().items.len());
        for _ in 0..96 {
            assert!(try_json_decode(duplicate).is_none());
            assert!(try_json_decode(tail).is_none());
            assert!(try_json_decode(too_deep).is_none());
            assert_eq!(try_json_get_int(object, number), Some(42));
            assert_eq!(try_json_get_int(object, float), None);
            assert_eq!(try_json_get_int(object, big), None);
            assert_eq!(try_json_get_int(null, number), None);
            assert!(try_json_get_text(object, missing).is_none());
            assert!(try_json_get_text(object, number).is_none());
        }
        assert_eq!(ARENA.with(|arena| arena.borrow().items.len()), initial_handles);
        assert_eq!(read_text(try_json_get_text(object, word).unwrap()), "yes");
    }

    #[test]
    fn json_roundtrip_and_persistent_objects() {
        let key = text_literal("items");
        let text_key = text_literal("label");
        let first = json_set_int(json_object(), key, 42);
        let changed = json_set_int(first, key, -7);
        let row = json_set_text(changed, text_key, text_literal("пример"));
        let encoded = json_encode(row);
        let decoded = json_decode(encoded);
        assert_eq!(json_get_int(decoded, key), -7);
        assert_eq!(read_text(json_get_text(decoded, text_key)), "пример");
        assert_eq!(json_get_int(first, key), 42);
        assert_eq!(
            read_text(json_encode(json_decode(text_literal("[1,true,null]")))),
            "[1,true,null]"
        );
    }

    #[test]
    fn json_parser_bounds_and_unique_keys() {
        assert_eq!(
            decoding::parse("[-1,2.5,null,true,7]")
                .unwrap()
                .as_array()
                .unwrap()
                .len(),
            5
        );
        assert!(decoding::parse(r#"{"nice":1,"\u006eice":2}"#)
            .unwrap_err()
            .to_string()
            .contains("duplicate"));
        assert!(decoding::parse("{}{}").is_err());
        let depth_ok = format!(
            "{}0{}",
            "[".repeat(JSON_DEPTH_LIMIT - 1),
            "]".repeat(JSON_DEPTH_LIMIT - 1)
        );
        assert!(decoding::parse(&depth_ok).is_ok());
        assert!(decoding::parse(&format!("[{depth_ok}]")).is_err());
        let dense = format!("[{}0]", "0,".repeat(BLOB_LIMIT / 128));
        assert!(decoding::parse(&dense)
            .unwrap_err()
            .to_string()
            .contains("budget"));
    }

    #[test]
    fn json_text_and_int_negative_boundary_vectors() {
        // A valid JSON number is not necessarily a signed integer field.
        for value in ["9223372036854775808", "-9223372036854775809", "1.25", "1e2"] {
            assert_eq!(decoding::parse(value).unwrap().as_i64(), None, "{value}");
        }
        for invalid in [r#""\uDBFF""#, r#""\uDFFF""#, "01", "1.", "[1,]", "false 0"] {
            assert!(decoding::parse(invalid).is_err(), "{invalid}");
        }
    }

    #[test]
    fn sha256_known_abc() {
        let abc = bytes_from_utf8(text_literal("abc"));
        assert_eq!(
            read_text(bytes_to_hex(sha256(abc))),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn ed25519_rfc8032_test_1() {
        // RFC 8032 §7.1, TEST 1 (empty message), no private-key operations.
        let public = bytes_from_hex(text_literal(
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        ));
        let signature = bytes_from_hex(text_literal(concat!(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155",
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        )));
        assert!(ed25519_verify(public, make_bytes(Vec::new()), signature));
        assert!(!ed25519_verify(public, make_bytes(vec![1]), signature));
        assert!(!ed25519_verify(
            public,
            make_bytes(Vec::new()),
            make_bytes(vec![1])
        ));
    }

    #[test]
    fn trap_case_entry() {
        match std::env::var("DUR_CORE_TRAP_CASE").as_deref() {
            Ok("utf8") => {
                bytes_to_utf8(make_bytes(vec![0xff]));
            }
            Ok("json") => {
                json_decode(text_literal("{broken"));
            }
            Ok("missing") => {
                json_get_int(json_object(), text_literal("absent"));
            }
            Ok("wrong-type") => {
                json_get_int(
                    json_set_text(json_object(), text_literal("x"), text_literal("1")),
                    text_literal("x"),
                );
            }
            Ok("slice") => {
                bytes_slice(make_bytes(vec![0]), 1, 0);
            }
            Ok("limit") => {
                make_bytes(vec![0; BLOB_LIMIT + 1]);
            }
            Ok("arena-limit") => {
                for _ in 0..16 {
                    make_bytes(vec![0; BLOB_LIMIT]);
                }
            }
            Ok("recoverable-json-budget") => {
                let text = make_text(" ".repeat(BLOB_LIMIT));
                for _ in 0..(RECOVERABLE_JSON_BUDGET / BLOB_LIMIT) {
                    assert!(try_json_decode(text).is_none());
                }
                let _ = try_json_decode(text);
            }
            Ok("handle-limit") => {
                for _ in 0..=HANDLE_LIMIT {
                    make_bytes(Vec::new());
                }
            }
            _ => return,
        }
        panic!("test case should exit with trap");
    }

    #[test]
    fn invalid_inputs_have_runtime_exit_one() {
        let exe = std::env::current_exe().unwrap();
        for (case, expected) in [
            ("utf8", "valid UTF-8"),
            ("json", "invalid JSON"),
            ("missing", "missing JSON field"),
            ("wrong-type", "not an int64"),
            ("slice", "slice out of bounds"),
            ("limit", "exceeds 1 MiB"),
            ("handle-limit", "runtime arena limit"),
            ("recoverable-json-budget", "recoverable JSON byte budget"),
            ("arena-limit", "runtime arena limit"),
        ] {
            let out = Command::new(&exe)
                .arg("trap_case_entry")
                .env("DUR_CORE_TRAP_CASE", case)
                .output()
                .unwrap();
            assert_eq!(out.status.code(), Some(1), "{case}: {out:?}");
            let err = String::from_utf8_lossy(&out.stderr);
            assert!(
                err.contains("DUR runtime error") && err.contains(expected),
                "{case}: {err}"
            );
        }
    }
}

#[cfg(test)]
mod text_composition_tests {
    use super::*;

    #[test]
    fn exact_scalar_search_preserves_normalization_and_matches_empty_pattern() {
        let left = text_literal("A🦀");
        let text = text_concat(left, text_literal("e\u{301}"));
        assert_eq!(read_text(left), "A🦀");
        assert_eq!(text_find(text, text_literal("e\u{301}")), Some(2));
        assert_eq!(text_find(text, text_literal("é")), None);
        assert_eq!(text_find(text, text_literal("")), Some(0));
        assert!(text_starts_with(text, text_literal("A🦀")));
        assert!(text_ends_with(text, text_literal("\u{301}")));
    }
}
