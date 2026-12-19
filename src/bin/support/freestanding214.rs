//! Fail closed unless rustc produced the requested standalone target's ELF object.

use std::{
    collections::BTreeSet,
    env,
    error::Error,
    ffi::OsString,
    fs,
    io::{Read, Write},
    path::Path,
    process::Command,
};

const X86: &str = "x86_64-unknown-none";
const ARM: &str = "aarch64-unknown-none";
const MAX_OBJECT: usize = 8 * 1024 * 1024;
const BAD_ELF: &str =
    "freestanding rustc output is not a standalone ELF object for the requested target";

fn section(bytes: &[u8], offset: usize, size: usize) -> Result<&[u8], &'static str> {
    bytes
        .get(offset..offset.checked_add(size).ok_or(BAD_ELF)?)
        .ok_or(BAD_ELF)
}

fn array<const N: usize>(bytes: &[u8], offset: usize) -> Result<[u8; N], &'static str> {
    section(bytes, offset, N)?.try_into().map_err(|_| BAD_ELF)
}

fn u16_at(bytes: &[u8], offset: usize) -> Result<u16, &'static str> {
    Ok(u16::from_le_bytes(array(bytes, offset)?))
}

fn u32_at(bytes: &[u8], offset: usize) -> Result<u32, &'static str> {
    Ok(u32::from_le_bytes(array(bytes, offset)?))
}

fn size_at(bytes: &[u8], offset: usize) -> Result<usize, &'static str> {
    usize::try_from(u64::from_le_bytes(array(bytes, offset)?)).map_err(|_| BAD_ELF)
}

pub(super) fn validate(bytes: &[u8], machine: u16, exports: &[String]) -> Result<(), &'static str> {
    const HEADER: usize = 64;
    const SECTION: usize = 64;
    const SYMBOL: usize = 24;
    if !(HEADER..=MAX_OBJECT).contains(&bytes.len())
        || !bytes.starts_with(b"\x7fELF\x02\x01\x01")
        || u16_at(bytes, 16)? != 1 // ET_REL
        || u16_at(bytes, 18)? != machine // Never accept a host or other target's object.
        || bytes[7..9] != [0, 0] // System V ELF OSABI and ABI version zero.
        || u32_at(bytes, 48)? != 0 // No processor-specific ABI flags on either supported target.
        || u32_at(bytes, 20)? != 1
        || u16_at(bytes, 52)? as usize != HEADER
        || u16_at(bytes, 56)? != 0 // no runtime program headers
        || u16_at(bytes, 58)? as usize != SECTION
    {
        return Err(BAD_ELF);
    }
    let count = u16_at(bytes, 60)? as usize;
    if count == 0 {
        return Err(BAD_ELF); // extended section indices are not this format
    }
    let sections = section(bytes, size_at(bytes, 40)?, count * SECTION)?;
    let mut expected = exports
        .iter()
        .map(|name| name.as_bytes())
        .collect::<BTreeSet<_>>();
    let mut tables = 0;
    if expected.is_empty() || expected.len() != exports.len() {
        return Err(BAD_ELF);
    }
    for header in sections.as_chunks::<SECTION>().0 {
        let kind = u32_at(header, 4)?;
        if kind == 6 || kind == 11 || size_at(header, 8)? & 0x400 != 0 {
            return Err("freestanding Rust object has dynamic or thread-local state");
        }
        if kind != 2 {
            continue;
        }
        tables += 1;
        if size_at(header, 56)? != SYMBOL {
            return Err(BAD_ELF);
        }
        let symbols = section(bytes, size_at(header, 24)?, size_at(header, 32)?)?;
        if symbols.len() < SYMBOL
            || !symbols.len().is_multiple_of(SYMBOL)
            || symbols[..SYMBOL].iter().any(|byte| *byte != 0)
        {
            return Err(BAD_ELF);
        }
        let strings_index = usize::try_from(u32_at(header, 40)?).map_err(|_| BAD_ELF)?;
        if strings_index >= count {
            return Err(BAD_ELF);
        }
        let strings = section(sections, strings_index * SECTION, SECTION)?;
        if u32_at(strings, 4)? != 3 {
            return Err(BAD_ELF);
        }
        let strings = section(bytes, size_at(strings, 24)?, size_at(strings, 32)?)?;
        for entry in symbols.as_chunks::<SYMBOL>().0.iter().skip(1) {
            let index = u16_at(entry, 6)? as usize;
            if index == 0 {
                return Err("freestanding Rust object has undefined symbols");
            }
            if entry[4] >> 4 == 0 {
                continue;
            }
            let name = strings.get(u32_at(entry, 0)? as usize..).ok_or(BAD_ELF)?;
            let name = &name[..name.iter().position(|&byte| byte == 0).ok_or(BAD_ELF)?];
            if entry[4] != 0x12 // STB_GLOBAL with STT_FUNC
                || entry[5] != 0 // conventional default visibility
                || index >= count
                || !expected.remove(name)
            {
                return Err("freestanding Rust object exposes an unexpected symbol");
            }
        }
    }
    if tables != 1 || !expected.is_empty() {
        return Err(BAD_ELF);
    }
    Ok(())
}

