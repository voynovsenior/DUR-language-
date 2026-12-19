//! Explicit file capabilities around the pure caller-seeded VM profile.
use durc::bytecode::{
    decode_dur3_state, encode_dur3_state, verify_dur3, Dur3Result, DUR3_MAX_STATE_BYTES,
    DUR3_PROFILE_ID, MAX_BYTECODE_BYTES,
};
use std::{
    fs::{self, DirBuilder, File, OpenOptions},
    io::{self, Read, Write},
    path::{Path, PathBuf},
};

fn bounded_read(path: &Path, max: usize) -> io::Result<Vec<u8>> {
    let bad_path = || {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "expected a regular DUR3 input file",
        )
    };
    if !fs::metadata(path)?.is_file() {
        return Err(bad_path());
    }
    let file = File::open(path)?;
    if !file.metadata()?.is_file() {
        return Err(bad_path());
    }
    let mut result = Vec::new();
    file.take(max as u64 + 1).read_to_end(&mut result)?;
    if result.len() > max {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "DUR3 input too large",
        ));
    }
    Ok(result)
}

struct Stage(PathBuf);

impl Stage {
    fn new(parent: &Path, output_name: &str) -> io::Result<Self> {
        let mut builder = DirBuilder::new();
        builder.recursive(false);
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        let output_name = output_name.trim_end_matches(['.', ' ']);
        for i in 0..1024_u16 {
            let name = format!(".dur-vm-state-{}-{i}.tmp", std::process::id());
            if name.eq_ignore_ascii_case(output_name) {
                continue;
            }
            let candidate = parent.join(&name);
            match builder.create(&candidate) {
                Ok(()) => return Ok(Self(candidate)),
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                Err(error) => return Err(error),
            }
        }
        Err(io::Error::other("could not reserve DUR3 output staging"))
    }

    fn file(&self) -> PathBuf {
        self.0.join("snapshot")
    }
}

impl Drop for Stage {
    fn drop(&mut self) {
        let _ = fs::remove_file(self.file());
        let _ = fs::remove_dir(&self.0);
    }
}

fn publish(output: &Path, bytes: &[u8]) -> io::Result<()> {
    let basename = output.file_name().ok_or_else(|| {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "expected DUR3 state output filename",
        )
    })?;
    let parent = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let stage = Stage::new(parent, &basename.to_string_lossy())?;
    let staged_file = stage.file();
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&staged_file)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    // Same directory filesystem, complete synced snapshot, no overwrite.
    fs::hard_link(staged_file, output)
}

pub(super) fn run(
    program: &str,
    input: &str,
    output: &str,
    fuel: u64,
) -> Result<(), Box<dyn std::error::Error>> {
    let program = verify_dur3(&bounded_read(Path::new(program), MAX_BYTECODE_BYTES)?)?;
    let input = decode_dur3_state(&bounded_read(Path::new(input), DUR3_MAX_STATE_BYTES)?)?;
    let outcome = program.execute_transaction(&input, fuel)?;
    let used = outcome.fuel_used;
    let stdout = io::stdout();
    match outcome.result {
        Dur3Result::Committed { value, state } => {
            publish(Path::new(output), &encode_dur3_state(&state)?)?;
            // Reporting is after publication; a disconnected reader cannot
            // turn an already-published snapshot into a rollback.
            let _ = writeln!(
                stdout.lock(),
                r#"{{"profile":"{DUR3_PROFILE_ID}","outcome":"committed","value":{value},"fuel_used":{used}}}"#
            );
        }
        Dur3Result::RolledBack { code, pc, offset } => {
            let code = code.code();
            writeln!(
                stdout.lock(),
                r#"{{"profile":"{DUR3_PROFILE_ID}","outcome":"rolled_back","trap":{code},"pc":{pc},"offset":{offset},"fuel_used":{used}}}"#
            )?;
        }
    }
    Ok(())
}
