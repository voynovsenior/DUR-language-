//! Strict text interchange for canonical D3S1 snapshots (not a VM wire).
use super::{Error, DUR3_MAX_STATE_SLOTS};
use std::fmt::Write as _;

const HEADER: &[u8] = b"D3T1\n";
const MAX_SLOT_TEXT_BYTES: usize = 20;
// Header, at most three count digits plus LF, and one LF per slot.
pub const DUR3_MAX_STATE_TEXT_BYTES: usize =
    HEADER.len() + 4 + DUR3_MAX_STATE_SLOTS * (MAX_SLOT_TEXT_BYTES + 1);

pub fn encode_dur3_state_text(slots: &[i64]) -> Result<Vec<u8>, Error> {
    if slots.len() > DUR3_MAX_STATE_SLOTS {
        return Err(Error::new(HEADER.len(), "D3T1 state slot limit"));
    }
    let mut text = format!("D3T1\n{}\n", slots.len());
    for cell in slots {
        writeln!(text, "{cell}").expect("writing to a String cannot fail");
    }
    Ok(text.into_bytes())
}

fn line<'a>(input: &'a [u8], pos: &mut usize) -> Result<(usize, &'a [u8]), Error> {
    let start = *pos;
    let tail = &input[start..];
    let len = tail
        .iter()
        .position(|&b| b == b'\n')
        .ok_or_else(|| Error::new(start, "missing D3T1 line or LF terminator"))?;
    *pos += len + 1;
    Ok((start, &tail[..len]))
}

fn canonical_unsigned(digits: &[u8], max_bytes: usize) -> bool {
    (1..=max_bytes).contains(&digits.len())
        && (digits == b"0" || digits[0] != b'0')
        && digits.iter().all(u8::is_ascii_digit)
}

fn parse_slot(text: &[u8], offset: usize) -> Result<i64, Error> {
    let digits = text.strip_prefix(b"-").unwrap_or(text);
    if text == b"-0" || !canonical_unsigned(digits, MAX_SLOT_TEXT_BYTES - 1) {
        return Err(Error::new(offset, "expected canonical D3T1 i64 slot"));
    }
    std::str::from_utf8(text)
        .ok()
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| Error::new(offset, "D3T1 state value outside i64"))
}

pub fn decode_dur3_state_text(input: &[u8]) -> Result<Vec<i64>, Error> {
    if input.len() > DUR3_MAX_STATE_TEXT_BYTES || !input.starts_with(HEADER) {
        return Err(Error::new(0, "invalid D3T1 header or size"));
    }
    let mut pos = HEADER.len();
    let (offset, number) = line(input, &mut pos)?;
    if !canonical_unsigned(number, 3) {
        return Err(Error::new(offset, "expected canonical D3T1 slot count"));
    }
    // Three checked ASCII digits fit all supported platform widths.
    let count = number
        .iter()
        .fold(0, |n, &b| n * 10 + usize::from(b - b'0'));
    if count > DUR3_MAX_STATE_SLOTS {
        return Err(Error::new(offset, "D3T1 state slot limit"));
    }
    let mut slots = Vec::with_capacity(count);
    for _ in 0..count {
        let (offset, value) = line(input, &mut pos)?;
        slots.push(parse_slot(value, offset)?);
    }
    if pos != input.len() {
        return Err(Error::new(pos, "trailing data after D3T1 slots"));
    }
    Ok(slots)
}
