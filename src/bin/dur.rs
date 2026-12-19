#![forbid(unsafe_code)]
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

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = env::args().skip(1).collect();
    match args.as_slice() {
        [cmd] if cmd == "--version" => println!("DUR {}", env!("CARGO_PKG_VERSION")),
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
        [cmd, input, output] if matches!(cmd.as_str(), "build" | "build-flow" | "build-loop") => {
            let input = read(input, 65_536)?;
            let source = std::str::from_utf8(&input)?;
            let bytes = match cmd.as_str() {
                "build-loop" => bytecode::build_loop(source)?,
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
            if bound.is_empty() || !bound.bytes().all(|c| c.is_ascii_digit()) {
                return Err("fuel must be a nonnegative decimal integer".into());
            }
            let fuel = bound.parse::<usize>().map_err(|_| "execution fuel limit")?;
            if fuel > bytecode::MAX_EXECUTION_FUEL {
                return Err("execution fuel limit".into());
            }
            let program = bytecode::verify(&read(input, MAX_BYTECODE_BYTES)?)?;
            println!("{}", program.execute_with_fuel(fuel)?);
        }
        _ => {
            return Err(
                "usage: dur check FILE.dur | dur build FILE.dur FILE.durb | dur check-flow FILE.dur | dur build-flow FILE.dur FILE.durb | dur check-loop FILE.dur | dur build-loop FILE.dur FILE.durb | dur verify FILE.durb | dur run FILE.durb [--fuel N] | dur --version"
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