pub(super) fn build(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    let [flag, target, source, namespace, output] = args else {
        return Err(super::USAGE.into());
    };
    let (target, machine) = match (flag.to_str(), target.to_str()) {
        (Some("--target"), Some(X86)) => (X86, 62),  // EM_X86_64
        (Some("--target"), Some(ARM)) => (ARM, 183), // EM_AARCH64, LP64
        _ => return Err(format!("build-freestanding requires --target {X86} or {ARM}").into()),
    };
    let namespace = namespace
        .to_str()
        .ok_or("freestanding namespace must be ASCII")?;
    let output = Path::new(output);
    if fs::symlink_metadata(output).is_ok() {
        return Err("build-freestanding requires a new output directory (not overwritten)".into());
    }
    let (generated, exports) = durc::next::emit_freestanding_file(Path::new(source), namespace)?;
    let stage = super::Stage::new(&env::temp_dir())?;
    let directory = stage.0.canonicalize()?;
    let input = directory.join("library.rs");
    let object = directory.join("library.o");
    fs::write(&input, generated.rust)?;
    let compiler = Command::new("rustc")
        .current_dir(&directory)
        .args([
            "--edition=2021",
            "--crate-type=lib",
            "--emit=obj",
            "--target",
            target,
            "--color=never",
            "--crate-name",
            &generated.stem,
            "-C",
            "panic=abort",
            "-C",
            "no-redzone=yes",
            "-C",
            "overflow-checks=yes",
            "-C",
            "opt-level=2",
        ])
        .arg(&input)
        .arg("-o")
        .arg(&object)
        .env("LC_ALL", "C")
        .output()
        .map_err(|e| format!("could not start host rustc: {e}; install Rust with rustup"))?;
    if !compiler.status.success() {
        let diagnostic = String::from_utf8_lossy(&compiler.stderr);
        return Err(format!(
            "freestanding rustc failed ({}) for {target}; install with `rustup target add {target}`\n{}",
            compiler.status,
            diagnostic.trim_end()
        ).into());
    }
    let mut bytes = Vec::new();
    fs::File::open(&object)?
        .take(MAX_OBJECT as u64 + 1)
        .read_to_end(&mut bytes)?;
    validate(&bytes, machine, &exports)?;

    // Only expose files once the target and its unresolved-symbol inventory
    // have been checked. The destination itself must never be replaced.
    fs::create_dir(output)?;
    for (suffix, contents) in [("o", bytes.as_slice()), ("h", generated.header.as_bytes())] {
        let destination = output.join(format!("{}.{suffix}", generated.stem));
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(destination)?
            .write_all(contents)?;
    }
    Ok(())
}
