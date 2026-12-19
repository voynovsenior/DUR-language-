#![forbid(unsafe_code)]

use durc::bytecode::{build, build_flow, execute, verify, MAX_INSTRUCTIONS};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{self, Command, Output};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const SOURCE: &str = include_str!("../examples/portable_flow.dur");

fn literal(code: &mut Vec<u8>, value: i64) {
    code.push(1);
    code.extend_from_slice(&value.to_le_bytes());
}

fn instruction(code: &mut Vec<u8>, opcode: u8, operands: &[u32]) {
    code.push(opcode);
    for operand in operands {
        code.extend_from_slice(&operand.to_le_bytes());
    }
}

fn joined(cond: i64, ret: u32) -> Vec<u8> {
    let mut code = b"DUR1".to_vec();
    literal(&mut code, 42); // 0
    literal(&mut code, cond); // 1
    instruction(&mut code, 4, &[1, 5]); // 2, conditional
    literal(&mut code, 101); // 3, nonzero arm
    instruction(&mut code, 5, &[6]); // 4, direct jump
    literal(&mut code, 102); // 5, zero arm
    instruction(&mut code, 6, &[ret]); // 6, join
    code.push(0);
    code
}

#[test]
fn joins_require_assignment_by_all_predecessors_and_do_not_define_branch_registers() {
    for cond in [0, -7, 9] {
        let wire = joined(cond, 0);
        let program = verify(&wire).unwrap();
        assert_eq!(program.instruction_count(), 7);
        // The zero path skips the jump as well as instruction 3.
        let fuel = if cond == 0 { 5 } else { 6 };
        assert_eq!(program.execute_with_fuel(fuel).unwrap(), 42);
        assert_eq!(
            program.execute_with_fuel(fuel - 1).unwrap_err().message,
            "fuel exhausted"
        );
        for ret in [2, 3, 4, 5] {
            let code = joined(cond, ret);
            assert_eq!(
                verify(&code).unwrap_err().message,
                "register not initialized on all paths"
            );
        }
    }
}

#[test]
fn source_routes_nested_conditions_and_checks_untaken_arms() {
    let code = build_flow(SOURCE).unwrap();
    assert!(code.starts_with(b"DUR1"));
    assert_eq!(build_flow(SOURCE).unwrap(), code);
    assert_eq!(execute(&code).unwrap(), 40);
    assert!(build(SOURCE).is_err());
    assert_eq!(
        execute(
            &build_flow("int main() { int z=1; if (z) { return 1/0; } else { return 9; } }",)
                .unwrap()
        )
        .unwrap_err()
        .message,
        "arithmetic trap"
    );
    for s in [
        "int main() { if (1) { return 42; } }",
        "int main() { if (1) { return 42; } else { return missing; } }",
        "int main() { if (0) { return missing; } else { return 42; } }",
        "int main() { int x=x; return 42; }",
        "int main() { int x=1; int x=2; return 42; }",
        "int main() { int main=1; return 42; }",
        "int main() { if (1) { int x=1; return x; } else { return 2; } }",
        "int main() { if (0) { return 0; } else { return 42; } return 3; }",
    ] {
        assert!(build_flow(s).is_err(), "{s}");
    }
    let deep = format!(
        "int main() {{ {}return 0;{} }}",
        "if (0) { return 1; } else {".repeat(64),
        "}".repeat(64)
    );
    assert_eq!(
        build_flow(&deep).unwrap_err().message,
        "branch nesting limit"
    );
}

#[test]
fn exact_format_rejects_bad_edges_dead_code_fallthrough_and_trailing_bytes() {
    // All four-byte register and target fields must be complete.
    let wire = joined(0, 0);
    for end in 0..wire.len() {
        assert!(verify(&wire[..end]).is_err(), "accepted prefix {end}");
    }

    for target in [0, 1, 2, 7, u32::MAX] {
        let mut wire = joined(-1, 0);
        // Header, two literals, conditional opcode, condition register.
        wire[27..31].copy_from_slice(&target.to_le_bytes());
        assert_eq!(
            verify(&wire).unwrap_err().message,
            "invalid forward jump target"
        );
    }
    for target in [0_u32, 4, 7, u32::MAX] {
        let mut wire = joined(-1, 0);
        // Header, two literals, conditional, third literal, jump opcode.
        wire[41..45].copy_from_slice(&target.to_le_bytes());
        assert_eq!(
            verify(&wire).unwrap_err().message,
            "invalid forward jump target"
        );
    }
    let mut extra = wire.clone();
    extra.push(0);
    assert_eq!(verify(&extra).unwrap_err().message, "trailing bytecode");

    let mut ends = b"DUR1".to_vec();
    literal(&mut ends, 1);
    ends.push(0);
    assert_eq!(
        verify(&ends).unwrap_err().message,
        "control flow falls off end"
    );

    let mut dead = b"DUR1".to_vec();
    literal(&mut dead, 1);
    instruction(&mut dead, 5, &[3]);
    literal(&mut dead, 9);
    instruction(&mut dead, 6, &[0]);
    dead.push(0);
    assert_eq!(
        verify(&dead).unwrap_err().message,
        "unreachable instruction"
    );
}

