#![forbid(unsafe_code)]
use std::{
    env,
    error::Error,
    ffi::{OsStr, OsString},
    fs::{self, DirBuilder},
    io::{self, Write},
    path::{Path, PathBuf},
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

const HOST_MANIFEST: &str = include_str!("../../runtime/host/Cargo.toml");
const HOST_LOCK: &str = include_str!("../../runtime/host/Cargo.lock");
const VERSION: &str = "DUR Next 1.4.1-dev";
const USAGE: &str = "usage: dur-next --version | check FILE.dur | check-json FILE.dur | emit-rust FILE.dur | export-rust FILE.dur NEW_DIR | build FILE.dur OUTPUT | run FILE.dur | package [check|check-json|run] DIR | package [build|export-rust] DIR OUTPUT";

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

fn compile(stage: &Stage, generated: &str) -> Result<PathBuf, Box<dyn Error>> {
    if generated.contains("\nmod dur_host {\n") {
        return compile_with_host(stage, generated);
    }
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

fn project_files(root: &Path, generated: &str) -> io::Result<()> {
    let source_dir = root.join("src");
    fs::create_dir(&source_dir)?;
    for (path, text) in [
        (source_dir.join("main.rs"), generated),
        (root.join("Cargo.toml"), HOST_MANIFEST),
        (root.join("Cargo.lock"), HOST_LOCK),
    ] {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(path)?
            .write_all(text.as_bytes())?;
    }
    Ok(())
}

fn cargo_command(stage: &Stage, verb: &str, target: &Path) -> Command {
    let mut command = Command::new("cargo");
    command
        .current_dir(&stage.0)
        .args([verb, "--release", "--locked", "--quiet", "--target-dir"])
        .arg(target)
        .env_remove("CARGO_BUILD_TARGET")
        .env_remove("CARGO_TARGET_DIR")
        .env_remove("RUSTC")
        .env_remove("RUSTC_WRAPPER")
        .env_remove("RUSTC_WORKSPACE_WRAPPER")
        .env_remove("CARGO_ENCODED_RUSTFLAGS")
        .env_remove("RUSTFLAGS");
    command
}

fn verify_ownership(generated: &str) -> Result<(), String> {
    if !generated.contains("\n// DUR: native ownership\n") {
        return Ok(());
    }
    let stage = Stage::new(&env::temp_dir()).map_err(|e| e.to_string())?;
    project_files(&stage.0, generated).map_err(|e| e.to_string())?;
    let result = cargo_command(&stage, "check", &stage.0.join("target"))
        .arg("--color=never")
        .output()
        .map_err(|e| format!("could not start host Cargo for ownership checking: {e}"))?;
    if result.status.success() {
        return Ok(());
    }
    let text = String::from_utf8_lossy(&result.stderr);
    // Keep diagnostics bounded, and do not claim a type error when Cargo itself
    // failed to load a dependency/toolchain.
    let first: String = text.chars().take(16384).collect();
    Err(format!(
        "native ownership verification failed:\n{}",
        first.trim_end()
    ))
}

fn check_entry(path: &Path) -> Result<(), String> {
    let code = durc::next::emit_rust_file(path)?;
    verify_ownership(&code)
}

fn export(source: &OsStr, dest: &OsStr) -> Result<(), Box<dyn Error>> {
    let generated = durc::next::emit_rust_file(Path::new(source))?;
    verify_ownership(&generated)?;
    let path = Path::new(dest);
    fs::create_dir(path).map_err(|e| format!("export requires a new directory: {e}"))?;
    project_files(path, &generated)?;
    Ok(())
}

fn compile_with_host(stage: &Stage, generated: &str) -> Result<PathBuf, Box<dyn Error>> {
    project_files(&stage.0, generated)?;
    let target = stage.0.join("target");
    // Run in a private temp directory, not beside the user source (where Cargo
    // would discover a project-controlled .cargo/config.toml).
    let status = cargo_command(stage, "build", &target)
        .status()
        .map_err(|e| format!("could not start host Cargo: {e}; install Rust with rustup"))?;
    if !status.success() {
        return Err(format!("host Cargo failed ({status}); on first host build the locked dependencies must be available to Cargo").into());
    }
    Ok(target.join("release").join(if cfg!(windows) {
        "dur_program.exe"
    } else {
        "dur_program"
    }))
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
    let generated = durc::next::emit_rust_file(Path::new(source))?;
    let parent = path
        .parent()
        .filter(|x| !x.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let compilation = Stage::new(&env::temp_dir())?;
    let executable = compile(&compilation, &generated)?;
    let publication = Stage::new(parent)?;
    let staged = publication
        .0
        .join(if cfg!(windows) { "ready.exe" } else { "ready" });
    fs::copy(executable, &staged)?;
    // Stage alongside the requested path, so a hard link publishes the
    // complete native file atomically without overwriting an existing entry.
    fs::hard_link(staged, path)
        .map_err(|e| format!("could not publish output; target was not overwritten: {e}"))?;
    Ok(())
}

fn execute(source: &OsStr) -> Result<(), Box<dyn Error>> {
    let generated = durc::next::emit_rust_file(Path::new(source))?;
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
        [cmd, op, dir] if cmd == "package" && op == "check" => {
            let entry = durc::next::package_entry(Path::new(dir))?;
            check_entry(&entry)?;
            println!("OK");
        }
        [cmd, op, dir] if cmd == "package" && op == "check-json" => {
            let (report, good) = match durc::next::package_entry(Path::new(dir)) {
                Ok(entry) => durc::next::diagnostic_report(check_entry(&entry)),
                Err(message) => durc::next::diagnostic_report(Err(message)),
            };
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, op, dir] if cmd == "package" && op == "run" => {
            let entry = durc::next::package_entry(Path::new(dir))?;
            execute(entry.as_os_str())?;
        }
        [cmd, op, dir, output] if cmd == "package" && op == "build" => {
            let entry = durc::next::package_entry(Path::new(dir))?;
            build(entry.as_os_str(), output)?;
        }
        [cmd, op, dir, output] if cmd == "package" && op == "export-rust" => {
            let entry = durc::next::package_entry(Path::new(dir))?;
            export(entry.as_os_str(), output)?;
        }
        [cmd, file] if cmd == "check" => {
            check_entry(Path::new(file))?;
            println!("OK");
        }
        [cmd, file] if cmd == "check-json" => {
            let (report, good) = durc::next::diagnostic_report(check_entry(Path::new(file)));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "emit-rust" => {
            io::stdout().write_all(durc::next::emit_rust_file(Path::new(file))?.as_bytes())?;
        }
        [cmd, file, output] if cmd == "export-rust" => export(file, output)?,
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
