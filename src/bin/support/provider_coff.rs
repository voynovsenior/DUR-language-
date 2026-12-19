//! Strict AMD64 COFF subset admission for trusted, pinned MSVC providers.
use std::collections::BTreeSet;

const BAD: &str = "provider output is not bounded standalone AMD64 COFF for the requested target";
const HEADER: usize = 20;
const SECTION: usize = 40;
const SYMBOL: usize = 18;
const RELOC: usize = 10;
const MAX_SECTIONS: usize = 512;
const MAX_SYMBOLS: usize = 65_536;
const CODE: u32 = 0x20;
const EXECUTE: u32 = 0x2000_0000;
const WRITE: u32 = 0x8000_0000;
const COMDAT: u32 = 0x1000;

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

fn size32(bytes: &[u8], at: usize) -> Result<usize, &'static str> {
    usize::try_from(u32_at(bytes, at)?).map_err(|_| BAD)
}

fn terminated(bytes: &[u8]) -> Result<&[u8], &'static str> {
    Ok(&bytes[..bytes.iter().position(|&b| b == 0).ok_or(BAD)?])
}

fn string(strings: &[u8], index: usize) -> Result<&[u8], &'static str> {
    if index < 4 {
        return Err(BAD);
    }
    terminated(strings.get(index..).ok_or(BAD)?)
}

fn short_name(bytes: &[u8]) -> &[u8] {
    &bytes[..bytes.iter().position(|&b| b == 0).unwrap_or(bytes.len())]
}

fn name(field: &[u8], strings: &[u8], section: bool) -> Result<Vec<u8>, &'static str> {
    if section {
        let inline = short_name(field);
        if let Some(decimal) = inline.strip_prefix(b"/") {
            if decimal.is_empty() || !decimal.iter().all(u8::is_ascii_digit) {
                return Err(BAD);
            }
            let at = std::str::from_utf8(decimal)
                .map_err(|_| BAD)?
                .parse()
                .map_err(|_| BAD)?;
            return Ok(string(strings, at)?.to_vec());
        }
        Ok(inline.to_vec())
    } else if field[..4] == [0; 4] {
        Ok(string(strings, size32(field, 4)?)?.to_vec())
    } else {
        Ok(short_name(field).to_vec())
    }
}

fn category(name: &[u8], stem: &[u8]) -> bool {
    name == stem
        || name
            .strip_prefix(stem)
            .is_some_and(|suffix| suffix.starts_with(b"$"))
}

struct SectionData<'a> {
    name: Vec<u8>,
    code: bool,
    length: usize,
    relocations: &'a [u8],
    comdat: bool,
}

