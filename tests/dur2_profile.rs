use durc::bytecode::{
    self, verify_dur2, Dur2FuelLimit, Dur2Outcome, Dur2Result, Dur2Trap, DUR2_DEFAULT_FUEL,
    DUR2_MAX_FUEL, DUR2_PROFILE_ID,
};
use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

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
fn wire(instructions: &[Vec<u8>]) -> Vec<u8> {
    let mut bytes = b"DUR2\0\0\0\0".to_vec();
    for inst in instructions {
        bytes.extend_from_slice(inst);
    }
    bytes.push(0);
    bytes
}
fn trapped(code: Dur2Trap, pc: u32, offset: u32, fuel_used: u64) -> Dur2Outcome {
    Dur2Outcome {
        fuel_used,
        result: Dur2Result::Trapped { code, pc, offset },
    }
}

#[test]
fn pins_identifier_wire_budget_and_not_charged_at_next_instruction() {
    assert_eq!(DUR2_PROFILE_ID, "dur2-integer-v1");
    assert_eq!(DUR2_DEFAULT_FUEL, 10_000);
    assert_eq!(DUR2_MAX_FUEL, 1_000_000);
    assert_eq!(Dur2Trap::FuelExhausted.code(), 1);
    assert_eq!(Dur2Trap::IntegerOverflow.code(), 2);
    assert_eq!(Dur2Trap::DivisionByZero.code(), 3);

    let code = wire(&[literal(-7), indices(6, &[0])]);
    let program = verify_dur2(&code).unwrap();
    assert_eq!(program.instruction_count(), 2);
    assert_eq!(
        program.execute_metered(DUR2_MAX_FUEL + 1),
        Err(Dur2FuelLimit)
    );
    assert_eq!(
        program.execute_metered(0),
        Ok(trapped(Dur2Trap::FuelExhausted, 0, 8, 0))
    );
    assert_eq!(
        program.execute_metered(1),
        Ok(trapped(Dur2Trap::FuelExhausted, 1, 17, 1))
    );
    assert_eq!(
        program.execute_metered(2),
        Ok(Dur2Outcome {
            result: Dur2Result::Returned(-7),
            fuel_used: 2,
        })
    );
    assert_eq!(
        program.execute_metered(2),
        program.execute_metered(DUR2_MAX_FUEL)
    );
}

#[test]
fn pins_arithmetic_codes_ordinal_offsets_and_charge_before_trap() {
    for (op, lhs, rhs, code) in [
        (b'+', i64::MAX, 1, Dur2Trap::IntegerOverflow),
        (b'-', i64::MIN, 1, Dur2Trap::IntegerOverflow),
        (b'*', i64::MAX, 2, Dur2Trap::IntegerOverflow),
        (b'/', i64::MIN, -1, Dur2Trap::IntegerOverflow),
        (b'%', i64::MIN, -1, Dur2Trap::IntegerOverflow),
        (b'/', 7, 0, Dur2Trap::DivisionByZero),
        (b'%', -7, 0, Dur2Trap::DivisionByZero),
    ] {
        let wire = wire(&[
            literal(lhs),
            literal(rhs),
            indices(op, &[0, 1]),
            indices(6, &[2]),
        ]);
        let program = verify_dur2(&wire).unwrap();
        assert_eq!(
            program.execute_metered(2),
            Ok(trapped(Dur2Trap::FuelExhausted, 2, 26, 2))
        );
        assert_eq!(program.execute_metered(3), Ok(trapped(code, 2, 26, 3)));
        assert_eq!(
            bytecode::execute(&wire).unwrap_err().message,
            "arithmetic trap"
        );
    }
    let wire = wire(&[literal(i64::MIN), indices(3, &[0]), indices(6, &[1])]);
    assert_eq!(
        verify_dur2(&wire).unwrap().execute_metered(2),
        Ok(trapped(Dur2Trap::IntegerOverflow, 1, 17, 2))
    );
    assert_eq!(bytecode::execute(&wire).unwrap_err().message, "overflow");
}

#[test]
fn pins_signed_rounding_and_loop_tariff() {
    for (op, lhs, rhs, expect) in [(b'/', -7, 3, -2), (b'%', -7, 3, -1), (b'%', 7, -3, 1)] {
        let code = wire(&[
            literal(lhs),
            literal(rhs),
            indices(op, &[0, 1]),
            indices(6, &[2]),
        ]);
        let measured = verify_dur2(&code).unwrap().execute_metered(4).unwrap();
        assert_eq!(
            measured,
            Dur2Outcome {
                fuel_used: 4,
                result: Dur2Result::Returned(expect)
            }
        );
    }
    let code = bytecode::build_loop(include_str!("../examples/portable_loop.dur")).unwrap();
    let program = verify_dur2(&code).unwrap();
    let pc = program.instruction_count() as u32 - 1;
    let offset = code.len() as u32 - 6;
    assert_eq!(
        program.execute_metered(238),
        Ok(trapped(Dur2Trap::FuelExhausted, pc, offset, 238))
    );
    assert_eq!(
        program.execute_metered(239),
        Ok(Dur2Outcome {
            result: Dur2Result::Returned(42),
            fuel_used: 239,
        })
    );
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = env::temp_dir().join(format!("dur2-profile-{}-{nanos}", process::id()));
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
fn cli_emits_structured_validated_outcome_but_no_record_on_rejection() {
    let dir = Temp::new();
    let file = dir.0.join("program.durb");
    let cli = env!("CARGO_BIN_EXE_dur");
    let invoke = |verb: &str, extra: &[&str]| {
        Command::new(cli)
            .arg(verb)
            .arg(&file)
            .args(extra)
            .output()
            .unwrap()
    };

    let returned = wire(&[literal(-7), indices(6, &[0])]);
    fs::write(&file, returned).unwrap();
    let out = invoke("run-dur2-v1", &[]);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"{\"profile\":\"dur2-integer-v1\",\"outcome\":\"returned\",\"value\":-7,\"fuel_used\":2}\n");

    let divides_by_zero = wire(&[
        literal(7),
        literal(0),
        indices(b'/', &[0, 1]),
        indices(6, &[2]),
    ]);
    fs::write(&file, divides_by_zero).unwrap();
    let out = invoke("run-dur2-v1", &["--fuel", "3"]);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"{\"profile\":\"dur2-integer-v1\",\"outcome\":\"trapped\",\"trap\":3,\"pc\":2,\"offset\":26,\"fuel_used\":3}\n");
    let compatibility = invoke("run", &[]);
    assert!(!compatibility.status.success() && compatibility.stdout.is_empty());

    let invalid_fuel = invoke("run-dur2-v1", &["--fuel", "1000001"]);
    assert!(!invalid_fuel.status.success() && invalid_fuel.stdout.is_empty());

    let old = bytecode::build_flow("int main(){return 42;}").unwrap();
    fs::write(&file, old).unwrap();
    let old_rejected = invoke("run-dur2-v1", &[]);
    assert!(!old_rejected.status.success() && old_rejected.stdout.is_empty());
    assert_eq!(invoke("run", &[]).stdout, b"42\n");

    fs::write(&file, b"DUR2\0\0\0\0").unwrap();
    let truncated = invoke("run-dur2-v1", &[]);
    assert!(!truncated.status.success() && truncated.stdout.is_empty());
}
