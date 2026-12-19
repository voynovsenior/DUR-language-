//! Strict narrow Mach-O admission for trusted, pinned macOS providers.
use std::collections::BTreeSet;

const BAD: &str =
    "provider output is not a bounded standalone Mach-O object for the requested macOS target";

#[derive(Clone, Copy)]
pub(super) enum Arch {
    Arm64,
    X64,
}

impl Arch {
    fn cpu(self) -> (u32, u32) {
        match self {
            Self::Arm64 => (0x0100_000c, 0), // CPU_TYPE_ARM64, ARM64_ALL.
            Self::X64 => (0x0100_0007, 3),   // CPU_TYPE_X86_64, X86_64_ALL.
        }
    }
}
const HEADER: usize = 32;
const MAX_COMMANDS: usize = 32;
const MAX_SECTIONS: usize = 128;
const MAX_SYMBOLS: usize = 32_768;

fn area(bytes: &[u8], start: usize, len: usize) -> Result<&[u8], &'static str> {
    bytes
        .get(start..start.checked_add(len).ok_or(BAD)?)
        .ok_or(BAD)
}

fn u16_at(bytes: &[u8], at: usize) -> Result<u16, &'static str> {
    Ok(u16::from_le_bytes(
        area(bytes, at, 2)?.try_into().map_err(|_| BAD)?,
    ))
}

fn u32_at(bytes: &[u8], at: usize) -> Result<u32, &'static str> {
    Ok(u32::from_le_bytes(
        area(bytes, at, 4)?.try_into().map_err(|_| BAD)?,
    ))
}

fn u64_at(bytes: &[u8], at: usize) -> Result<u64, &'static str> {
    Ok(u64::from_le_bytes(
        area(bytes, at, 8)?.try_into().map_err(|_| BAD)?,
    ))
}

fn size32(bytes: &[u8], at: usize) -> Result<usize, &'static str> {
    usize::try_from(u32_at(bytes, at)?).map_err(|_| BAD)
}

fn size64(bytes: &[u8], at: usize) -> Result<usize, &'static str> {
    usize::try_from(u64_at(bytes, at)?).map_err(|_| BAD)
}

fn fixed_name(field: &[u8]) -> &[u8] {
    &field[..field.iter().position(|&b| b == 0).unwrap_or(field.len())]
}

struct Section {
    address: usize,
    bytes: usize,
    text: bool,
}

