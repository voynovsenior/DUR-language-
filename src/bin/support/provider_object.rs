//! Separate Linux provider objects checked against canonical scalar contracts.
use std::{
    env,
    error::Error,
    ffi::{OsStr, OsString},
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::Command,
};

const MACHINE: u16 = 62;
const MAX_OBJECT: usize = 8 * 1024 * 1024;

fn host() -> Result<(), Box<dyn Error>> {
    if cfg!(all(
        target_os = "linux",
        target_arch = "x86_64",
        target_env = "gnu"
    )) {
        Ok(())
    } else {
        Err("provider objects currently require Linux x86-64 GNU".into())
    }
}

fn namespace(raw: &OsStr) -> Result<&str, Box<dyn Error>> {
    Ok(raw.to_str().ok_or("provider namespace must be ASCII")?)
}

fn object(path: &Path, symbols: &[String]) -> Result<Vec<u8>, Box<dyn Error>> {
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_file() || metadata.len() > MAX_OBJECT as u64 {
        return Err("expected bounded regular provider object".into());
    }
    let mut bytes = Vec::new();
    fs::File::open(path)?
        .take(MAX_OBJECT as u64 + 1)
        .read_to_end(&mut bytes)?;
    super::freestanding214::validate(&bytes, MACHINE, symbols)?;
    Ok(bytes)
}

pub(super) fn verify(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    host()?;
    let [expected, ns, path] = args else {
        return Err(super::USAGE.into());
    };
    let symbols = durc::next::expected_provider_symbols(Path::new(expected), namespace(ns)?)?;
    object(Path::new(path), &symbols)?;
    println!("OK (provider object verified)");
    Ok(())
}

pub(super) fn build(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    host()?;
    let [provider, expected, ns, output] = args else {
        return Err(super::USAGE.into());
    };
    let output = Path::new(output);
    if fs::symlink_metadata(output).is_ok() {
        return Err("provider object output must be a new directory".into());
    }
    let (code, contract, symbols) =
        durc::next::emit_provider_object(Path::new(provider), Path::new(expected), namespace(ns)?)?;
    let stage = super::Stage::new(&env::temp_dir())?;
    fs::write(stage.0.join("library.rs"), code.rust)?;
    let result = Command::new("rustc")
        .current_dir(&stage.0)
        .args([
            "--edition=2021",
            "--crate-type=lib",
            "--emit=obj",
            "--target",
            "x86_64-unknown-none",
            "--color=never",
            "--crate-name",
            &code.stem,
            "-C",
            "panic=abort",
            "-C",
            "no-redzone=yes",
            "-C",
            "relocation-model=pic",
            "-C",
            "overflow-checks=yes",
            "-C",
            "opt-level=2",
            "library.rs",
            "-o",
            "module.o",
        ])
        .env("LC_ALL", "C")
        .output()
        .map_err(|why| format!("could not start host rustc: {why}"))?;
    if !result.status.success() {
        return Err(format!(
            "provider object rustc failed ({}) for x86_64-unknown-none: {}",
            result.status,
            String::from_utf8_lossy(&result.stderr).trim_end()
        )
        .into());
    }
    let bytes = object(&stage.0.join("module.o"), &symbols)?;
    fs::create_dir(output)?;
    for (name, data) in [
        ("module.duri", contract.as_bytes()),
        ("module.h", code.header.as_bytes()),
        ("module.o", bytes.as_slice()),
    ] {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(output.join(name))?
            .write_all(data)?;
    }
    Ok(())
}

pub(super) fn emit_consumer(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    host()?;
    let [entry, expected, ns, output] = args else {
        return Err(super::USAGE.into());
    };
    let output = Path::new(output);
    if fs::symlink_metadata(output).is_ok() {
        return Err("provider consumer source output must be a new directory".into());
    }
    let (consumer, bridge) =
        durc::next::emit_provider_consumer(Path::new(entry), Path::new(expected), namespace(ns)?)?;
    fs::create_dir(output)?;
    for (name, data) in [("consumer.rs", consumer), ("bridge.rs", bridge)] {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(output.join(name))?
            .write_all(data.as_bytes())?;
    }
    Ok(())
}

pub(super) fn emit_consumer_set(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    host()?;
    let [entry, output, descriptors @ ..] = args else {
        return Err(super::USAGE.into());
    };
    let output = Path::new(output);
    if descriptors.len() < 4 || descriptors.len() > 32 || !descriptors.len().is_multiple_of(2) {
        return Err("provide 2..=16 expected interface/namespace pairs".into());
    }
    if fs::symlink_metadata(output).is_ok() {
        return Err("provider consumer source output must be a new directory".into());
    }
    let providers = descriptors
        .as_chunks::<2>()
        .0
        .iter()
        .map(|[expected, ns]| Ok((PathBuf::from(expected), namespace(ns)?.to_owned())))
        .collect::<Result<Vec<_>, Box<dyn Error>>>()?;
    let (consumer, bridge, inventory) =
        durc::next::emit_provider_consumer_set(Path::new(entry), &providers)?;
    fs::create_dir(output)?;
    for (name, data) in [
        ("consumer.rs", consumer),
        ("bridge.rs", bridge),
        ("provider-exports.tsv", inventory),
    ] {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(output.join(name))?
            .write_all(data.as_bytes())?;
    }
    Ok(())
}
