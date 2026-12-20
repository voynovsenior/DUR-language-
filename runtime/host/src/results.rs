// Opaque inline result values. No additional runtime arena is needed.
use super::{
    bytes_get_raw, bytes_slice_raw, decimal_text_to_int_raw, make_bytes, read_bytes_exact_8, read_text,
    text_scalar_at_raw, text_scalar_slice_raw, trap, Bytes, Text,
};

pub const INVALID_INPUT: i64 = 1;
pub const DENIED: i64 = 2;
pub const NOT_FOUND: i64 = 3;
pub const IO: i64 = 4;
pub const LIMIT: i64 = 5;
pub const TIMEOUT: i64 = 6;
const MAX_HEX_LEN: usize = 1 << 20;

#[derive(Clone, Copy, Debug)]
pub struct IntResult(Result<i64, i64>);

#[derive(Clone, Copy, Debug)]
pub struct BytesResult(Result<Bytes, i64>);

pub fn bytes_succeed(value: Bytes) -> BytesResult {
    BytesResult(Ok(value))
}

pub fn bytes_fail(code: i64) -> BytesResult {
    if !matches!(
        code,
        INVALID_INPUT | DENIED | NOT_FOUND | IO | LIMIT | TIMEOUT
    ) {
        trap("invalid result error code");
    }
    BytesResult(Err(code))
}

pub(crate) fn int_result_from_io(value: Result<i64, i64>) -> IntResult {
    IntResult(value)
}

pub fn int_result_ok(result: IntResult) -> bool {
    result.0.is_ok()
}

pub fn int_result_code(result: IntResult) -> i64 {
    result.0.err().unwrap_or(0)
}

pub fn int_result_or(result: IntResult, fallback: i64) -> i64 {
    result.0.unwrap_or(fallback)
}

pub fn bytes_result_ok(result: BytesResult) -> bool {
    result.0.is_ok()
}

pub fn bytes_result_code(result: BytesResult) -> i64 {
    result.0.err().unwrap_or(0)
}

pub fn bytes_result_or(result: BytesResult, fallback: Bytes) -> Bytes {
    result.0.unwrap_or(fallback)
}

pub fn try_bytes_get(value: Bytes, at: i64) -> IntResult {
    IntResult(bytes_get_raw(value, at).ok_or(INVALID_INPUT))
}

pub fn try_bytes_slice(value: Bytes, start: i64, end: i64) -> BytesResult {
    match bytes_slice_raw(value, start, end) {
        Some(bytes) => bytes_succeed(make_bytes(bytes)),
        None => bytes_fail(INVALID_INPUT),
    }
}

pub fn try_decimal_text_to_int(value: Text) -> IntResult {
    IntResult(decimal_text_to_int_raw(value).ok_or(INVALID_INPUT))
}

pub fn try_text_scalar_at(value: Text, at: i64) -> IntResult {
    IntResult(text_scalar_at_raw(value, at).ok_or(INVALID_INPUT))
}

pub fn try_text_scalar_slice_utf8(value: Text, start: i64, end: i64) -> BytesResult {
    match text_scalar_slice_raw(value, start, end) {
        Some(utf8) => bytes_succeed(make_bytes(utf8)),
        None => bytes_fail(INVALID_INPUT),
    }
}

pub fn try_float_to_int(value: f64) -> IntResult {
    const TWO63: f64 = 9_223_372_036_854_775_808.0;
    let value = value.trunc();
    IntResult(if (-TWO63..TWO63).contains(&value) {
        Ok(value as i64)
    } else {
        Err(INVALID_INPUT)
    })
}

pub fn try_i64_from_be(bytes: Bytes) -> IntResult {
    IntResult(read_bytes_exact_8(bytes).map(i64::from_be_bytes).ok_or(INVALID_INPUT))
}

pub fn try_i64_from_le(bytes: Bytes) -> IntResult {
    IntResult(read_bytes_exact_8(bytes).map(i64::from_le_bytes).ok_or(INVALID_INPUT))
}

fn nibble(digit: u8) -> Option<u8> {
    match digit {
        b'0'..=b'9' => Some(digit - b'0'),
        b'a'..=b'f' => Some(digit - b'a' + 10),
        b'A'..=b'F' => Some(digit - b'A' + 10),
        _ => None,
    }
}

fn decode_hex(input: &[u8]) -> Result<Vec<u8>, i64> {
    if input.len() > MAX_HEX_LEN {
        return Err(LIMIT);
    }
    if input.len() & 1 != 0 {
        return Err(INVALID_INPUT);
    }
    let mut out = Vec::with_capacity(input.len() / 2);
    for i in (0..input.len()).step_by(2) {
        let hi = nibble(input[i]).ok_or(INVALID_INPUT)?;
        let lo = nibble(input[i + 1]).ok_or(INVALID_INPUT)?;
        out.push((hi << 4) | lo);
    }
    Ok(out)
}

