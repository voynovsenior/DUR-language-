#![forbid(unsafe_code)]
#[path = "support/c_abi214.rs"]
mod c_abi214;
#[path = "support/freestanding214.rs"]
mod freestanding214;
#[path = "support/profile214.rs"]
mod profile214;
#[path = "support/provider_coff.rs"]
mod provider_coff;
#[path = "support/provider_macho.rs"]
mod provider_macho;
#[path = "support/provider_object.rs"]
mod provider_object;
use profile214::Profile;
use std::{
    borrow::Cow,
    collections::BTreeSet,
    env,
    error::Error,
    ffi::{OsStr, OsString},
    fs::{self, DirBuilder},
    io::{self, BufRead, Read, Write},
    path::{Path, PathBuf},
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

const HOST_MANIFEST: &str = include_str!("../../runtime/host/Cargo.toml");
const HOST_LOCK: &str = include_str!("../../runtime/host/Cargo.lock");
const USAGE: &str = "usage: dur-next --version | --suite-version | --protocol-json | --workspace-import-policy-v1 | emit-interface PROVIDER.dur | build-interface-object [--target TARGET] PROVIDER.dur EXPECTED.duri NAMESPACE NEW_DIR | verify-interface-object [--target TARGET] EXPECTED.duri NAMESPACE OBJECT.o | emit-provider-consumer ENTRY.dur EXPECTED.duri NAMESPACE NEW_DIR | emit-provider-consumer-set ENTRY.dur NEW_DIR EXPECTED.duri NAMESPACE [EXPECTED NAMESPACE ...] | verify-interface PROVIDER.dur EXPECTED.duri | check-with-interfaces FILE.dur EXPECTED.duri SUPPLIED.duri [EXPECTED SUPPLIED ...] | check FILE.dur | check-deterministic FILE.dur | check-deterministic-json FILE.dur | check-json FILE.dur | check-metrics-json FILE.dur | plan-native-json FILE.dur | check-overlay-json FILE.dur | check-project-overlay-json FILE.dur | check-batch-json FILE.dur [FILE.dur ...] | check-session FILE.dur | fmt [--check] FILE.dur | fmt --stdin | emit-rust FILE.dur | emit-rust-deterministic FILE.dur | emit-asm-x86_64-linux FILE.dur | build-direct FILE.dur OUTPUT | emit-direct-c11 FILE.dur | build-direct-c11 FILE.dur OUTPUT | export-rust FILE.dur NEW_DIR | build-c [--profile debug|speed|size] FILE.dur NAMESPACE NEW_DIR | build-c-word [--profile debug|speed|size] FILE.dur NAMESPACE NEW_DIR | build-c-records [--profile debug|speed|size] FILE.dur NAMESPACE NEW_DIR | build-freestanding --target <x86_64-unknown-none|aarch64-unknown-none> FILE.dur NAMESPACE NEW_DIR | build[-deterministic] [--profile debug|speed|size] FILE.dur OUTPUT | build-batch [--profile debug|speed|size] FILE.dur OUTPUT [FILE.dur OUTPUT ...] | run-batch [--profile debug|speed|size] FILE.dur [FILE.dur ...] | run[-deterministic] [--profile debug|speed|size] FILE.dur | package [check|check-deterministic|check-deterministic-json|check-json|plan-native-json] DIR | package run[-deterministic] [--profile debug|speed|size] DIR | package build[-deterministic] [--profile debug|speed|size] DIR OUTPUT | package export-rust DIR OUTPUT";

struct Stage(PathBuf);

impl Stage {
    fn new(parent: &Path) -> io::Result<Self> {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let builder = DirBuilder::new();
        #[cfg(unix)]
        let builder = {
            use std::os::unix::fs::DirBuilderExt;
            let mut builder = builder;
            builder.mode(0o700);
            builder
        };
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

fn compile(stage: &Stage, generated: &str, profile: Profile) -> Result<PathBuf, Box<dyn Error>> {
    if generated.contains("\nmod dur_host {\n") {
        return compile_with_host(stage, generated, profile);
    }
    let input = stage.0.join("program.rs");
    let output = stage.0.join(if cfg!(windows) {
        "program.exe"
    } else {
        "program"
    });
    fs::write(&input, generated)?;
    let mut rustc = Command::new("rustc");
    rustc.args(["--edition=2021", "--crate-name", "dur_program"]);
    profile.rustc(&mut rustc);
    let status = rustc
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
    project_files_named(root, generated, "dur_program")
}

fn project_files_named(root: &Path, generated: &str, name: &str) -> io::Result<()> {
    let source_dir = root.join("src");
    fs::create_dir(&source_dir)?;
    let template = |text: &'static str| {
        if name == "dur_program" {
            Cow::Borrowed(text)
        } else {
            // 'name' is derived from a bounded job index, never a user path.
            Cow::Owned(text.replacen("name = \"dur_program\"", &format!("name = \"{name}\""), 1))
        }
    };
    let manifest = template(HOST_MANIFEST);
    let lock = template(HOST_LOCK);
    for (path, text) in [
        (source_dir.join("main.rs"), generated),
        (root.join("Cargo.toml"), manifest.as_ref()),
        (root.join("Cargo.lock"), lock.as_ref()),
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

fn check_session(
    entry: &Path,
    input: &mut impl BufRead,
    output: &mut impl Write,
) -> Result<(), Box<dyn Error>> {
    const MAX_REQUEST_BYTES: u64 = 16;
    const MAX_REQUESTS: usize = 4096;
    let mut session = durc::next::CheckSession::default();
    let mut line = Vec::new();
    for index in 0..=MAX_REQUESTS {
        line.clear();
        let count = Read::by_ref(input)
            .take(MAX_REQUEST_BYTES)
            .read_until(b'\n', &mut line)?;
        if count == 0 {
            return Ok(());
        }
        if index == MAX_REQUESTS {
            return Err("check-session: request limit (4096)".into());
        }
        let ((report, _passed), stats) = if matches!(line.as_slice(), b"check\n" | b"check\r\n") {
            session.check_json(entry)
        } else if let Some(size) = line.strip_prefix(b"overlay ").and_then(|s| s.strip_suffix(b"\n")) {
            if size.is_empty() || size[0] == b'0' || !size.iter().all(u8::is_ascii_digit) {
                return Err("check-session: expected a canonical overlay frame length".into());
            }
            let size: usize = std::str::from_utf8(size)?.parse()?;
            if size > durc::next::MAX_PROJECT_OVERLAY_FRAME_BYTES {
                return Err("check-session: overlay frame byte limit".into());
            }
            let mut frame = Read::by_ref(input).take(size as u64);
            let result = session.check_project_overlays_json(entry, &mut frame);
            io::copy(&mut frame, &mut io::sink())?;
            if frame.limit() != 0 {
                return Err("check-session: truncated overlay frame".into());
            }
            result
        } else {
            return Err("check-session: expected one check line".into());
        };
        writeln!(
            output,
            "{{\"schema\":1,\"cache\":{{\"hits\":{},\"misses\":{},\"files\":{},\"source_bytes\":{}}},\"report\":{report}}}",
            stats.hits, stats.misses, stats.retained_files, stats.retained_source_bytes,
        )?;
        output.flush()?;
    }
    unreachable!("request limit exits loop")
}

const MAX_CHECK_BATCH_ENTRIES: usize = 32;

fn check_batch_json(entries: &[OsString], output: &mut impl Write) -> io::Result<bool> {
    if !(1..=MAX_CHECK_BATCH_ENTRIES).contains(&entries.len()) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "check-batch-json requires 1..=32 entry files",
        ));
    }
    let mut reports = Vec::with_capacity(entries.len());
    let mut accepted = true;
    let mut session = durc::next::CheckSession::default();
    for entry in entries {
        let ((report, success), _) = session.check_json(Path::new(entry));
        reports.push(report);
        accepted &= success;
    }
    writeln!(
        output,
        "{{\"schema\":1,\"ok\":{accepted},\"reports\":[{}]}}",
        reports.join(",")
    )?;
    output.flush()?;
    Ok(accepted)
}

fn format_input(input: impl Read) -> Result<(String, String), Box<dyn Error>> {
    const MAX_SOURCE_BYTES: u64 = 65_536;
    let mut bytes = Vec::new();
    input.take(MAX_SOURCE_BYTES + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > MAX_SOURCE_BYTES {
        return Err("fmt: source byte limit (65536)".into());
    }
    let source = String::from_utf8(bytes)?;
    let formatted = durc::next::format_source(&source)?;
    Ok((source, formatted))
}

fn format_file(path: &Path, verify: bool) -> Result<(), Box<dyn Error>> {
    if !fs::metadata(path)?.is_file() {
        return Err("fmt expects a regular DUR source file".into());
    }
    let file = fs::File::open(path)?;
    if !file.metadata()?.is_file() {
        return Err("fmt expects a regular DUR source file".into());
    }
    let (source, formatted) = format_input(file)?;
    if verify {
        if formatted != source {
            return Err(format!("{}: formatting differs", path.display()).into());
        }
    } else {
        io::stdout().write_all(formatted.as_bytes())?;
    }
    Ok(())
}

fn check_entry(path: &Path) -> Result<(), String> {
    durc::next::check_file(path)
}

fn export(source: &OsStr, dest: &OsStr) -> Result<(), Box<dyn Error>> {
    let generated = durc::next::emit_rust_file(Path::new(source))?;
    let path = Path::new(dest);
    fs::create_dir(path).map_err(|e| format!("export requires a new directory: {e}"))?;
    project_files(path, &generated)?;
    Ok(())
}

fn compile_with_host(
    stage: &Stage,
    generated: &str,
    profile: Profile,
) -> Result<PathBuf, Box<dyn Error>> {
    compile_with_host_target(
        stage,
        generated,
        profile,
        &stage.0.join("target"),
        "dur_program",
    )
}

fn compile_with_host_target(
    stage: &Stage,
    generated: &str,
    profile: Profile,
    target: &Path,
    name: &str,
) -> Result<PathBuf, Box<dyn Error>> {
    project_files_named(&stage.0, generated, name)?;
    // Run in a private temp directory, not beside the user source (where Cargo
    // would discover a project-controlled .cargo/config.toml).
    let mut cargo = cargo_command(stage, "build", target);
    profile.cargo(&mut cargo);
    let status = cargo
        .status()
        .map_err(|e| format!("could not start host Cargo: {e}; install Rust with rustup"))?;
    if !status.success() {
        return Err(format!("host Cargo failed ({status}); on first host build the locked dependencies must be available to Cargo").into());
    }
    Ok(target
        .join("release")
        .join(format!("{name}{}", env::consts::EXE_SUFFIX)))
}

#[derive(Clone, Copy)]
enum InputProfile {
    General,
    Deterministic,
}

impl InputProfile {
    fn emit(self, source: &Path) -> Result<String, String> {
        match self {
            Self::General => durc::next::emit_rust_file(source),
            Self::Deterministic => durc::next::emit_deterministic_rust_file(source),
        }
    }
}

fn existing_output_check(path: &Path) -> Result<(), Box<dyn Error>> {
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
    Ok(())
}

fn output_parent(path: &Path) -> &Path {
    path.parent()
        .filter(|x| !x.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."))
}

fn publish_executable(executable: &Path, path: &Path) -> Result<(), Box<dyn Error>> {
    let parent = output_parent(path);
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

fn build(
    source: &OsStr,
    output: &OsStr,
    profile: Profile,
    input_profile: InputProfile,
) -> Result<(), Box<dyn Error>> {
    let path = Path::new(output);
    existing_output_check(path)?;
    let generated = input_profile.emit(Path::new(source))?;
    let compilation = Stage::new(&env::temp_dir())?;
    let executable = compile(&compilation, &generated, profile)?;
    publish_executable(&executable, path)
}

const MAX_BATCH_BUILDS: usize = 64;

fn build_batch(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    let (profile, args) = Profile::select(args)?;
    let (pairs, remainder) = args.as_chunks::<2>();
    if pairs.is_empty() || !remainder.is_empty() || pairs.len() > MAX_BATCH_BUILDS {
        return Err("build-batch requires between 1 and 64 SOURCE OUTPUT pairs".into());
    }
    let mut used = BTreeSet::new();
    for pair in pairs {
        let path = Path::new(&pair[1]);
        existing_output_check(path)?;
        let identity = fs::canonicalize(output_parent(path))?.join(path.file_name().unwrap());
        if !used.insert(identity) {
            return Err("build-batch output path repeated".into());
        }
    }
    let session = Stage::new(&env::temp_dir())?;
    let target = session.0.join("target");
    for (index, pair) in pairs.iter().enumerate() {
        (|| -> Result<(), Box<dyn Error>> {
            let path = Path::new(&pair[1]);
            existing_output_check(path)?;
            let generated = InputProfile::General.emit(Path::new(&pair[0]))?;
            let stage = Stage::new(&session.0)?;
            let executable =
                compile_batch_item(&stage, &generated, profile, &target, index)?;
            publish_executable(&executable, path)
        })()
        .map_err(|error| format!("build-batch item {}: {error}", index + 1))?;
    }
    Ok(())
}

fn compile_batch_item(
    stage: &Stage,
    generated: &str,
    profile: Profile,
    target: &Path,
    index: usize,
) -> Result<PathBuf, Box<dyn Error>> {
    if generated.contains("\nmod dur_host {\n") {
        // A distinct, compiler-owned package target for each job prevents
        // accidentally reusing another program's artifact. Cargo reuses
        // pinned dependencies only inside this one private invocation.
        compile_with_host_target(stage, generated, profile, target, &format!("dur_batch_{index:02}"))
    } else {
        compile(stage, generated, profile)
    }
}

fn run_batch(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    const MAX_GENERATED_BYTES: usize = 64 * 1024 * 1024;
    let (profile, sources) = Profile::select(args)?;
    if sources.is_empty() || sources.len() > MAX_BATCH_BUILDS {
        return Err("run-batch requires between 1 and 64 source files".into());
    }
    let session = Stage::new(&env::temp_dir())?;
    let target = session.0.join("target");
    let mut total = 0usize;
    let mut stages = Vec::new();
    for (index, path) in sources.iter().enumerate() {
        (|| -> Result<(), Box<dyn Error>> {
            let code = InputProfile::General.emit(Path::new(path))?;
            total = total.checked_add(code.len())
                .filter(|&size| size <= MAX_GENERATED_BYTES)
                .ok_or("run-batch: generated source limit (64 MiB total)")?;
            let stage = Stage::new(&session.0)?;
            fs::write(stage.0.join("input.rs"), code)?;
            stages.push(stage);
            Ok(())
        })()
        .map_err(|error| format!("run-batch item {}: {error}", index + 1))?;
    }
    let mut executables = Vec::new();
    for (index, stage) in stages.iter().enumerate() {
        (|| -> Result<(), Box<dyn Error>> {
            let code = fs::read_to_string(stage.0.join("input.rs"))?;
            executables.push(compile_batch_item(stage, &code, profile, &target, index)?);
            Ok(())
        })()
        .map_err(|error| format!("run-batch item {}: {error}", index + 1))?;
    }
    // Complete preparation before starting any program. Execute in the
    // requested order, with fresh program-local runtime state and budgets.
    for (index, executable) in executables.iter().enumerate() {
        launch(executable).map_err(|error| format!("run-batch item {}: {error}", index + 1))?;
    }
    Ok(())
}

fn execute(
    source: &OsStr,
    profile: Profile,
    input_profile: InputProfile,
) -> Result<(), Box<dyn Error>> {
    let generated = input_profile.emit(Path::new(source))?;
    let stage = Stage::new(&env::temp_dir())?;
    let executable = compile(&stage, &generated, profile)?;
    launch(&executable)
}

fn launch(executable: &Path) -> Result<(), Box<dyn Error>> {
    let status = Command::new(executable).status()?;
    if !status.success() {
        // ExitStatus::Display says "exit code" on Windows and "exit
        // status" elsewhere. Use one CLI spelling for numeric exits;
        // keep the host description for abnormal termination by signal.
        let result = status
            .code()
            .map_or_else(|| status.to_string(), |code| format!("exit status: {code}"));
        return Err(format!("program failed ({result})").into());
    }
    Ok(())
}

fn build_direct(source: &Path, output: &Path) -> Result<(), Box<dyn Error>> {
    if !cfg!(all(target_os = "linux", target_arch = "x86_64", target_env = "gnu")) {
        return Err("build-direct requires a GNU/Linux x86-64 host".into());
    }
    existing_output_check(output)?;
    let generated = durc::next::emit_direct_x86_64_linux_file(source)?;
    let stage = Stage::new(&env::temp_dir())?;
    let assembly = stage.0.join("program.s");
    let executable = stage.0.join("program");
    fs::write(&assembly, generated)?;
    let status = Command::new("cc")
        .current_dir(&stage.0)
        .env("LC_ALL", "C")
        .arg(&assembly)
        .args(["-Wl,-z,noexecstack", "-o"])
        .arg(&executable)
        .status()
        .map_err(|why| format!("could not start the system assembler/linker driver: {why}"))?;
    if !status.success() {
        return Err(format!("system assembler/linker failed ({status})").into());
    }
    publish_executable(&executable, output)
}

fn build_direct_c11(source: &Path, output: &Path) -> Result<(), Box<dyn Error>> {
    existing_output_check(output)?;
    let generated = durc::next::emit_direct_c11_file(source)?;
    let stage = Stage::new(&env::temp_dir())?;
    let input = stage.0.join("program.c");
    let executable = stage.0.join(format!("program{}", env::consts::EXE_SUFFIX));
    fs::write(&input, generated)?;
    let mut command;
    if cfg!(windows) {
        command = Command::new("cl.exe");
        let mut executable_flag = OsString::from("/Fe");
        executable_flag.push(&executable);
        let mut object_flag = OsString::from("/Fo");
        object_flag.push(stage.0.join("program.obj"));
        command.args(["/nologo", "/TC", "/std:c11", "/O2"])
            .arg(executable_flag).arg(object_flag).arg(&input);
    } else {
        command = Command::new("cc");
        command.args(["-std=c11", "-O2"]).arg(&input).arg("-o").arg(&executable);
    }
    let built = command.current_dir(&stage.0).env("LC_ALL", "C").output()
        .map_err(|why| format!("could not start the system C11 driver: {why}"))?;
    if !built.status.success() {
        return Err(format!("system C11 driver failed ({}): {}{}", built.status,
            String::from_utf8_lossy(&built.stdout), String::from_utf8_lossy(&built.stderr)).into());
    }
    publish_executable(&executable, output)
}

enum CBuildMode {
    Scalar,
    Word,
    Records,
}

fn build_c(args: &[OsString], mode: CBuildMode) -> Result<(), Box<dyn Error>> {
    let (profile, rest) = Profile::select(args)?;
    let [source, namespace, output] = rest else {
        return Err(USAGE.into());
    };
    let target = c_abi214::Target::host().ok_or(
        "C ABI v1 currently targets Linux x86_64 GNU, macOS ARM64/x86_64, and Windows x64 MSVC",
    )?;
    let namespace = namespace
        .to_str()
        .ok_or("C ABI v1 namespace must be ASCII")?;
    let output = Path::new(output);
    if fs::symlink_metadata(output).is_ok() {
        return Err("build-c requires a new output directory (not overwritten)".into());
    }
    let source = Path::new(source);
    let library = match mode {
        CBuildMode::Scalar => durc::next::emit_c_abi_file(source, namespace)?,
        CBuildMode::Word => durc::next::emit_word_c_abi_file(source, namespace)?,
        CBuildMode::Records => durc::next::emit_record_c_abi_file(source, namespace)?,
    };
    let stage = Stage::new(&env::temp_dir())?;
    let input = stage.0.join("library.rs");
    let response_name = format!("{}.link.rsp", library.stem);
    let archive_name = target.archive(&library.stem);
    let header_name = format!("{}.h", library.stem);
    let manifest_name = format!("{}.abi.json", library.stem);
    let manifest =
        library.layout_manifest(target.triple(), &archive_name, &header_name, &response_name);
    let archive = stage.0.join(&archive_name);
    fs::write(&input, library.rust)?;
    let mut rustc = Command::new("rustc");
    rustc.args([
        "--edition=2021",
        "--crate-type=staticlib",
        "--crate-name",
        &library.stem,
        "--target",
        target.triple(),
        "--color=never",
        "--print=native-static-libs",
        "-C",
        "panic=unwind",
    ]);
    if target == c_abi214::Target::WindowsX64Msvc {
        rustc.args(["-C", "target-feature=-crt-static"]); // C callers use /MD.
    }
    profile.rustc(&mut rustc);
    let compiled = rustc
        .arg(&input)
        .arg("-o")
        .arg(&archive)
        .env("LC_ALL", "C")
        .output()
        .map_err(|e| format!("could not start host rustc: {e}; install Rust with rustup"))?;
    let compiler_diagnostics = String::from_utf8_lossy(&compiled.stderr);
    if !compiled.status.success() {
        return Err(format!(
            "host rustc failed ({}): {}",
            compiled.status,
            compiler_diagnostics.trim_end()
        )
        .into());
    }
    let response = c_abi214::link_response(target, &compiler_diagnostics)?;
    let mut built_archive = fs::File::open(archive)?;
    // Reserve the destination, never replacing an existing entry, only after
    // the archive was built successfully.
    fs::create_dir(output)?;
    let mut header = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(output.join(header_name))?;
    header.write_all(library.header.as_bytes())?;
    fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(output.join(response_name))?
        .write_all(response.as_bytes())?;
    let mut archive_output = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(output.join(archive_name))?;
    io::copy(&mut built_archive, &mut archive_output)?;
    fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(output.join(manifest_name))?
        .write_all(manifest.as_bytes())?;
    Ok(())
}

fn is_native_op(op: &OsStr) -> bool {
    matches!(
        op.to_str(),
        Some("run" | "build" | "run-deterministic" | "build-deterministic")
    )
}

fn native_command(op: &OsStr, args: &[OsString], package: bool) -> Result<(), Box<dyn Error>> {
    let (profile, rest) = Profile::select(args)?;
    let (build_requested, input_profile) = match op.to_str() {
        Some("run") => (false, InputProfile::General),
        Some("build") => (true, InputProfile::General),
        Some("run-deterministic") => (false, InputProfile::Deterministic),
        Some("build-deterministic") => (true, InputProfile::Deterministic),
        _ => return Err(USAGE.into()),
    };
    let (source, output) = match rest {
        [source] if !build_requested => (source, None),
        [source, output] if build_requested => (source, Some(output)),
        _ => return Err(USAGE.into()),
    };
    let entry = if package {
        durc::next::package_entry(Path::new(source))?
    } else {
        PathBuf::from(source)
    };
    match output {
        Some(output) => build(entry.as_os_str(), output, profile, input_profile),
        None => execute(entry.as_os_str(), profile, input_profile),
    }
}

fn run(args: &[OsString]) -> Result<(), Box<dyn Error>> {
    match args {
        [cmd] if cmd == "--version" => println!("DUR Next {}", durc::SUITE_VERSION),
        [cmd] if cmd == "--suite-version" => println!("{}", durc::SUITE_VERSION),
        [cmd] if cmd == "--workspace-import-policy-v1" => println!("dur-workspace-imports-v1"),
        [cmd] if cmd == "--protocol-json" => {
            println!(
                "{}",
                durc::protocol::describe(durc::protocol::CliTool::Next)
            );
        }
        [cmd] if cmd == "--help" || cmd == "-h" => println!("{USAGE}"),
        [cmd, rest @ ..] if cmd == "build-interface-object" => provider_object::build(rest)?,
        [cmd, rest @ ..] if cmd == "verify-interface-object" => provider_object::verify(rest)?,
        [cmd, rest @ ..] if cmd == "emit-provider-consumer" => {
            provider_object::emit_consumer(rest)?
        }
        [cmd, rest @ ..] if cmd == "emit-provider-consumer-set" => {
            provider_object::emit_consumer_set(rest)?
        }
        [cmd, provider] if cmd == "emit-interface" => {
            let artifact = durc::next::emit_interface(Path::new(provider))?;
            io::stdout().write_all(artifact.as_bytes())?;
        }
        [cmd, provider, expected] if cmd == "verify-interface" => {
            durc::next::verify_interface(Path::new(provider), Path::new(expected))?;
            println!("OK (provider interface verified)");
        }
        [cmd, entry, pairs @ ..] if cmd == "check-with-interfaces" => {
            let pairs: Vec<_> = pairs.iter().map(PathBuf::from).collect();
            durc::next::check_with_interfaces(Path::new(entry), &pairs)?;
            println!("OK (interface check only)");
        }
        [cmd, file] if cmd == "check-deterministic" => {
            durc::next::check_deterministic_file(Path::new(file))?;
            println!("OK");
        }
        [cmd, op, dir] if cmd == "package" && op == "check-deterministic" => {
            let entry = durc::next::package_entry(Path::new(dir))?;
            durc::next::check_deterministic_file(&entry)?;
            println!("OK");
        }
        [cmd, op, dir] if cmd == "package" && op == "check" => {
            let entry = durc::next::package_entry(Path::new(dir))?;
            check_entry(&entry)?;
            println!("OK");
        }
        [cmd, op, dir] if cmd == "package" && op == "check-json" => {
            let (report, good) = durc::next::check_json_package(Path::new(dir));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, op, rest @ ..] if cmd == "package" && is_native_op(op) => {
            native_command(op, rest, true)?;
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
            let (report, good) = durc::next::check_json_file(Path::new(file));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "check-deterministic-json" => {
            let (report, good) = durc::next::check_deterministic_json_file(Path::new(file));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, op, dir] if cmd == "package" && op == "check-deterministic-json" => {
            let (report, good) = durc::next::check_deterministic_json_package(Path::new(dir));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "check-metrics-json" => {
            let (report, good) = durc::next::check_metrics_json(Path::new(file));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "plan-native-json" => {
            let (report, good) = durc::next::plan_native_json_file(Path::new(file));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, op, dir] if cmd == "package" && op == "plan-native-json" => {
            let (report, good) = durc::next::plan_native_json_package(Path::new(dir));
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "check-overlay-json" => {
            let (report, good) = durc::next::check_json_overlay(Path::new(file), io::stdin().lock());
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "check-project-overlay-json" => {
            let (report, good) =
                durc::next::check_project_overlays_json(Path::new(file), io::stdin().lock());
            println!("{report}");
            if !good {
                process::exit(1);
            }
        }
        [cmd, entries @ ..] if cmd == "check-batch-json" => {
            if !check_batch_json(entries, &mut io::stdout().lock())? {
                process::exit(1);
            }
        }
        [cmd, file] if cmd == "check-session" => {
            check_session(
                Path::new(file),
                &mut io::stdin().lock(),
                &mut io::stdout().lock(),
            )?;
        }
        [cmd, flag] if cmd == "fmt" && flag == "--stdin" => {
            let (_, formatted) = format_input(io::stdin().lock())?;
            io::stdout().write_all(formatted.as_bytes())?;
        }
        [cmd, file] if cmd == "fmt" && file != "--check" => format_file(Path::new(file), false)?,
        [cmd, flag, file] if cmd == "fmt" && flag == "--check" => format_file(Path::new(file), true)?,
        [cmd, file, output] if cmd == "build-direct" => {
            build_direct(Path::new(file), Path::new(output))?;
        }
        [cmd, file] if cmd == "emit-asm-x86_64-linux" => {
            let code = durc::next::emit_direct_x86_64_linux_file(Path::new(file))?;
            io::stdout().write_all(code.as_bytes())?;
        }
        [cmd, file, output] if cmd == "build-direct-c11" => {
            build_direct_c11(Path::new(file), Path::new(output))?;
        }
        [cmd, file] if cmd == "emit-direct-c11" => {
            let code = durc::next::emit_direct_c11_file(Path::new(file))?;
            io::stdout().write_all(code.as_bytes())?;
        }
        [cmd, file] if cmd == "emit-rust" => {
            io::stdout().write_all(durc::next::emit_rust_file(Path::new(file))?.as_bytes())?;
        }
        [cmd, file] if cmd == "emit-rust-deterministic" => {
            let checked = durc::next::emit_deterministic_rust_file(Path::new(file))?;
            io::stdout().write_all(checked.as_bytes())?;
        }
        [cmd, file, output] if cmd == "export-rust" => export(file, output)?,
        [cmd, rest @ ..] if cmd == "build-batch" => build_batch(rest)?,
        [cmd, rest @ ..] if cmd == "run-batch" => run_batch(rest)?,
        [cmd, rest @ ..] if cmd == "build-c" => build_c(rest, CBuildMode::Scalar)?,
        [cmd, rest @ ..] if cmd == "build-c-records" => build_c(rest, CBuildMode::Records)?,
        [cmd, rest @ ..] if cmd == "build-c-word" => build_c(rest, CBuildMode::Word)?,
        [cmd, rest @ ..] if cmd == "build-freestanding" => freestanding214::build(rest)?,
        [cmd, rest @ ..] if is_native_op(cmd) => native_command(cmd, rest, false)?,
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
