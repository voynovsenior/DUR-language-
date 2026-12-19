//! Separate provider objects checked against canonical scalar contracts.
use std::{
    env,
    error::Error,
    ffi::{OsStr, OsString},
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::Command,
};

const MAX_OBJECT: usize = 8 * 1024 * 1024;

#[derive(Clone, Copy)]
enum Target {
    X64,
    Arm64,
    MacArm64,
    MacX64,
    WinX64,
}
impl Target {
    fn parse(name: &OsStr) -> Result<Self, Box<dyn Error>> {
        match name.to_str() {
            Some("linux-x86_64-gnu") => Ok(Self::X64),
            Some("linux-aarch64-gnu") => Ok(Self::Arm64),
            Some("macos-arm64") => Ok(Self::MacArm64),
            Some("macos-x64") => Ok(Self::MacX64),
            Some("windows-x64-msvc") => Ok(Self::WinX64),
            _ => Err("expected Linux GNU, macOS, or windows-x64-msvc provider target".into()),
        }
    }

    fn validate(self, bytes: &[u8], symbols: &[String]) -> Result<(), &'static str> {
        match self {
            Self::WinX64 => super::provider_coff::validate(bytes, symbols),
            Self::X64 => super::freestanding214::validate(bytes, 62, symbols),
            Self::Arm64 => super::freestanding214::validate(bytes, 183, symbols),
            Self::MacArm64 => {
                super::provider_macho::validate(bytes, super::provider_macho::Arch::Arm64, symbols)
            }
            Self::MacX64 => {
                super::provider_macho::validate(bytes, super::provider_macho::Arch::X64, symbols)
            }
        }
    }

    fn freestanding(self) -> &'static str {
        match self {
            Self::X64 => "x86_64-unknown-none",
            Self::Arm64 => "aarch64-unknown-none",
            Self::MacArm64 => "aarch64-apple-darwin",
            Self::MacX64 => "x86_64-apple-darwin",
            Self::WinX64 => "x86_64-pc-windows-msvc",
        }
    }
}

fn host() -> Result<Target, Box<dyn Error>> {
    if cfg!(all(
        target_os = "linux",
        target_env = "gnu",
        target_arch = "x86_64"
    )) {
        Ok(Target::X64)
    } else if cfg!(all(
        target_os = "linux",
        target_env = "gnu",
        target_arch = "aarch64"
    )) {
        Ok(Target::Arm64)
    } else if cfg!(all(target_os = "macos", target_arch = "aarch64")) {
        Ok(Target::MacArm64)
    } else if cfg!(all(target_os = "macos", target_arch = "x86_64")) {
        Ok(Target::MacX64)
    } else if cfg!(all(
        target_os = "windows",
        target_arch = "x86_64",
        target_env = "msvc"
    )) {
        Ok(Target::WinX64)
    } else {
        Err("provider builds require a supported Linux GNU, macOS, or Windows x64 MSVC host".into())
    }
}

fn select(args: &[OsString]) -> Result<(Target, &[OsString]), Box<dyn Error>> {
    match args {
        [flag, target, rest @ ..] if flag == "--target" => Ok((Target::parse(target)?, rest)),
        _ => Ok((host()?, args)),
    }
}

fn namespace(raw: &OsStr) -> Result<&str, Box<dyn Error>> {
    Ok(raw.to_str().ok_or("provider namespace must be ASCII")?)
}

fn object(path: &Path, target: Target, symbols: &[String]) -> Result<Vec<u8>, Box<dyn Error>> {
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_file() || metadata.len() > MAX_OBJECT as u64 {
        return Err("expected bounded regular provider object".into());
    }
    let mut bytes = Vec::new();
    fs::File::open(path)?
        .take(MAX_OBJECT as u64 + 1)
        .read_to_end(&mut bytes)?;
    target.validate(&bytes, symbols)?;
    Ok(bytes)
}

pub(super) fn verify(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    let (target, args) = select(args)?;
    let [expected, ns, path] = args else {
        return Err(super::USAGE.into());
    };
    let symbols = durc::next::expected_provider_symbols(Path::new(expected), namespace(ns)?)?;
    object(Path::new(path), target, &symbols)?;
    println!("OK (provider object verified)");
    Ok(())
}

pub(super) fn build(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    host()?;
    let (target, args) = select(args)?;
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
    let mut compiler = Command::new("rustc");
    if matches!(target, Target::X64 | Target::MacX64) {
        compiler.args(["-C", "no-redzone=yes"]);
    }
    let result = compiler
        .current_dir(&stage.0)
        .args([
            "--edition=2021",
            "--crate-type=lib",
            "--emit=obj",
            "--target",
            target.freestanding(),
            "--color=never",
            "--crate-name",
            &code.stem,
            "-C",
            "panic=abort",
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
            "provider object rustc failed ({}) for {}: {}",
            result.status,
            target.freestanding(),
            String::from_utf8_lossy(&result.stderr).trim_end()
        )
        .into());
    }
    let bytes = object(&stage.0.join("module.o"), target, &symbols)?;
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
