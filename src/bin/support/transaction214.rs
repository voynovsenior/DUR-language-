//! Explicit file capabilities around the pure caller-seeded VM profile.
use durc::bytecode::{
    decode_dur3_state, decode_dur3_state_text, encode_dur3_batch, encode_dur3_state,
    encode_dur3_state_text, verify_dur3, verify_dur3_batch, Dur3BatchOutcome, Dur3BatchResult,
    Dur3Outcome, Dur3Result, DUR3_ARGS_PROFILE_ID, DUR3_BATCH_ARGS_PROFILE_ID,
    DUR3_BATCH_PROFILE_ID, DUR3_MAX_BATCH_BYTES, DUR3_MAX_BATCH_STEPS, DUR3_MAX_STATE_BYTES,
    DUR3_MAX_STATE_SLOTS, DUR3_MAX_STATE_TEXT_BYTES, DUR3_PROFILE_ID, MAX_BYTECODE_BYTES,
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

fn decimal_slot(text: &str) -> Result<i64, Box<dyn std::error::Error>> {
    let digits = text.strip_prefix('-').unwrap_or(text);
    if digits.is_empty()
        || !digits.bytes().all(|byte| byte.is_ascii_digit())
        || (digits.starts_with('0') && text != "0")
    {
        return Err("expected canonical decimal i64 state value".into());
    }
    text.parse()
        .map_err(|_| "DUR3 state value outside i64".into())
}

pub(super) fn make_state(
    output: &str,
    values: &[String],
) -> Result<(), Box<dyn std::error::Error>> {
    if values.len() > DUR3_MAX_STATE_SLOTS {
        return Err("DUR3 state has too many slots".into());
    }
    let slots: Vec<_> = values
        .iter()
        .map(|value| decimal_slot(value))
        .collect::<Result<_, _>>()?;
    publish(Path::new(output), &encode_dur3_state(&slots)?)?;
    println!("OK");
    Ok(())
}

pub(super) fn inspect_state(input: &str) -> Result<(), Box<dyn std::error::Error>> {
    let slots = decode_dur3_state(&bounded_read(Path::new(input), DUR3_MAX_STATE_BYTES)?)?;
    // Decimal strings preserve all i64 values in clients using IEEE-754 JSON numbers.
    let values = slots
        .iter()
        .map(|slot| format!(r#""{slot}""#))
        .collect::<Vec<_>>()
        .join(",");
    writeln!(
        io::stdout().lock(),
        r#"{{"profile":"{DUR3_PROFILE_ID}","slots":[{values}]}}"#
    )?;
    Ok(())
}

pub(super) fn convert_state(
    input: &str,
    output: &str,
    import_text: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    let input = Path::new(input);
    let bytes = if import_text {
        let slots = decode_dur3_state_text(&bounded_read(input, DUR3_MAX_STATE_TEXT_BYTES)?)?;
        encode_dur3_state(&slots)?
    } else {
        let slots = decode_dur3_state(&bounded_read(input, DUR3_MAX_STATE_BYTES)?)?;
        encode_dur3_state_text(&slots)?
    };
    publish(Path::new(output), &bytes)?;
    println!("OK");
    Ok(())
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
    Ok(publish_outcome(output, outcome, false)?)
}

pub(super) fn run_with_arguments(
    program: &str,
    state: &str,
    arguments: &str,
    output: &str,
    fuel: u64,
) -> Result<(), Box<dyn std::error::Error>> {
    let program = verify_dur3(&bounded_read(Path::new(program), MAX_BYTECODE_BYTES)?)?;
    let state = decode_dur3_state(&bounded_read(Path::new(state), DUR3_MAX_STATE_BYTES)?)?;
    let arguments = decode_dur3_state(&bounded_read(Path::new(arguments), DUR3_MAX_STATE_BYTES)?)?;
    let outcome = program.execute_with_arguments(&state, &arguments, fuel)?;
    Ok(publish_outcome(output, outcome, true)?)
}

fn publish_outcome(output: &str, outcome: Dur3Outcome, separate_arguments: bool) -> io::Result<()> {
    let profile = if separate_arguments {
        DUR3_ARGS_PROFILE_ID
    } else {
        DUR3_PROFILE_ID
    };
    let used = outcome.fuel_used;
    let stdout = io::stdout();
    match outcome.result {
        Dur3Result::Committed { value, state } => {
            let bytes = encode_dur3_state(&state).map_err(io::Error::other)?;
            publish(Path::new(output), &bytes)?;
            // Reporting is after publication; a disconnected reader cannot
            // turn an already-published snapshot into a rollback.
            if separate_arguments {
                let _ = writeln!(
                    stdout.lock(),
                    r#"{{"profile":"{profile}","outcome":"committed","value":"{value}","fuel_used":{used}}}"#
                );
            } else {
                let _ = writeln!(
                    stdout.lock(),
                    r#"{{"profile":"{profile}","outcome":"committed","value":{value},"fuel_used":{used}}}"#
                );
            }
        }
        Dur3Result::RolledBack { code, pc, offset } => {
            let code = code.code();
            writeln!(
                stdout.lock(),
                r#"{{"profile":"{profile}","outcome":"rolled_back","trap":{code},"pc":{pc},"offset":{offset},"fuel_used":{used}}}"#
            )?;
        }
    }
    Ok(())
}

pub(super) fn make_batch(output: &str, args: &[String]) -> Result<(), Box<dyn std::error::Error>> {
    let (pairs, remainder) = args.as_chunks::<2>();
    if pairs.is_empty() || !remainder.is_empty() || pairs.len() > DUR3_MAX_BATCH_STEPS {
        return Err("expected 1..=16 FUEL PROGRAM pairs for D3B1".into());
    }
    let mut entries = Vec::with_capacity(pairs.len());
    let mut remaining = DUR3_MAX_BATCH_BYTES - 8;
    for [budget, program] in pairs {
        let fuel = super::fuel_budget(budget)? as u32;
        let max_code = remaining.checked_sub(8).ok_or("D3B1 batch size limit")?;
        let code = bounded_read(Path::new(program), max_code.min(MAX_BYTECODE_BYTES))?;
        remaining = max_code - code.len();
        entries.push((fuel, code));
    }
    let slices: Vec<_> = entries
        .iter()
        .map(|(fuel, code)| (*fuel, code.as_slice()))
        .collect();
    let bytes = encode_dur3_batch(&slices)?;
    publish(Path::new(output), &bytes)?;
    println!("OK");
    Ok(())
}

pub(super) fn run_batch(
    batch: &str,
    input: &str,
    output: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let batch = verify_dur3_batch(&bounded_read(Path::new(batch), DUR3_MAX_BATCH_BYTES)?)?;
    let input = decode_dur3_state(&bounded_read(Path::new(input), DUR3_MAX_STATE_BYTES)?)?;
    let outcome = batch.execute_transaction(&input)?;
    Ok(publish_batch_outcome(
        output,
        outcome,
        batch.step_count(),
        DUR3_BATCH_PROFILE_ID,
    )?)
}

pub(super) fn run_batch_with_arguments(
    batch: &str,
    state: &str,
    arguments: &str,
    output: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let batch = verify_dur3_batch(&bounded_read(Path::new(batch), DUR3_MAX_BATCH_BYTES)?)?;
    let state = decode_dur3_state(&bounded_read(Path::new(state), DUR3_MAX_STATE_BYTES)?)?;
    let arguments = decode_dur3_state(&bounded_read(Path::new(arguments), DUR3_MAX_STATE_BYTES)?)?;
    let outcome = batch.execute_with_arguments(&state, &arguments)?;
    Ok(publish_batch_outcome(
        output,
        outcome,
        batch.step_count(),
        DUR3_BATCH_ARGS_PROFILE_ID,
    )?)
}

fn publish_batch_outcome(
    output: &str,
    outcome: Dur3BatchOutcome,
    steps: usize,
    profile: &str,
) -> io::Result<()> {
    let used = outcome.fuel_used;
    let stdout = io::stdout();
    match outcome.result {
        Dur3BatchResult::Committed { value, state } => {
            let bytes = encode_dur3_state(&state).map_err(io::Error::other)?;
            publish(Path::new(output), &bytes)?;
            let _ = writeln!(
                stdout.lock(),
                r#"{{"profile":"{profile}","outcome":"committed","steps":{steps},"value":"{value}","fuel_used":{used}}}"#
            );
        }
        Dur3BatchResult::RolledBack {
            step,
            code,
            pc,
            offset,
        } => {
            let code = code.code();
            writeln!(
                stdout.lock(),
                r#"{{"profile":"{profile}","outcome":"rolled_back","step":{step},"trap":{code},"pc":{pc},"offset":{offset},"fuel_used":{used}}}"#
            )?;
        }
    }
    Ok(())
}