#[test]
fn return_costs_one_and_instruction_limit_is_exact() {
    let mut wire = b"DUR1".to_vec();
    literal(&mut wire, 42);
    for _ in 1..MAX_INSTRUCTIONS - 1 {
        instruction(&mut wire, 2, &[0]);
    }
    instruction(&mut wire, 6, &[0]);
    wire.push(0);
    let at_limit = verify(&wire).unwrap();
    assert_eq!(at_limit.instruction_count(), MAX_INSTRUCTIONS);
    assert_eq!(at_limit.execute().unwrap(), 42);
    assert_eq!(
        at_limit
            .execute_with_fuel(MAX_INSTRUCTIONS - 1)
            .unwrap_err()
            .message,
        "fuel exhausted"
    );
    let offset = wire.len() - 6;
    wire.splice(offset..offset, [2, 0, 0, 0, 0]);
    assert_eq!(verify(&wire).unwrap_err().message, "instruction limit");
}

#[test]
fn mutated_wire_is_deterministic_when_accepted() {
    let original = joined(0, 0);
    let mut probe = original.clone();
    for index in 0..probe.len() {
        for value in 0..=u8::MAX {
            probe[index] = value;
            if let Ok(code) = verify(&probe) {
                for fuel in [0, 2, 5, MAX_INSTRUCTIONS] {
                    let one = code.execute_with_fuel(fuel);
                    assert_eq!(one, code.execute_with_fuel(fuel));
                }
            }
        }
        probe[index] = original[index];
    }
}

static SEQ: AtomicUsize = AtomicUsize::new(0);
struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let id = SEQ.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!("dur-flow-{}-{now}-{id}", process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn dur(command: &str, paths: &[&Path]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur"))
        .arg(command)
        .args(paths)
        .output()
        .unwrap()
}

fn successful(result: Output, stdout: &[u8]) {
    assert!(
        result.status.success(),
        "{}; {}",
        result.status,
        String::from_utf8_lossy(&result.stderr)
    );
    assert_eq!(result.stdout, stdout);
}

#[test]
fn cli_compiles_and_executes_flow_without_altering_legacy_build_or_overwriting_files() {
    let tmp = Fixture::new();
    let source = tmp.0.join("conditional program.dur");
    let file = tmp.0.join("conditional program.durb");
    let legacy = tmp.0.join("legacy.durb");
    fs::write(&source, SOURCE).unwrap();
    successful(dur("check-flow", &[&source]), b"OK\n");
    successful(dur("build-flow", &[&source, &file]), b"");
    successful(dur("verify", &[&file]), b"OK\n");
    successful(dur("run", &[&file]), b"40\n");

    let bytes = fs::read(&file).unwrap();
    assert_eq!(bytes, build_flow(SOURCE).unwrap());
    assert!(!dur("build-flow", &[&source, &file]).status.success());
    assert_eq!(fs::read(&file).unwrap(), bytes);
    assert!(!dur("build", &[&source, &legacy]).status.success());
    assert!(!legacy.exists());

    fs::write(&source, "int main() { return 42; }").unwrap();
    successful(dur("build", &[&source, &legacy]), b"");
    assert!(fs::read(&legacy).unwrap().starts_with(b"DUR0"));
    successful(dur("run", &[&legacy]), b"42\n");

    fs::write(&file, joined(0, 3)).unwrap();
    for command in ["verify", "run"] {
        let error = dur(command, &[&file]);
        assert!(!error.status.success());
        assert!(error.stdout.is_empty());
        assert!(String::from_utf8_lossy(&error.stderr)
            .contains("register not initialized on all paths"));
    }
}
