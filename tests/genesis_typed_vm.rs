#![forbid(unsafe_code)]
use durc::next::genesis_typed::{Function, Module, Op, ScalarType};
use durc::next::genesis_typed_vm::{execute, Outcome, Phase, TrapKind, Value};

use ScalarType::{Bool, Int};
use Value::{Bool as B, Int as I};

fn f(name: &str, params: &[(&str, ScalarType)], ret: ScalarType, ops: Vec<Op>) -> Function {
    Function {
        name: name.into(),
        params: params
            .iter()
            .map(|(name, ty)| ((*name).into(), *ty))
            .collect(),
        ret,
        span: (1, 2),
        ops,
    }
}

fn main_function() -> Function {
    f("main", &[], Int, vec![Op::Const(0), Op::Ret])
}

fn module(mut functions: Vec<Function>) -> Module {
    if !functions.iter().any(|f| f.name == "main") {
        functions.push(main_function());
    }
    functions.sort_by(|a, b| a.name.cmp(&b.name));
    let module = Module { functions };
    module.validate().unwrap();
    module
}

fn unary(name: &str, op: Op, ty: ScalarType, ret: ScalarType) -> Function {
    f(name, &[("x", ty)], ret, vec![Op::Arg(0), op, Op::Ret])
}

fn binary(name: &str, op: Op, ty: ScalarType, ret: ScalarType) -> Function {
    f(
        name,
        &[("x", ty), ("y", ty)],
        ret,
        vec![Op::Arg(0), Op::Arg(1), op, Op::Ret],
    )
}

fn value(m: &Module, name: &str, args: &[Value], expected: Value, fuel_used: u64) {
    let report = execute(m, name, args, 100, 0).unwrap();
    assert_eq!(report.outcome, Outcome::Value(expected));
    assert_eq!(report.fuel_used, fuel_used);
    assert!(report.trace.is_empty() && !report.trace_truncated);
}

fn trap(m: &Module, name: &str, args: &[Value], kind: TrapKind, pc: usize, fuel_used: u64) {
    let report = execute(m, name, args, 100, 0).unwrap();
    let Outcome::Trap(t) = report.outcome else {
        panic!("expected trap")
    };
    assert_eq!(
        (t.kind, t.function.as_str(), t.pc, t.span, report.fuel_used),
        (kind, name, pc, (1, 2), fuel_used)
    );
}

#[test]
fn typed_equality_not_and_explicit_return() {
    let m = module(vec![
        binary("bequal", Op::Eq, Bool, Bool),
        binary("bnotequal", Op::Ne, Bool, Bool),
        binary("iequal", Op::Eq, Int, Bool),
        binary("inotequal", Op::Ne, Int, Bool),
        binary("ilessthan", Op::Lt, Int, Bool),
        unary("flip", Op::Not, Bool, Bool),
        f("literal", &[], Bool, vec![Op::Bool(true), Op::Ret]),
    ]);
    for a in [false, true] {
        for b in [false, true] {
            value(&m, "bequal", &[B(a), B(b)], B(a == b), 4);
            value(&m, "bnotequal", &[B(a), B(b)], B(a != b), 4);
        }
        value(&m, "flip", &[B(a)], B(!a), 3);
    }
    value(&m, "iequal", &[I(i64::MIN), I(i64::MIN)], B(true), 4);
    value(&m, "inotequal", &[I(i64::MIN), I(i64::MAX)], B(true), 4);
    value(&m, "ilessthan", &[I(i64::MIN), I(i64::MAX)], B(true), 4);
    value(&m, "literal", &[], B(true), 2);
    value(&m, "main", &[], I(0), 2);
    assert!(execute(&m, "bequal", &[I(1), B(true)], 100, 0)
        .unwrap_err()
        .contains("type"));
    assert!(execute(&m, "iequal", &[B(true), I(1)], 100, 0)
        .unwrap_err()
        .contains("type"));
    assert!(execute(&m, "flip", &[], 100, 0)
        .unwrap_err()
        .contains("arity"));
    assert!(execute(&m, "missing", &[], 100, 0)
        .unwrap_err()
        .contains("unknown"));
}

