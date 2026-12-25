#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_go::import_go,
    genesis_typed_vm as vm,
};
const SRC: &str = include_str!("../examples/genesis/import/typed_go_range_joins.go");
fn wrap(body: &str) -> String {
    format!("package main\nfunc main() int64{{var x int64=0;{body};return x}}")
}
#[test]
fn exact_selected_continuation_same_name_and_distinct() {
    let m = ir::lower(&import_go(SRC).unwrap()).unwrap();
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
fn sequential_scoped_induction_and_witness_refusals() {
    let s=wrap("for i:=int64(0);i<int64(2);i++{x+=i};for i:=int64(0);i<int64(2);i++{x+=i};var i int64=40;x+=i");
    let m = ir::lower(&import_go(&s).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );

    for body in [
 "for i:=int64(0);i<int64(2);i++{x+=1};x=i;for i:=int64(0);i<int64(2);i++{x+=i}",
 "for i:=int64(0);i<int64(2);i++{x+=1};for j:=int64(0);j<int64(2);j++{x+=i}",
 "for i:=int64(0);i<int64(2);i++{x+=1};if i==1{x=1}else{x=0}",
 "for i:=int64(0);i<int64(2);i++{x+=1};for i:=int64(0);i<int64(0);i++{x+=1};x=i",
 "for i:=int64(0);i<int64(2);i++{x+=1};for i:=int64(0);i<int64(2);i++{i=0}",
 "for i:=int64(0);i<int64(2);i++{x+=1};if true{x=9223372036854775807}else{x=9223372036854775807};for j:=int64(0);j<int64(2);j++{x+=1}",
 "for i:=int64(0);i<int64(2);i++{x+=1};if true{x=1}else{x=2};for j:=int64(0);j<int64(2);j++{x+=1}",
 "for i:=int64(0);i<int64(2);i++{x+=1};for j:=int64(0);j<int64(2);j++{for k:=int64(0);k<int64(2);k++{x+=k}}",
 "for i:=int64(0);i<int64(2);i++{x+=1};var i int64=2; x^=1",
 ] {
  assert!(import_go(&wrap(body)).is_err(),"{body}");
 }
}
