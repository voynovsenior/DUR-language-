#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_import_c::import_c, genesis_typed_vm as vm};
const SOURCE: &str = include_str!("../examples/genesis/import/typed_c_ranges.c");
fn wrap(body: &str) -> String {
    format!("#include <stdint.h>\nint64_t main(void){{ int64_t x=INT64_C(0); {body} return x; }}")
}
#[test]
fn arithmetic_endpoints_and_dead_ranges() {
    for (start, end, want) in [
        ("INT64_MIN", "-INT64_C(9223372036854775806)", i64::MIN + 1),
        ("INT64_C(9223372036854775806)", "INT64_MAX", i64::MAX - 1),
        ("INT64_MAX", "INT64_MIN", 0),
        ("INT64_C(0)", "INT64_C(32)", 31),
    ] {
        let c = wrap(&format!("for(int64_t k={start};k<{end};k++){{x=k;}}"));
        let m = ir::lower(&import_c(&c).unwrap()).unwrap();
        assert_eq!(
            vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(want))
        );
    }
    let c = wrap("for(int64_t i=INT64_C(2);i<INT64_C(1);i++){x=INT64_MAX;} x+=INT64_C(1);");
    assert!(import_c(&c).is_ok());
    assert!(import_c(SOURCE).is_ok());
}
#[test]
fn refuses_noncanonical_scope_and_arithmetic() {
    for body in [
 "for(int64_t k=INT64_MIN;k<INT64_MAX;k++){x=k;}",
 "for(int64_t k=INT64_C(0);k<=INT64_MAX;k++){x=k;}",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);++k){x=k;}",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);x++){x=k;}",
 "for(int64_t x=INT64_C(0);x<INT64_C(3);x++){x=x;}",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);k++){k+=INT64_C(1);}",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);k++){x=k;} x=k;",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);k++){break;}",
 "for(int64_t k=-INT64_C(1);k<INT64_C(2);k++){x/=k;}",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);k++){x=INT64_MAX;x+=k;}",
 "x=INT64_C(1); x++;",
 "for(int64_t k=INT64_C(0);k<INT64_C(3);k++){x=k;} for(int64_t j=INT64_C(0);j<INT64_C(2);j++){x=j;}",
 ] {
   assert!(import_c(&wrap(body)).is_err(),"{body}");
 }
}