#[test]
fn typed_calls_locals_branch_and_trace() {
    // Sorted function 0 is flip; select stores a Bool local which becomes
    // the branch guard. The Int argument must remain a distinct stack value.
    let m = module(vec![
        unary("flip", Op::Not, Bool, Bool),
        f(
            "selectval",
            &[("flag", Bool), ("number", Int)],
            Int,
            vec![
                Op::Arg(0),
                Op::Call(0),
                Op::Bind(0),
                Op::Local(0),
                Op::BranchFalse(7),
                Op::Arg(1),
                Op::Ret,
                Op::Const(0),
                Op::Ret,
            ],
        ),
    ]);
    let first = execute(&m, "selectval", &[B(false), I(42)], 10, 64).unwrap();
    assert_eq!(first.outcome, Outcome::Value(I(42)));
    assert_eq!(first.fuel_used, 10);
    assert_eq!(first.trace.len(), 20);
    assert!(first
        .trace
        .iter()
        .any(|e| e.function == "flip" && e.depth == 2 && e.stack == vec![B(true)]));
    assert!(first
        .trace
        .iter()
        .any(|e| e.function == "selectval" && e.locals == vec![B(true)]));
    assert!(first
        .trace
        .iter()
        .any(|e| e.function == "selectval" && e.stack == vec![I(42)]));
    assert!(first.trace.iter().all(|e| e.span == (1, 2)));
    assert_eq!(
        execute(&m, "selectval", &[B(false), I(42)], 10, 64).unwrap(),
        first
    );
    value(&m, "selectval", &[B(true), I(42)], I(0), 10);
    let capped = execute(&m, "selectval", &[B(false), I(42)], 10, 3).unwrap();
    assert_eq!(capped.outcome, first.outcome);
    assert_eq!(capped.trace, first.trace[..3]);
    assert!(capped.trace_truncated);
}

