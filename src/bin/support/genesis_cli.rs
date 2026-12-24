//! The opt-in Genesis CLI is deliberately separate from established DUR VM and native profiles.
use durc::next::{genesis, genesis_llvm, genesis_morph};
use std::{
    fs,
    io::{self, Read, Write},
};

pub const USAGE: &str = "usage: dur-genesis check INPUT.dur|INPUT.durir | dur-genesis capabilities | dur-genesis ir INPUT.dur [--out NEW.durir] | dur-genesis convert INPUT.dur|INPUT.durir --to c|rust [--out NEW_FILE] | dur-genesis llvm INPUT.dur|INPUT.durir --target arm64-macos|arm64-linux|x86_64-linux [--out NEW.ll] | dur-genesis --version";

fn load(input: &str) -> Result<genesis::Module, String> {
    let path = std::path::Path::new(input);
    let ext = path
        .extension()
        .and_then(|v| v.to_str())
        .ok_or("expected .dur or .durir file")?;
    let limit = match ext {
        "dur" => 65_536,
        "durir" => 262_144,
        _ => return Err("expected .dur or .durir file".into()),
    };
    if !fs::metadata(path).map_err(|e| e.to_string())?.is_file() {
        return Err("Genesis requires a regular input file".into());
    }
    let mut bytes = Vec::new();
    fs::File::open(path)
        .map_err(|e| e.to_string())?
        .take((limit + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > limit {
        return Err("Genesis input too large".into());
    }
    let source = std::str::from_utf8(&bytes).map_err(|_| "Genesis input must be UTF-8")?;
    if ext == "dur" {
        genesis::lower(source)
    } else {
        genesis::decode(source)
    }
}

fn output(text: &str, path: Option<&str>) -> Result<(), String> {
    if let Some(path) = path {
        fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(path)
            .and_then(|mut f| f.write_all(text.as_bytes()))
            .map_err(|e| e.to_string())
    } else {
        io::stdout()
            .lock()
            .write_all(text.as_bytes())
            .map_err(|e| e.to_string())
    }
}

// Always admit the exact source or canonical wire before emitting anything. No external program is executed here.
pub fn run(args: &[String]) -> Result<(), String> {
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let (argv, out) = match args.as_slice() {
        [rest @ .., "--out", path] if !path.is_empty() => (rest, Some(*path)),
        x => (x, None),
    };
    let text = match argv {
        ["--version"] if out.is_none() => "DUR Genesis 3.0.0-dev (IR1/IR2/IR3 experimental)\n".to_owned(),
        ["--help" | "-h"] if out.is_none() => format!("{USAGE}\n"),
        ["check", input] if out.is_none() => {
            let module = load(input)?;
            let encoded = module.encode();
            format!("OK {} ({} functions; no machine certification)\n", encoded.lines().next().ok_or("missing IR profile")?, module.functions.len())
        }
        ["capabilities"] if out.is_none() => concat!(r#"{"stage":"experimental","formats":["DURIR 1 i64-checked","DURIR 2 i64-checked","DURIR 3 i64-checked"],"source":"signed int64; immutable locals; nonrecursive calls; checked add/sub/mul/neg; signed comparison and one terminal lazy conditional","export":["c","rust"],"llvm_targets":["arm64-macos","arm64-linux","x86_64-linux"],"machine_certification":"not provided by this CLI; separate limited Sentinel checker","universal_import":false,"native_m5_verified":false}"#, "\n").to_owned(),
        ["ir", input] => load(input)?.encode(),
        ["convert", input, "--to", target @ ("c" | "rust")] => {
            genesis_morph::emit(&load(input)?, target)?
        }
        ["llvm", input, "--target", target @ ("arm64-macos" | "arm64-linux" | "x86_64-linux")] => {
            genesis_llvm::emit(&load(input)?, target)?
        }
        _ => return Err(USAGE.to_owned()),
    };
    output(&text, out)
}
