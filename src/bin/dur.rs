#![forbid(unsafe_code)]
#[path = "support/genesis_cli.rs"]
mod genesis_cli;
#[path = "support/ledger214.rs"]
mod ledger214;
#[path = "support/transaction214.rs"]
mod transaction214;
use durc::bytecode::{self, MAX_BYTECODE_BYTES};
use std::{
    env, fs,
    io::{Read, Write},
};

fn read(path: &str, limit: usize) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
    let mut bytes = Vec::new();
    fs::File::open(path)?
        .take(limit as u64 + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() > limit {
        return Err("file too large".into());
    }
    Ok(bytes)
}

fn fuel_budget(text: &str) -> Result<u64, Box<dyn std::error::Error>> {
    if text.is_empty() || !text.bytes().all(|c| c.is_ascii_digit()) {
        return Err("fuel must be a nonnegative decimal integer".into());
    }
    let fuel = text.parse::<u64>().map_err(|_| "execution fuel limit")?;
    if fuel > bytecode::DUR2_MAX_FUEL {
        return Err("execution fuel limit".into());
    }
    Ok(fuel)
}

fn run_dur2(input: &str, fuel: u64) -> Result<(), Box<dyn std::error::Error>> {
    use bytecode::{Dur2Result, DUR2_PROFILE_ID};
    let program = bytecode::verify_dur2(&read(input, MAX_BYTECODE_BYTES)?)?;
    let outcome = program.execute_metered(fuel)?;
    let used = outcome.fuel_used;
    match outcome.result {
        Dur2Result::Returned(value) => println!(
            r#"{{"profile":"{DUR2_PROFILE_ID}","outcome":"returned","value":{value},"fuel_used":{used}}}"#
        ),
        Dur2Result::Trapped { code, pc, offset } => {
            let code = code.code();
            println!(
                r#"{{"profile":"{DUR2_PROFILE_ID}","outcome":"trapped","trap":{code},"pc":{pc},"offset":{offset},"fuel_used":{used}}}"#
            );
        }
    }
    Ok(())
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let mut args: Vec<String> = env::args().skip(1).collect();
    // New Genesis routes are opt-in. Existing VM/ledger commands are unaffected.
    if let Some(first) = args.first_mut() {
        match first.as_str() {
            "convert" | "recover" | "import" | "import-source" | "new" | "project" | "test" | "typed" => {
                return genesis_cli::run(&args).map_err(Into::into)
            }
            "genesis-check"
            | "genesis-ir"
            | "genesis-llvm"
            | "genesis-capabilities"
            | "genesis-run"
            | "genesis-shield" => {
                *first = first.trim_start_matches("genesis-").to_owned();
                return genesis_cli::run(&args).map_err(Into::into);
            }
            _ => {}
        }
    }
    match args.as_slice() {
        [cmd] if cmd == "--version" => println!("DUR {}", env!("CARGO_PKG_VERSION")),
        [cmd] if cmd == "--suite-version" => println!("{}", durc::SUITE_VERSION),
        [cmd] if cmd == "--protocol-json" => {
            println!("{}", durc::protocol::describe(durc::protocol::CliTool::Portable));
        }
        [cmd, state, batch, output] if cmd == "ledger-replay" => {
            ledger214::replay(state, batch, output)?;
        }
        [cmd, input] if cmd == "check" => {
            durc::compile(std::str::from_utf8(&read(input, 65_536)?)?)?;
            println!("OK");
        }
        [cmd, input] if cmd == "check-flow" => {
            bytecode::build_flow(std::str::from_utf8(&read(input, 65_536)?)?)?;
            println!("OK");
        }
        [cmd, input] if cmd == "check-loop" => {
            bytecode::build_loop(std::str::from_utf8(&read(input, 65_536)?)?)?;
            println!("OK");
        }
        [cmd, input] if cmd == "check-transaction" => {
            bytecode::build_transaction(std::str::from_utf8(&read(input, 65_536)?)?)?;
            println!("OK");
        }
        [cmd, input, output] if matches!(cmd.as_str(), "build" | "build-flow" | "build-loop" | "build-transaction") => {
            let input = read(input, 65_536)?;
            let source = std::str::from_utf8(&input)?;
            let bytes = match cmd.as_str() {
                "build-loop" => bytecode::build_loop(source)?,
                "build-transaction" => bytecode::build_transaction(source)?,
                "build-flow" => bytecode::build_flow(source)?,
                _ => bytecode::build(source)?,
            };
            fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(output)?
                .write_all(&bytes)?;
        }
        [cmd, input] if cmd == "verify" => {
            bytecode::verify(&read(input, MAX_BYTECODE_BYTES)?)?;
            println!("OK");
        }
        [cmd, input] if cmd == "run" => {
            println!("{}", bytecode::execute(&read(input, MAX_BYTECODE_BYTES)?)?);
        }
        [cmd, input, flag, bound] if cmd == "run" && flag == "--fuel" => {
            let fuel = fuel_budget(bound)? as usize;
            let program = bytecode::verify(&read(input, MAX_BYTECODE_BYTES)?)?;
            println!("{}", program.execute_with_fuel(fuel)?);
        }
        [cmd, input] if cmd == "run-dur2-v1" => run_dur2(input, bytecode::DUR2_DEFAULT_FUEL)?,
        [cmd, input, flag, bound] if cmd == "run-dur2-v1" && flag == "--fuel" => {
            run_dur2(input, fuel_budget(bound)?)?;
        }
        [cmd, output, values @ ..] if cmd == "make-dur3-state" => {
            transaction214::make_state(output, values)?;
        }
        [cmd, input] if cmd == "inspect-dur3-state" => {
            transaction214::inspect_state(input)?;
        }
        [cmd, input, output] if cmd == "import-dur3-state-text" => {
            transaction214::convert_state(input, output, true)?;
        }
        [cmd, input, output] if cmd == "export-dur3-state-text" => {
            transaction214::convert_state(input, output, false)?;
        }
        [cmd, output, steps @ ..] if cmd == "make-dur3-batch" => {
            transaction214::make_batch(output, steps)?;
        }
        [cmd, batch, state, output] if cmd == "run-dur3-batch" => {
            transaction214::run_batch(batch, state, output)?;
        }
        [cmd, batch, state, arguments, output] if cmd == "run-dur3-batch-args-v1" => {
            transaction214::run_batch_with_arguments(batch, state, arguments, output)?;
        }
        [cmd, program, state, arguments, output] if cmd == "run-dur3-args-v1" => {
            transaction214::run_with_arguments(program, state, arguments, output, bytecode::DUR3_DEFAULT_FUEL)?;
        }
        [cmd, program, state, arguments, output, flag, bound] if cmd == "run-dur3-args-v1" && flag == "--fuel" => {
            transaction214::run_with_arguments(program, state, arguments, output, fuel_budget(bound)?)?;
        }
        [cmd, program, state, output] if cmd == "run-dur3-v1" => {
            transaction214::run(program, state, output, bytecode::DUR3_DEFAULT_FUEL)?;
        }
        [cmd, program, state, output, flag, bound] if cmd == "run-dur3-v1" && flag == "--fuel" => {
            transaction214::run(program, state, output, fuel_budget(bound)?)?;
        }
        _ => {
            return Err(
                "usage: dur new DIR | dur project lock|check|build|run|test DIR | dur test DIR | dur genesis-run FILE.dur [--function NAME] [--arg I64 ...] [--fuel N] [--trace N] | dur genesis-shield FILE.dur [--function NAME] [--budget N] | dur genesis-check FILE.dur | dur genesis-capabilities | dur convert FILE.dur --to c|rust|python|go [--out NEW_FILE] | dur recover FILE.durir [--out NEW.dur] | dur import TARGET --from c|rust --ir FILE.durir [--out NEW.dur] | dur import-source TARGET --from c|rust|python [--out NEW.dur] | dur genesis-ir FILE.dur [--out NEW.durir] | dur genesis-llvm FILE.dur --target TARGET [--out NEW.ll] | dur check FILE.dur | dur build FILE.dur FILE.durb | dur check-flow FILE.dur | dur build-flow FILE.dur FILE.durb | dur check-loop FILE.dur | dur build-loop FILE.dur FILE.durb | dur check-transaction FILE.dur | dur build-transaction FILE.dur FILE.durb | dur verify FILE.durb | dur run FILE.durb [--fuel N] | dur run-dur2-v1 FILE.durb [--fuel N] | dur run-dur3-v1 PROGRAM.durb STATE_IN.d3s STATE_OUT.d3s [--fuel N] | dur run-dur3-args-v1 PROGRAM.durb STATE_IN.d3s ARGS_IN.d3s NEW_STATE.d3s [--fuel N] | dur make-dur3-state STATE_OUT.d3s [I64...] | dur inspect-dur3-state STATE_IN.d3s | dur import-dur3-state-text INPUT.d3t NEW.d3s | dur export-dur3-state-text INPUT.d3s NEW.d3t | dur make-dur3-batch NEW.d3b FUEL PROGRAM.durb [FUEL PROGRAM.durb ...] | dur run-dur3-batch INPUT.d3b INPUT.d3s NEW.d3s | dur run-dur3-batch-args-v1 INPUT.d3b STATE_IN.d3s ARGS_IN.d3s NEW_STATE.d3s | dur ledger-replay STATE.dls BATCH.dlt NEW_STATE.dls | dur --version | dur --suite-version | dur --protocol-json | dur typed --help"
                    .into(),
            )
        }
    }
    Ok(())
}

fn main() {
    if let Err(e) = run() {
        eprintln!("DUR: {e}");
        std::process::exit(1)
    }
}