#[test]
fn arithmetic_boundaries_and_first_trap() {
    let m = module(vec![
        binary("addval", Op::Add, Int, Int),
        binary("subval", Op::Sub, Int, Int),
        binary("mulval", Op::Mul, Int, Int),
        binary("divval", Op::Div, Int, Int),
        binary("remval", Op::Rem, Int, Int),
        binary("band", Op::BitAnd, Int, Int),
        binary("bor", Op::BitOr, Int, Int),
        binary("bxor", Op::BitXor, Int, Int),
        unary("bnot", Op::BitNot, Int, Int),
        unary("negval", Op::Neg, Int, Int),
        binary("shiftleft", Op::Shl, Int, Int),
        binary("shiftright", Op::Shr, Int, Int),
        f(
            "firsttrap",
            &[("x", Int), ("y", Int)],
            Int,
            vec![
                Op::Arg(0),
                Op::Const(1),
                Op::Add,
                Op::Arg(0),
                Op::Arg(1),
                Op::Div,
                Op::Add,
                Op::Ret,
            ],
        ),
    ]);
    value(&m, "addval", &[I(20), I(22)], I(42), 4);
    value(&m, "subval", &[I(100), I(58)], I(42), 4);
    value(&m, "mulval", &[I(6), I(7)], I(42), 4);
    value(&m, "divval", &[I(-7), I(3)], I(-2), 4);
    value(&m, "remval", &[I(-7), I(3)], I(-1), 4);
    value(&m, "band", &[I(-1), I(42)], I(42), 4);
    value(&m, "bor", &[I(32), I(10)], I(42), 4);
    value(&m, "bxor", &[I(32), I(10)], I(42), 4);
    value(&m, "bnot", &[I(i64::MIN)], I(i64::MAX), 3);
    value(&m, "negval", &[I(-42)], I(42), 3);
    value(&m, "shiftleft", &[I(-1), I(63)], I(i64::MIN), 4);
    value(&m, "shiftright", &[I(-7), I(1)], I(-4), 4);
    value(&m, "shiftright", &[I(i64::MIN), I(63)], I(-1), 4);
    trap(&m, "addval", &[I(i64::MAX), I(1)], TrapKind::Overflow, 2, 3);
    trap(&m, "subval", &[I(i64::MIN), I(1)], TrapKind::Overflow, 2, 3);
    trap(&m, "mulval", &[I(i64::MAX), I(2)], TrapKind::Overflow, 2, 3);
    trap(&m, "divval", &[I(1), I(0)], TrapKind::DivisionByZero, 2, 3);
    trap(&m, "remval", &[I(1), I(0)], TrapKind::DivisionByZero, 2, 3);
    trap(
        &m,
        "divval",
        &[I(i64::MIN), I(-1)],
        TrapKind::Overflow,
        2,
        3,
    );
    trap(
        &m,
        "remval",
        &[I(i64::MIN), I(-1)],
        TrapKind::Overflow,
        2,
        3,
    );
    trap(&m, "negval", &[I(i64::MIN)], TrapKind::Overflow, 1, 2);
    trap(&m, "shiftleft", &[I(1), I(63)], TrapKind::Overflow, 2, 3);
    trap(
        &m,
        "shiftleft",
        &[I(0), I(64)],
        TrapKind::InvalidShift,
        2,
        3,
    );
    trap(
        &m,
        "shiftright",
        &[I(0), I(-1)],
        TrapKind::InvalidShift,
        2,
        3,
    );
    trap(
        &m,
        "firsttrap",
        &[I(i64::MAX), I(0)],
        TrapKind::Overflow,
        2,
        3,
    );
    trap(
        &m,
        "firsttrap",
        &[I(1), I(0)],
        TrapKind::DivisionByZero,
        5,
        6,
    );
    // Independent inverse-shift criterion cross-checks the implementation's
    // mathematical i128 signed multiplication at every valid count.
    for lhs in [i64::MIN, -2, -1, 0, 1, 2, i64::MAX] {
        for count in 0..=63 {
            let candidate = lhs.wrapping_shl(count);
            if candidate >> count == lhs {
                value(
                    &m,
                    "shiftleft",
                    &[I(lhs), I(i64::from(count))],
                    I(candidate),
                    4,
                );
            } else {
                trap(
                    &m,
                    "shiftleft",
                    &[I(lhs), I(i64::from(count))],
                    TrapKind::Overflow,
                    2,
                    3,
                );
            }
            value(
                &m,
                "shiftright",
                &[I(lhs), I(i64::from(count))],
                I(lhs >> count),
                4,
            );
        }
    }
}

#[test]
fn trap_in_callee_preserves_callee_pc_and_shared_fuel() {
    let m = module(vec![
        f(
            "calltrap",
            &[("x", Int), ("y", Int)],
            Int,
            vec![Op::Arg(0), Op::Arg(1), Op::Call(1), Op::Ret],
        ),
        binary("danger", Op::Div, Int, Int),
    ]);
    let report = execute(&m, "calltrap", &[I(1), I(0)], 6, 64).unwrap();
    let Outcome::Trap(t) = report.outcome else {
        panic!("expected callee trap")
    };
    assert_eq!(
        (t.kind, t.function.as_str(), t.pc, t.span, report.fuel_used),
        (TrapKind::DivisionByZero, "danger", 2, (1, 2), 6)
    );
    let last = report.trace.last().unwrap();
    assert_eq!(
        (last.function.as_str(), last.op, last.phase, last.depth),
        ("danger", Op::Div, Phase::Before, 2)
    );
    value(&m, "calltrap", &[I(84), I(2)], I(42), 8);
}

