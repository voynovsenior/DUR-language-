#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_c::import_c,
    genesis_typed_vm as vm,
};
const SRC: &str = include_str!("../examples/genesis/import/typed_c_range_joins.c");
fn wrap(body: &str) -> String {
    format!("#include <stdint.h>\n#include <stdbool.h>\nint64_t main(void){{int64_t x=INT64_C(0);{body}return x;}}")
}
#[test]
fn exact_selected_continuation_same_name_and_distinct() {
    let m = ir::lower(&import_c(SRC).unwrap()).unwrap();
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
    let s=wrap("for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=i;}for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=i;} const int64_t i=INT64_C(40);x+=i;");
    let m = ir::lower(&import_c(&s).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    for body in [
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}x=i;for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=i;}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x+=i;}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}if(i==INT64_C(1)){x=INT64_C(1);}else{x=INT64_C(0);}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t i=INT64_C(0);i<INT64_C(0);i++){x+=INT64_C(1);}x=i;",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t i=INT64_C(0);i<INT64_C(2);i++){i=INT64_C(0);}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}if(true){x=INT64_MAX;}else{x=INT64_MAX;}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x+=INT64_C(1);}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}if(true){x=INT64_C(1);}else{x=INT64_C(2);}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x+=INT64_C(1);}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}for(int64_t j=INT64_C(0);j<INT64_C(2);j++){for(int64_t k=INT64_C(0);k<INT64_C(2);k++){x+=k;}}",
 "for(int64_t i=INT64_C(0);i<INT64_C(2);i++){x+=INT64_C(1);}int64_t i=INT64_C(2);x^=INT64_C(1);",
 ] {
  assert!(import_c(&wrap(body)).is_err(),"{body}");
 }
}
