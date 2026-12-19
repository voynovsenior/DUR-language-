use durc::bytecode::{self, MAX_EXECUTION_FUEL};
use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

const COUNT: &str = include_str!("../examples/portable_loop.dur");

fn literal(n: i64) -> Vec<u8> {
    let mut op = vec![1];
    op.extend_from_slice(&n.to_le_bytes());
    op
}
fn indices(op: u8, values: &[u32]) -> Vec<u8> {
    let mut bytes = vec![op];
    for value in values {
        bytes.extend_from_slice(&value.to_le_bytes());
    }
    bytes
}
fn wire(slots: u32, instructions: &[Vec<u8>]) -> Vec<u8> {
    let mut bytes = b"DUR2".to_vec();
    bytes.extend_from_slice(&slots.to_le_bytes());
    for inst in instructions {
        bytes.extend_from_slice(inst);
    }
    bytes.push(0);
    bytes
}

#[test]
fn metered_counted_example_is_repeatable_and_charges_return() {
    let bytes = bytecode::build_loop(COUNT).unwrap();
    assert_eq!(&bytes[..8], b"DUR2\x02\x00\x00\x00");
    assert_eq!(bytes, bytecode::build_loop(COUNT).unwrap());
    let p = bytecode::verify(&bytes).unwrap();
    assert_eq!(p.execute().unwrap(), 42);
    assert_eq!(p.execute_with_fuel(239).unwrap(), 42);
    assert_eq!(
        p.execute_with_fuel(238).unwrap_err().message,
        "fuel exhausted"
    );
    assert_eq!(
        p.execute_with_fuel(MAX_EXECUTION_FUEL + 1)
            .unwrap_err()
            .message,
        "execution fuel limit"
    );
    assert_eq!(p.execute().unwrap(), 42);
}

#[test]
fn supports_nested_blocks_break_continue_and_read_only_locals() {
    let source = r#"
int main() {
    mut int counter = 4;
    mut int total = 0;
    while (counter) {
        counter = counter - 1;
        if (counter - 2) {
            if (counter) {
                int fixed = 20;
                total = total + fixed;
            } else {
                break;
            }
        } else {
            continue;
        }
    }
    {
        int counter = 2;
        return total + counter;
    }
}
"#;
    let bytes = bytecode::build_loop(source).unwrap();
    assert_eq!(bytecode::execute(&bytes).unwrap(), 42);

    let nested = r#"
int main() {
    mut int outer = 2;
    mut int total = 0;
    while (outer) {
        outer = outer - 1;
        mut int inner = 3;
        while (inner) {
            inner = inner - 1;
            if (inner - 1) {
                total = total + 10;
            } else {
                continue;
            }
        }
    }
    return total + 2;
}
"#;
    assert_eq!(
        bytecode::execute(&bytecode::build_loop(nested).unwrap()).unwrap(),
        42,
    );
    let both_terminal = "int main(){if(1){return 42;}else{return 0;}}";
    assert_eq!(
        bytecode::execute(&bytecode::build_loop(both_terminal).unwrap()).unwrap(),
        42,
    );
}

#[test]
fn rejects_bad_source_scopes_control_and_shape() {
    for (source, reason) in [
        ("int main(){int x=1;x=2;return x;}", "immutable local"),
        ("int main(){if(0){int x=1;}return x;}", "unknown variable"),
        ("int main(){mut int x=x;return 0;}", "unknown variable"),
        (
            "int main(){int x=1;int x=2;return x;}",
            "reserved or duplicate",
        ),
        ("int main(){int ref=1;return 0;}", "reserved or duplicate"),
        ("int main(){break;return 0;}", "break outside loop"),
        ("int main(){continue;return 0;}", "continue outside loop"),
        (
            "int main(){return 0;return 1;}",
            "unreachable source statement",
        ),
        (
            "int main(){if(1){return 0;}}",
            "not all paths provably return",
        ),
        (
            "int main(){while(1){return 0;}}",
            "not all paths provably return",
        ),
    ] {
        let error = bytecode::build_loop(source).unwrap_err();
        assert!(error.message.contains(reason), "{source}: {error}");
    }
}