pub(super) fn validate(bytes: &[u8], arch: Arch, exports: &[String]) -> Result<(), &'static str> {
    let (cpu, subtype) = arch.cpu();
    if u32_at(bytes, 0)? != 0xfeed_facf
        || u32_at(bytes, 4)? != cpu
        || u32_at(bytes, 8)? != subtype // No specialized arm64e/x86_64h ABI.
        || u32_at(bytes, 12)? != 1 // MH_OBJECT
        || u32_at(bytes, 24)? & !0x2000 != 0 // MH_SUBSECTIONS_VIA_SYMBOLS is permitted.
        || u32_at(bytes, 28)? != 0
    {
        return Err(BAD);
    }
    let count = size32(bytes, 16)?;
    if !(1..=MAX_COMMANDS).contains(&count) {
        return Err(BAD);
    }
    let commands = area(bytes, HEADER, size32(bytes, 20)?)?;
    let payload_begin = HEADER + commands.len();
    let mut commands = commands;
    let mut sections = Vec::new();
    let mut symbols = None;
    let mut partition = None;
    let mut macos = false;
    for _ in 0..count {
        let kind = u32_at(commands, 0)?;
        let len = size32(commands, 4)?;
        if len < 8 || !len.is_multiple_of(8) {
            return Err(BAD);
        }
        let (command, remaining) = commands.split_at_checked(len).ok_or(BAD)?;
        commands = remaining;
        match kind {
            0x19 if sections.is_empty() => {
                let count = size32(command, 64)?;
                if !(1..=MAX_SECTIONS).contains(&count) || len != 72 + 80 * count {
                    return Err(BAD);
                }
                let offset = size64(command, 40)?;
                let segment_len = size64(command, 48)?;
                area(bytes, offset, segment_len)?;
                if offset < payload_begin {
                    return Err(BAD);
                }
                for detail in command[72..].as_chunks::<80>().0 {
                    let address = size64(detail, 32)?;
                    let length = size64(detail, 40)?;
                    let data = size32(detail, 48)?;
                    let reloc = size32(detail, 56)?;
                    let reloc_count = size32(detail, 60)?;
                    let flags = u32_at(detail, 64)?;
                    // Regular/cstring/fixed-width literal data only. No
                    // lazy binders, constructors or any thread-local sections.
                    if !matches!(flags & 0xff, 0 | 2 | 3 | 4 | 0xe)
                        || data < offset
                        || data.checked_add(length).ok_or(BAD)? > offset + segment_len
                        || (reloc_count > 0 && reloc < payload_begin)
                    {
                        return Err("unsupported or malformed Mach-O provider section");
                    }
                    area(bytes, reloc, reloc_count.checked_mul(8).ok_or(BAD)?)?;
                    sections.push(Section {
                        address,
                        bytes: length,
                        text: fixed_name(&detail[..16]) == b"__text"
                            && fixed_name(&detail[16..32]) == b"__TEXT"
                            && flags & 0x8000_0400 != 0,
                    });
                }
            }
            0x32 if !macos => {
                // LC_BUILD_VERSION PLATFORM_MACOS; reject iOS / simulator objects.
                let tools = size32(command, 20)?;
                if u32_at(command, 8)? != 1 || tools > 8 || len != 24 + tools * 8 {
                    return Err(BAD);
                }
                macos = true;
            }
            0x24 if !macos && matches!(arch, Arch::X64) => {
                // Older Intel deployment targets use LC_VERSION_MIN_MACOSX
                // instead of LC_BUILD_VERSION. The command itself is macOS.
                if len != 16 || u32_at(command, 8)? < 0x000a_0000 {
                    return Err(BAD);
                }
                macos = true;
            }
            2 if len == 24 && symbols.is_none() => {
                let offset = size32(command, 8)?;
                let count = size32(command, 12)?;
                let strings = size32(command, 16)?;
                if !(1..=MAX_SYMBOLS).contains(&count)
                    || offset < payload_begin
                    || strings < offset + count * 16
                {
                    return Err(BAD);
                }
                symbols = Some((
                    area(bytes, offset, count * 16)?,
                    area(bytes, strings, size32(command, 20)?)?,
                ));
            }
            0xb if len == 80 && partition.is_none() => {
                // For this object subset all external definitions are ordinary
                // section symbols; no loader's indirect/undefined inventory.
                if u32_at(command, 8)? != 0 || command[28..].iter().any(|&b| b != 0) {
                    return Err("Mach-O provider has an undefined or dynamic symbol table");
                }
                let locals = size32(command, 12)?;
                let ext_start = size32(command, 16)?;
                let ext_count = size32(command, 20)?;
                let undef_start = size32(command, 24)?;
                if locals != ext_start
                    || undef_start != ext_start.checked_add(ext_count).ok_or(BAD)?
                {
                    return Err(BAD);
                }
                partition = Some((locals, ext_count, undef_start));
            }
            _ => return Err("unexpected Mach-O provider load command"),
        }
    }
    if !commands.is_empty() || sections.is_empty() || !macos {
        return Err(BAD);
    }
    let (symbols, strings) = symbols.ok_or(BAD)?;
    let (locals, ext_count, total) = partition.ok_or(BAD)?;
    if symbols.len() / 16 != total || ext_count != exports.len() || exports.is_empty() {
        return Err(BAD);
    }
    let mut expected = exports
        .iter()
        .map(|name| format!("_{name}"))
        .collect::<BTreeSet<_>>();
    if expected.len() != ext_count {
        return Err(BAD);
    }
    for (index, record) in symbols.as_chunks::<16>().0.iter().enumerate() {
        let Some(section) = sections.get((record[5] as usize).checked_sub(1).ok_or(BAD)?) else {
            return Err(BAD);
        };
        let kind = record[4];
        if index < locals {
            if kind != 0xe {
                return Err(BAD);
            } // N_SECT local
            continue;
        }
        let address = size64(record, 8)?;
        let string = strings.get(size32(record, 0)?..).ok_or(BAD)?;
        let end = string.iter().position(|&byte| byte == 0).ok_or(BAD)?;
        let name = std::str::from_utf8(&string[..end]).map_err(|_| BAD)?;
        if kind != 0xf // N_SECT | N_EXT, never private/weak/debug/external undefined.
            || u16_at(record, 6)? != 0
            || !section.text || address < section.address
            || address >= section.address.checked_add(section.bytes).ok_or(BAD)?
            || !expected.remove(name)
        {
            return Err("unexpected Mach-O provider export");
        }
    }
    if !expected.is_empty() {
        return Err(BAD);
    }
    Ok(())
}