pub fn try_bytes_from_hex(text: Text) -> BytesResult {
    match decode_hex(read_text(text).as_bytes()) {
        // Successful results use the same arena limits as other Bytes values.
        // Exhausting that shared arena remains a fatal runtime error.
        Ok(bytes) => bytes_succeed(make_bytes(bytes)),
        Err(code) => bytes_fail(code),
    }
}

#[cfg(test)]
mod tests {
    use crate::read_bytes;
    use super::*;
    use crate::text_literal;

    #[test]
    fn bytes_result_codes_and_fallback() {
        let fallback = make_bytes(vec![42]);
        let actual = make_bytes(vec![127]);
        let good = bytes_succeed(actual);
        assert!(bytes_result_ok(good));
        assert_eq!(bytes_result_code(good), 0);
        assert_eq!(read_bytes(bytes_result_or(good, fallback)), [127]);
        for code in 1..=6 {
            let bad = bytes_fail(code);
            assert!(!bytes_result_ok(bad));
            assert_eq!(bytes_result_code(bad), code);
            assert_eq!(bytes_result_or(bad, fallback), fallback);
        }
    }

    #[test]
    fn recoverable_bytes_use_half_open_coordinates_without_allocating_on_error() {
        let data = make_bytes(vec![0, 0xff, 42, 0x80]);
        let fallback = make_bytes(vec![7]);
        for (index, expected) in [(0, 0), (1, 255), (2, 42), (3, 128)] {
            let at = try_bytes_get(data, index);
            assert!(int_result_ok(at));
            assert_eq!(int_result_code(at), 0);
            assert_eq!(int_result_or(at, -1), expected);
        }
        for (start, end, expected) in [
            (0, 4, &[0, 0xff, 42, 0x80][..]),
            (1, 3, &[0xff, 42][..]),
            (0, 0, &[][..]),
            (4, 4, &[][..]),
        ] {
            let cut = try_bytes_slice(data, start, end);
            assert!(bytes_result_ok(cut));
            assert_eq!(bytes_result_code(cut), 0);
            assert_eq!(read_bytes(bytes_result_or(cut, fallback)), expected);
        }
        // Repeated invalid queries exceed the handle count by design;
        // a result or fallback allocation at each error would trap.
        for _ in 0..8193 {
            for at in [i64::MIN, -1, 4, i64::MAX] {
                let err = try_bytes_get(data, at);
                assert_eq!(int_result_code(err), INVALID_INPUT);
                assert_eq!(int_result_or(err, -7), -7);
            }
            for (start, end) in [(-1, 0), (3, 2), (0, 5), (5, 5), (0, i64::MAX)] {
                let err = try_bytes_slice(data, start, end);
                assert_eq!(bytes_result_code(err), INVALID_INPUT);
                assert_eq!(bytes_result_or(err, fallback), fallback);
            }
        }
        assert_eq!(read_bytes(data), [0, 0xff, 42, 0x80]);
    }

    #[test]
    fn unicode_scalar_index_and_slice_distinguish_utf8_units() {
        let value = text_literal("é🙂e\u{0301}");
        let bytes = make_bytes(vec![42]);
        for (i, scalar) in [0xE9, 0x1F642, 101, 0x301].into_iter().enumerate() {
            let at = try_text_scalar_at(value, i as i64);
            assert!(int_result_ok(at));
            assert_eq!(int_result_or(at, -1), scalar);
        }
        for i in [-1, 4, i64::MAX] {
            let at = try_text_scalar_at(value, i);
            assert_eq!(int_result_code(at), INVALID_INPUT);
        }
        for (start, end, expected) in [
            (0, 4, "é🙂e\u{0301}"),
            (1, 3, "🙂e"),
            (4, 4, ""),
            (0, 0, ""),
        ] {
            let cut = try_text_scalar_slice_utf8(value, start, end);
            assert!(bytes_result_ok(cut));
            assert_eq!(read_bytes(bytes_result_or(cut, bytes)), expected.as_bytes());
        }
        for (start, end) in [(-1, 0), (1, -1), (2, 1), (0, 5), (5, 5), (0, i64::MAX)] {
            let cut = try_text_scalar_slice_utf8(value, start, end);
            assert_eq!(bytes_result_code(cut), INVALID_INPUT);
            assert_eq!(bytes_result_or(cut, bytes), bytes);
        }
        let empty = text_literal("");
        assert_eq!(int_result_code(try_text_scalar_at(empty, 0)), INVALID_INPUT);
        assert!(bytes_result_ok(try_text_scalar_slice_utf8(empty, 0, 0)));
    }