#[test]
fn verifies_initialization_across_joins_and_on_the_first_loop_entry() {
    let slot_first = wire(
        1,
        &[
            indices(7, &[0]),
            literal(42),
            indices(8, &[0, 1]),
            indices(5, &[0]),
        ],
    );
    assert_eq!(
        bytecode::verify(&slot_first).unwrap_err().message,
        "local not initialized on all paths"
    );

    let slot_join = wire(
        1,
        &[
            literal(1),
            indices(4, &[0, 4]),
            literal(42),
            indices(8, &[0, 2]),
            indices(7, &[0]),
            indices(6, &[4]),
        ],
    );
    assert_eq!(
        bytecode::verify(&slot_join).unwrap_err().message,
        "local not initialized on all paths"
    );

    // The short initialized side reaches the join and the return before
    // the longer, uninitialized side forces reprocessing to the fixed point.
    let later_predecessor = wire(
        1,
        &[
            literal(1),
            indices(4, &[0, 5]),
            literal(42),
            indices(8, &[0, 2]),
            indices(5, &[10]),
            literal(0),
            literal(0),
            literal(0),
            literal(0),
            indices(5, &[10]),
            indices(7, &[0]),
            indices(6, &[10]),
        ],
    );
    assert_eq!(
        bytecode::verify(&later_predecessor).unwrap_err().message,
        "local not initialized on all paths"
    );

    let register_join = wire(
        0,
        &[
            literal(1),
            indices(4, &[0, 3]),
            literal(42),
            indices(6, &[2]),
        ],
    );
    assert_eq!(
        bytecode::verify(&register_join).unwrap_err().message,
        "register not initialized on all paths"
    );
}

#[test]
fn malformed_wire_never_executes_and_verified_traps_publish_no_value() {
    for (bytes, expected) in [
        (wire(257, &[indices(5, &[0])]), "local slot limit"),
        (wire(0, &[indices(7, &[0])]), "invalid local slot"),
        (wire(0, &[indices(5, &[1])]), "invalid jump target"),
        (wire(0, &[literal(42)]), "control flow falls off end"),
        (
            wire(0, &[indices(5, &[0]), indices(5, &[1])]),
            "unreachable instruction",
        ),
    ] {
        assert_eq!(bytecode::verify(&bytes).unwrap_err().message, expected);
    }
    let self_loop = wire(0, &[indices(5, &[0])]);
    let p = bytecode::verify(&self_loop).unwrap();
    let failure = p.execute_with_fuel(3).unwrap_err();
    assert_eq!(failure.offset, 8);
    assert_eq!(failure.message, "fuel exhausted");
    let endless = bytecode::build_loop("int main(){while(1){}return 0;}").unwrap();
    assert_eq!(
        bytecode::verify(&endless)
            .unwrap()
            .execute_with_fuel(25)
            .unwrap_err()
            .message,
        "fuel exhausted",
    );
    let trap = bytecode::build_loop("int main(){return 1/0;}").unwrap();
    assert_eq!(
        bytecode::execute(&trap).unwrap_err().message,
        "arithmetic trap"
    );
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = env::temp_dir().join(format!("dur2-cli-{}-{nanos}", process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn cli_check_build_verify_run_and_explicit_fuel_without_toolchain() {
    let dir = Temp::new();
    let source = dir.0.join("counter.dur");
    let output = dir.0.join("counter.durb");
    let cli = env!("CARGO_BIN_EXE_dur");
    fs::write(&source, COUNT).unwrap();
    let check = Command::new(cli)
        .arg("check-loop")
        .arg(&source)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert!(check.status.success(), "{check:?}");
    let build = Command::new(cli)
        .arg("build-loop")
        .arg(&source)
        .arg(&output)
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    let verify = Command::new(cli)
        .arg("verify")
        .arg(&output)
        .output()
        .unwrap();
    assert!(verify.status.success(), "{verify:?}");
    let run = Command::new(cli)
        .arg("run")
        .arg(&output)
        .args(["--fuel", "239"])
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");
    let fail = Command::new(cli)
        .arg("run")
        .arg(&output)
        .args(["--fuel", "238"])
        .output()
        .unwrap();
    assert!(!fail.status.success(), "{fail:?}");
    assert!(fail.stdout.is_empty());
    assert!(String::from_utf8_lossy(&fail.stderr).contains("fuel exhausted"));
}
