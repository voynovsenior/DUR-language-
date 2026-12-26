#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn inherited_and_explicit_override_are_independent() {
    let source="trait A{pure static Self keep(Self x){return x;}}impl A for int{}impl A for bool{static bool keep(bool x){return !x;}}int main(){if(A::bool::keep(false)){return A::int::keep(42);}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let m=ir::lower(source).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(),m);
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn default_calls_explicit_qualified_method_and_checked_overflow() {
    let source="trait A{pure static int inc(Self x);pure static int twice(Self x){return A::Self::inc(x)+A::Self::inc(x);}}impl A for int{static int inc(int x){return x+1;}}int main(){return A::int::twice(20);}";
    assert!(durc::next::check(source).is_ok());
    let m=ir::lower(source).unwrap();
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    let x=vm::execute(&m,"__genesis_trait_A_i64_twice",&[vm::Value::Int(i64::MAX)],65536,0).unwrap();
    assert!(matches!(x.outcome,vm::Outcome::Trap(_)));
}
#[test]
fn invalid_overridden_default_still_refused() {
    for s in [
        "trait A{pure static Self f(Self x){return 42;}}impl A for bool{static bool f(bool x){return x;}}int main(){if(A::bool::f(true)){return 42;}else{return 0;}}",
        "trait A{pure static int f(Self x){return print_text(\"x\");}}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}",
        "trait A{pure static int f(Self x){mut int a=1;return a;}}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}",
    ] { assert!(ir::lower(s).is_err(),"{s}"); }
}