    #[test]
    fn decimal_text_matches_known_values_and_round_trips() {
        use super::super::int_to_decimal_text;

        for (text, n) in [
            ("0", 0),
            ("42", 42),
            ("-42", -42),
            ("9223372036854775807", i64::MAX),
            ("-9223372036854775808", i64::MIN),
            ("9007199254740993", 9_007_199_254_740_993),
        ] {
            let from_text = try_decimal_text_to_int(text_literal(text));
            assert_eq!(int_result_code(from_text), 0);
            assert_eq!(int_result_or(from_text, 17), n);
            assert_eq!(read_text(int_to_decimal_text(n)), text);
        }
        let mut sample = 0x092a_d5b8_17e4_4c13_u64;
        for _ in 0..512 {
            sample = sample
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1);
            let n = sample as i64;
            let parsed = try_decimal_text_to_int(int_to_decimal_text(n));
            assert_eq!(
                (int_result_ok(parsed), int_result_or(parsed, 17)),
                (true, n)
            );
        }
    }

    #[test]
    fn decimal_text_rejects_noncanonical_forms_and_overflow_without_trapping() {
        for text in [
            "",
            "+1",
            "-",
            "-0",
            "00",
            "01",
            "-01",
            " 1",
            "1 ",
            "1\x00",
            "1\n",
            "1.0",
            "1e2",
            "1_000",
            "0x36",
            "−1",
            "１",
            "٤",
            "9223372036854775808",
            "-9223372036854775809",
            "922337203685477580812",
        ] {
            let parsed = try_decimal_text_to_int(text_literal(text));
            assert_eq!(int_result_code(parsed), INVALID_INPUT, "{text:?}");
            assert_eq!(int_result_or(parsed, 17), 17);
        }
        let at_input_limit = "7".repeat(1 << 20);
        assert_eq!(
            int_result_code(try_decimal_text_to_int(text_literal(&at_input_limit))),
            INVALID_INPUT
        );
    }

    #[test]
    fn conversion_handles_signed_boundaries_and_errors() {
        let upper = 2.0_f64.powi(63);
        for (n, expected) in [(12.875, 12), (-12.875, -12), (-0.0, 0), (-upper, i64::MIN)] {
            let result = try_float_to_int(n);
            assert!(int_result_ok(result));
            assert_eq!(int_result_code(result), 0);
            assert_eq!(int_result_or(result, -45), expected);
        }
        for n in [
            upper,
            f64::from_bits((-upper).to_bits() + 1),
            f64::NAN,
            f64::INFINITY,
            f64::NEG_INFINITY,
        ] {
            let result = try_float_to_int(n);
            assert!(!int_result_ok(result));
            assert_eq!(int_result_code(result), INVALID_INPUT);
            assert_eq!(int_result_or(result, 17), 17);
        }
    }

    #[test]
    fn big_endian_codec_returns_error_for_noncanonical_width() {
        for n in [i64::MIN, i64::MAX, -1, 0, 0x0102_0304_0506_0708_i64] {
            let result = try_i64_from_be(make_bytes(n.to_be_bytes().to_vec()));
            assert!(int_result_ok(result));
            assert_eq!(int_result_or(result, -56), n);
        }
        for len in [0, 1, 7, 9] {
            let result = try_i64_from_be(make_bytes(vec![255; len]));
            assert_eq!(int_result_code(result), INVALID_INPUT);
            assert_eq!(int_result_or(result, -20), -20);
        }
    }

    #[test]
    fn hex_requires_ascii_digits_and_even_length() {
        let fallback = make_bytes(vec![11]);
        for (hex, expected) in [("", &[][..]), ("aB0cFf", &[171, 12, 255][..])] {
            let result = try_bytes_from_hex(text_literal(hex));
            assert!(bytes_result_ok(result));
            assert_eq!(read_bytes(bytes_result_or(result, fallback)), expected);
        }
        for input in ["1", "ff \n", "é", "zz", "0x12"] {
            let result = try_bytes_from_hex(text_literal(input));
            assert_eq!(bytes_result_code(result), INVALID_INPUT);
            assert_eq!(bytes_result_or(result, fallback), fallback);
        }
        assert_eq!(decode_hex(&vec![b'a'; MAX_HEX_LEN + 2]), Err(LIMIT));
        assert_eq!(
            decode_hex(&vec![b'a'; MAX_HEX_LEN]).unwrap().len(),
            MAX_HEX_LEN / 2
        );
    }
}