pub(super) fn validate(bytes: &[u8], exports: &[String]) -> Result<(), &'static str> {
    if u16_at(bytes, 0)? != 0x8664 // IMAGE_FILE_MACHINE_AMD64
        || u32_at(bytes, 4)? != 0 // This compiler emits a deterministic timestamp.
        || u16_at(bytes, 16)? != 0 // No PE optional header.
        || u16_at(bytes, 18)? != 0
    // No executable, DLL or stripped tables.
    {
        return Err(BAD);
    }
    let sections = u16_at(bytes, 2)? as usize;
    let symtab = size32(bytes, 8)?;
    let count = size32(bytes, 12)?;
    if !(1..=MAX_SECTIONS).contains(&sections) || !(1..=MAX_SYMBOLS).contains(&count) {
        return Err(BAD);
    }
    let payload_begin = HEADER + sections * SECTION;
    if symtab < payload_begin {
        return Err(BAD);
    }
    let records = area(bytes, symtab, count * SYMBOL)?;
    let strings_at = symtab.checked_add(count * SYMBOL).ok_or(BAD)?;
    let strings = area(bytes, strings_at, size32(bytes, strings_at)?)?;
    if strings.len() < 4 || strings_at + strings.len() != bytes.len() {
        return Err(BAD);
    }

    let mut entries = Vec::new();
    let mut ranges = Vec::new();
    for row in area(bytes, HEADER, sections * SECTION)?
        .as_chunks::<SECTION>()
        .0
    {
        let name = name(&row[..8], strings, true)?;
        let flags = u32_at(row, 36)?;
        let length = size32(row, 16)?;
        let reloc_count = u16_at(row, 32)? as usize;
        let code = category(&name, b".text");
        let read_only =
            category(&name, b".rdata") || category(&name, b".xdata") || category(&name, b".pdata");
        let empty_state =
            matches!(name.as_slice(), b".data" | b".bss") && length == 0 && reloc_count == 0;
        if !(code || read_only || empty_state)
            || (flags & (CODE | EXECUTE) == (CODE | EXECUTE)) != code
            || (!empty_state && flags & WRITE != 0)
            || flags & (0x0100_0000 | 0x800 | 0x200) != 0 // Extended relocations and link directives excluded.
            || u32_at(row, 8)? != 0
            || u32_at(row, 12)? != 0
            || u32_at(row, 28)? != 0
            || u16_at(row, 34)? != 0
        {
            return Err("unsupported COFF provider section or flags");
        }
        let mut bounded = |at: usize, len: usize| {
            if len > 0 {
                let end = at.checked_add(len).ok_or(BAD)?;
                if at < payload_begin || end > symtab {
                    return Err(BAD);
                }
                ranges.push((at, end));
            }
            area(bytes, at, len)
        };
        bounded(size32(row, 20)?, length)?;
        let relocations = bounded(size32(row, 24)?, reloc_count * RELOC)?;
        entries.push(SectionData {
            name,
            code,
            length,
            relocations,
            comdat: flags & COMDAT != 0,
        });
    }
    ranges.sort_unstable();
    if ranges.windows(2).any(|pair| pair[0].1 > pair[1].0) {
        return Err("overlapping COFF provider sections or relocations");
    }

    let mut expected = exports
        .iter()
        .map(|name| name.as_bytes())
        .collect::<BTreeSet<_>>();
    if expected.is_empty() || expected.len() != exports.len() {
        return Err(BAD);
    }
    let mut defined = vec![false; count];
    let mut sections_seen = vec![None; sections];
    let mut i = 0;
    while i < count {
        let record = area(records, i * SYMBOL, SYMBOL)?;
        let kind = u16_at(record, 14)?;
        let class = record[16];
        let aux = record[17] as usize;
        let extent = i
            .checked_add(1 + aux)
            .filter(|&next| next <= count)
            .ok_or(BAD)?;
        let slot = i16::from_le_bytes(area(record, 12, 2)?.try_into().map_err(|_| BAD)?);
        if slot == 0 {
            return Err("COFF provider has an undefined symbol");
        }
        let bytes = name(&record[..8], strings, false)?;
        if bytes.is_empty() {
            return Err(BAD);
        }
        let value = size32(record, 8)?;
        match (class, slot) {
            (2 | 3, 1..=i16::MAX) => {
                let k = slot as usize - 1;
                let entry = entries.get(k).ok_or(BAD)?;
                defined[i] = true;
                if class == 2 {
                    if aux != 0
                        || kind != 0x20
                        || !entry.code
                        || value >= entry.length
                        || !expected.remove(bytes.as_slice())
                    {
                        return Err("unexpected COFF provider export");
                    }
                } else if aux == 1 {
                    let detail = area(records, (i + 1) * SYMBOL, SYMBOL)?;
                    let associated =
                        u16_at(detail, 12)? as usize | ((u16_at(detail, 16)? as usize) << 16);
                    let selection = detail[14];
                    if bytes != entry.name
                        || kind != 0
                        || value != 0
                        || size32(detail, 0)? != entry.length
                        || u16_at(detail, 4)? as usize != entry.relocations.len() / RELOC
                        || u16_at(detail, 6)? != 0
                        || !matches!(selection, 0 | 1 | 2 | 5)
                        || entry.comdat != (selection != 0)
                        || !(1..=sections).contains(&associated)
                        || (selection != 5 && associated != k + 1)
                        || (selection == 5 && associated == k + 1)
                        || sections_seen[k].replace((selection, associated)).is_some()
                    {
                        return Err("invalid COFF provider section definition");
                    }
                } else if aux != 0
                    || !matches!(kind, 0 | 0x20)
                    || value > entry.length
                    || (kind == 0x20 && (!entry.code || value == entry.length))
                {
                    return Err("invalid COFF provider local symbol");
                }
            }
            (3, -1) if bytes == b"@feat.00" && aux == 0 && kind == 0 && value == 0 => (),
            (103, -2) if aux > 0 && kind == 0 && value == 0 => (),
            _ => return Err("unsupported COFF provider symbol class"),
        }
        i = extent;
    }
    if !expected.is_empty() {
        return Err("missing COFF provider exports");
    }

    for (entry, definition) in entries.iter().zip(&sections_seen) {
        let (selection, associated) = definition.ok_or("missing COFF section definition")?;
        if selection == 5 && !matches!(sections_seen[associated - 1], Some((1 | 2, _))) {
            return Err("invalid COFF associative COMDAT target");
        }
        let mut sites = Vec::new();
        for row in entry.relocations.as_chunks::<RELOC>().0 {
            let at = size32(row, 0)?;
            let target = size32(row, 4)?;
            let kind = u16_at(row, 8)?;
            let width = match (entry.code, kind) {
                (true, 4..=9) => 4, // AMD64 REL32 (standard and encoded offsets).
                (false, 3) => 4,    // AMD64 ADDR32NB (image-relative unwind fields).
                (false, 1) if category(&entry.name, b".rdata") => 8, // AMD64 ADDR64.
                _ => return Err("unsupported COFF provider relocation kind"),
            };
            let end = at.checked_add(width).ok_or(BAD)?;
            if end > entry.length || defined.get(target) != Some(&true) {
                return Err("COFF provider relocation outside defined data or target");
            }
            sites.push((at, end));
        }
        sites.sort_unstable();
        if sites.windows(2).any(|pair| pair[0].1 > pair[1].0) {
            return Err("overlapping COFF provider relocation sites");
        }
    }
    Ok(())
}
