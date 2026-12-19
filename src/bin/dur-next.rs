#![forbid(unsafe_code)]
use std::{
    env,
    error::Error,
    ffi::{OsStr, OsString},
    fs::{self, DirBuilder, File},
    io::{self, Read, Write},
    path::{Path, PathBuf},
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

const LIMIT: u64 = 65_536;
const VERSION: &str = "DUR Next 0.2.0-alpha.1";
const USAGE: &str = "usage: dur-next --version | check FILE.dur | emit-rust FILE.dur | build FILE.dur OUTPUT | run FILE.dur";

struct Stage(PathBuf);

impl Stage {
    fn new(parent: &Path) -> io::Result<Self> {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let mut builder = DirBuilder::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        for number in 0..1024 {
            let path = parent.join(format!(".dur-next-{}-{nonce}-{number}", process::id()));
            match builder.create(&path) {
                Ok(()) => return Ok(Self(path)),
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
                Err(e) => return Err(e),
            }
        }
        Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            "could not allocate build directory",
        ))
    }
}

impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn read_source(path: &OsStr) -> Result<String, Box<dyn Error>> {
    let source_file = File::open(path)?;
    if !source_file.metadata()?.is_file() {
        return Err("expected a regular source file".into());
    }
    let mut bytes = vec![];
    source_file.take(LIMIT + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > LIMIT {
        return Err("source is larger than 65,536 bytes".into());
    }
    Ok(String::from_utf8(bytes)?)
}

fn compile(stage: &Stage, generated: &str) -> Result<PathBuf, Box<dyn Error>> {
    let input = stage.0.join("program.rs");
    let output = stage.0.join(if cfg!(windows) {
        "program.exe"
    } else {
        "program"
    });
    fs::write(&input, generated)?;
    let status = Command::new("rustc")
        .args([
            "--edition=2021",
            "--crate-name",
            "dur_program",
            "-C",
            "opt-level=1",
            "-C",
            "overflow-checks=yes",
        ])
        .arg(&input)
        .arg("-o")
        .arg(&output)
        .status()
        .map_err(|e| format!("could not start host rustc: {e}; install Rust with rustup"))?;
    if !status.success() {
        return Err(format!("host rustc failed ({status})").into());
    }
    Ok(output)
}

fn build(source: &OsStr, output: &OsStr) -> Result<(), Box<dyn Error>> {
    let path = Path::new(output);
    if path.file_name().is_none() {
        return Err("expected an output filename".into());
    }
    if cfg!(windows)
        && !path
            .extension()
            .is_some_and(|x| x.eq_ignore_ascii_case("exe"))
    {
        return Err("use a .exe output name on Windows".into());
    }
    if fs::symlink_metadata(path).is_ok() {
        return Err("output already exists (not overwritten)".into());
    }
    let generated = durc::next::emit_rust(&read_source(source)?)?;
    let parent = path
        .parent()
        .filter(|x| !x.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let stage = Stage::new(parent)?;
    let executable = compile(&stage, &generated)?;
    // Source and destination are on the same filesystem. A hard link publishes
    // the complete checked executable atomically and fails if anything is there.
    fs::hard_link(executable, path)
        .map_err(|e| format!("could not publish output; target was not overwritten: {e}"))?;
    Ok(())
}

fn execute(source: &OsStr) -> Result<(), Box<dyn Error>> {
    let generated = durc::next::emit_rust(&read_source(source)?)?;
    let stage = Stage::new(&env::temp_dir())?;
    let executable = compile(&stage, &generated)?;
    let status = Command::new(executable).status()?;
    if !status.success() {
        return Err(format!("program failed ({status})").into());
    }
    Ok(())
}

fn run(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    match args {
        [cmd] if cmd == "--version" => println!("{VERSION}"),
        [cmd] if cmd == "--help" || cmd == "-h" => println!("{USAGE}"),
        [cmd, file] if cmd == "check" => {
            durc::next::check(&read_source(file)?)?;
            println!("OK");
        }
        [cmd, file] if cmd == "emit-rust" => {
            io::stdout().write_all(durc::next::emit_rust(&read_source(file)?)?.as_bytes())?;
        }
        [cmd, file, output] if cmd == "build" => build(file, output)?,
        [cmd, file] if cmd == "run" => execute(file)?,
        _ => return Err(USAGE.into()),
    }
    Ok(())
}

fn main() {
    if let Err(e) = run(&env::args_os().skip(1).collect::<Vec<_>>()) {
        eprintln!("DUR Next: {e}");
        process::exit(1);
    }
}
