#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_python::import_python,
    genesis_typed_vm as vm,
};
const SRC: &str = include_str!("../examples/genesis/import/typed_python_range_joins.py");
fn wrap(body: &str) -> String {
    format!("def main() -> int:\n    x: int = 0\n    {body}\n    return x\n")
}
#[test]
fn exact_selected_continuation_same_name_and_distinct() {
    let m = ir::lower(&import_python(SRC).unwrap()).unwrap();
    let rec = ir::lower(&aux::recover(&m).unwrap()).unwrap();
    for q in [&m, &rec] {
        for (name, want) in [("main", 42), ("empty", 42), ("edge", i64::MAX - 1)] {
            assert_eq!(
                vm::execute(q, name, &[], 65536, 0).unwrap().outcome,
                vm::Outcome::Value(vm::Value::Int(want))
            );
        }
        for seed in [i64::MIN, i64::MAX, 0, 42, -42] {
            for flag in [true, false] {
                let mut x = seed;
                for i in -2..3 {
                    x ^= i;
                }
                if flag {
                    x ^= 20;
                }
                for i in 1..3 {
                    x ^= i;
                }
                assert_eq!(
                    vm::execute(
                        q,
                        "sample",
                        &[vm::Value::Int(seed), vm::Value::Bool(flag)],
                        65536,
                        0
                    )
                    .unwrap()
                    .outcome,
                    vm::Outcome::Value(vm::Value::Int(x))
                );
            }
        }
    }
}
#[test]
fn scoped_induction_and_witness_refusals() {
    for body in [
 "for i in range(2):\n        x += 1\n    x = i\n    for i in range(2):\n        x += i",
 "for i in range(2):\n        x += 1\n    for j in range(2):\n        x += i",
 "for i in range(2):\n        x += 1\n    for j in range(i):\n        x += j",
 "for i in range(2):\n        x += 1\n    if i == 1:\n        x = 1\n    else:\n        x = 0",
 "for i in range(2):\n        x += 1\n    for i in range(0):\n        x += 1\n    x = i",
 "for i in range(2):\n        x += 1\n    for i in range(2):\n        i = 0",
 "for i in range(2):\n        x += 1\n    i: int = 2\n    for i in range(2):\n        x += 1",
 "for i in range(2):\n        x += 1\n    if True:\n        x = 9223372036854775807\n    else:\n        x = 9223372036854775807\n    for j in range(2):\n        x += 1",
 "for i in range(2):\n        x += 1\n    if True:\n        x = 1\n    else:\n        x = 2\n    for j in range(2):\n        x += 1",
 "for i in range(2):\n        x += 1\n    for j in range(2):\n        for k in range(2):\n            x += k",
 ]{
  assert!(import_python(&wrap(body)).is_err(),"{body}");
 }
}
