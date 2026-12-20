//! A bounded wire format for optional in-memory buffers in one local check.
use super::project::{FILE_BYTES, PROJECT_BYTES};
use std::collections::BTreeMap;
use std::io::{BufRead, BufReader, Read as _};
use std::path::PathBuf;

pub(super) type Buffers = BTreeMap<PathBuf, String>;

const MAGIC: &[u8] = b"DUR-OVERLAY-1\n";
const MAX_BUFFERS: usize = 16;
const MAX_PATH: usize = 2_048;
const MAX_HEADER: usize = MAX_PATH + 7;
pub(super) const MAX_FRAME_BYTES: usize = MAGIC.len() + MAX_BUFFERS * MAX_HEADER + PROJECT_BYTES;

fn path(raw: &str) -> Option<PathBuf> {
    if raw.is_empty()
        || raw.len() > MAX_PATH
        || !raw.ends_with(".dur")
        || raw.contains(['\\', ':'])
        || raw.chars().any(char::is_control)
    {
        return None;
    }
    let mut path = PathBuf::new();
    for component in raw.split('/') {
        if matches!(component, "" | "." | "..") {
            return None;
        }
        path.push(component);
    }
    Some(path)
}

pub(super) fn read(input: impl std::io::Read) -> Result<Buffers, String> {
    let mut reader = BufReader::new(input);
    let mut magic = [0; MAGIC.len()];
    reader
        .read_exact(&mut magic)
        .map_err(|why| format!("reading overlay header: {why}"))?;
    if magic != MAGIC {
        return Err("expected DUR-OVERLAY-1 header".into());
    }
    let mut header = Vec::new();
    let mut buffers = Buffers::new();
    let mut total = 0;
    loop {
        header.clear();
        let size = (&mut reader)
            .take(MAX_HEADER as u64 + 1)
            .read_until(b'\n', &mut header)
            .map_err(|why| format!("reading overlay record: {why}"))?;
        if size == 0 {
            return Ok(buffers);
        }
        if size > MAX_HEADER || header.pop() != Some(b'\n') {
            return Err("overlay record header is too long or missing LF".into());
        }
        if buffers.len() == MAX_BUFFERS {
            return Err("overlay buffer count limit (16)".into());
        }
        let line = std::str::from_utf8(&header).map_err(|_| "invalid UTF-8 in overlay path")?;
        let (raw_path, length) = line
            .split_once('\t')
            .ok_or("overlay record requires path, TAB and byte length")?;
        let path = path(raw_path).ok_or("expected a safe relative .dur overlay path")?;
        if buffers.contains_key(&path) {
            return Err(format!("duplicate overlay path: {raw_path}"));
        }
        if length.is_empty()
            || length.len() > 5
            || (length.len() > 1 && length.starts_with('0'))
            || !length.bytes().all(|byte| byte.is_ascii_digit())
        {
            return Err("overlay byte length must be canonical decimal".into());
        }
        let length: usize = length.parse().map_err(|_| "invalid overlay byte length")?;
        if length > FILE_BYTES || length > PROJECT_BYTES - total {
            return Err("overlay source byte limit (65536/file, 1048576/project)".into());
        }
        let mut bytes = vec![0; length];
        reader
            .read_exact(&mut bytes)
            .map_err(|why| format!("{raw_path}: reading overlay body: {why}"))?;
        let text = String::from_utf8(bytes)
            .map_err(|why| format!("{raw_path}: byte {}: invalid UTF-8", why.utf8_error().valid_up_to()))?;
        total += length;
        buffers.insert(path, text);
    }
}