#[test]
fn lazy_branch_exact_fuel_and_limits() {
    let m = module(vec![f(
        "guard",
        &[("flag", Bool)],
        Int,
        vec![
            Op::Arg(0),
            Op::BranchFalse(4),
            Op::Const(42),
            Op::Ret,
            Op::Const(1),
            Op::Const(0),
            Op::Div,
            Op::Ret,
        ],
    )]);
    value(&m, "guard", &[B(true)], I(42), 4);
    trap(&m, "guard", &[B(false)], TrapKind::DivisionByZero, 6, 5);
    let short = execute(&m, "guard", &[B(true)], 3, 64).unwrap();
    let Outcome::Trap(t) = short.outcome else {
        panic!("expected budget trap")
    };
    assert_eq!(
        (t.kind, t.pc, short.fuel_used),
        (TrapKind::FuelExhausted, 3, 3)
    );
    assert_eq!(short.trace.len(), 7);
    assert_eq!(
        (
            short.trace.last().unwrap().op,
            short.trace.last().unwrap().phase
        ),
        (Op::Ret, Phase::Before)
    );
    let zero = execute(&m, "guard", &[B(true)], 0, 64).unwrap();
    assert!(
        matches!(zero.outcome,Outcome::Trap(ref t) if t.kind==TrapKind::FuelExhausted && t.pc==0)
    );
    assert_eq!(zero.fuel_used, 0);
    assert_eq!(zero.trace.len(), 1);
    assert!(execute(&m, "guard", &[B(true)], 1_000_001, 0).is_err());
    assert!(execute(&m, "guard", &[B(true)], 1, 4097).is_err());
}

#[test]
fn trace_cell_bound_without_losing_result() {
    let mut ops = Vec::new();
    for index in 0..400 {
        ops.push(Op::Const(index as i64));
        ops.push(Op::Bind(index));
    }
    ops.extend([Op::Local(399), Op::Ret]);
    let m = module(vec![f("manylocals", &[], Int, ops)]);
    let report = execute(&m, "manylocals", &[], 802, 4096).unwrap();
    assert_eq!(report.outcome, Outcome::Value(I(399)));
    assert_eq!(report.fuel_used, 802);
    assert!(report.trace_truncated);
    let cells: usize = report
        .trace
        .iter()
        .map(|e| e.stack.len() + e.locals.len())
        .sum();
    assert!(cells <= 65_536);
    assert!(report.trace.len() < 1604);
    assert!(execute(&m, "manylocals", &[], 802, 0)
        .unwrap()
        .trace
        .is_empty());
}

#[test]
fn malformed_modules_refused_before_execution() {
    let bad_functions = [
        f("main", &[], Bool, vec![Op::Bool(true), Op::Ret]),
        f("main", &[], Int, vec![Op::Const(0)]),
        f("main", &[], Int, vec![Op::Bool(true), Op::Ret]),
        f("main", &[], Int, vec![Op::Const(0), Op::Not, Op::Ret]),
        f(
            "main",
            &[],
            Int,
            vec![Op::Const(0), Op::Bool(false), Op::Eq, Op::Ret],
        ),
        f("main", &[], Int, vec![Op::Bind(0), Op::Const(0), Op::Ret]),
    ];
    for bad in bad_functions {
        let module = Module {
            functions: vec![bad],
        };
        assert!(execute(&module, "main", &[], 100, 0).is_err());
    }
}

#[test]
fn actual_typed_source_roundtrip_lazy_bool_call() {
    use durc::next::genesis_typed::{decode, lower};
    let source = "bool danger(int x){return 1/x>0;} bool flip(bool x){return !x;} \
                  int main(){bool ready=flip(false);if(ready||danger(0)){return 42;}else{return 0;}}";
    let compiled = lower(source).unwrap();
    let wire = compiled.encode();
    assert!(wire.starts_with("DURIR 8 i64-bool-checked\n"));
    let m = decode(&wire).unwrap();
    assert_eq!(m, compiled);
    assert!(durc::next::genesis::decode(&wire).is_err());
    let report = execute(&m, "main", &[], 10, 64).unwrap();
    assert_eq!(
        (report.outcome, report.fuel_used),
        (Outcome::Value(I(42)), 10)
    );
    assert!(!report.trace.iter().any(|e| e.function == "danger"));
    assert!(report
        .trace
        .iter()
        .any(|e| e.function == "flip" && e.depth == 2));
    assert!(report
        .trace
        .iter()
        .any(|e| e.function == "main" && e.locals == vec![B(true)]));
    let danger = execute(&m, "danger", &[I(0)], 100, 64).unwrap();
    assert!(
        matches!(danger.outcome,Outcome::Trap(ref t) if t.kind==TrapKind::DivisionByZero && t.pc==2)
    );
    assert_eq!(danger.fuel_used, 3);
}
