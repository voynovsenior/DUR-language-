#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn shared_and_exclusive_direct_loans_preserve_exact_scalar_owner() {
    let source="int f(int x){ref int p=ref x;ref int q=ref x;return *p+*q;}int main(){mut int owner=20;mut ref int p=mut ref owner;*p=*p+1;int old=*p;mut ref int q=mut ref owner;*q=*q+old;return owner+f(0);}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    let r = vm::execute(&m, "main", &[], 128, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    let r = vm::execute(&m, "f", &[vm::Value::Int(21)], 128, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn bool_and_ordered_checked_traps_through_write() {
    let src="bool f(){mut bool x=false;mut ref bool p=mut ref x;*p=!*p;return x;}int main(){if(f()){return 42;}else{return 0;}}";
    let m = ir::lower(src).unwrap();
    assert_eq!(
        vm::execute(&m, "f", &[], 128, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Bool(true))
    );
    let src="int f(int n){mut int x=n;mut ref int p=mut ref x;*p=*p+1;int y=1/0;return y;}int main(){return 0;}";
    let m = ir::lower(src).unwrap();
    for (n, kind) in [
        (i64::MAX, vm::TrapKind::Overflow),
        (0, vm::TrapKind::DivisionByZero),
    ] {
        assert!(
            matches!(vm::execute(&m,"f",&[vm::Value::Int(n)],128,0).unwrap().outcome,vm::Outcome::Trap(t) if t.kind==kind)
        );
    }
}
#[test]
fn original_conflict_diagnostics_survive_before_scalar_erasure() {
    for body in [
        "ref int p=ref x;x=42;return *p;",
        "mut ref int p=mut ref x;int read=x;return *p+read;",
        "mut ref int p=mut ref x;mut ref int q=mut ref x;return *p+*q;",
        "ref int p=ref x;mut ref int q=mut ref x;return *p+*q;",
    ] {
        let source = format!("int main(){{mut int x=21;{body}}}");
        let e = ir::lower(&source).unwrap_err();
        assert!(e.contains("DUR-O002"), "{source}: {e}");
    }
    for s in [
        "int main(){mut int x=1;mut ref int p=mut ref x;mut ref int q=mut ref p;return *q;}",
        "int main(){int x=1;mut ref int p=mut ref x;return *p;}",
        "int main(){int x=1;ref int p=ref x;*p=42;return x;}",
        "int f(ref int x){return *x;}int main(){int x=1;ref int p=ref x;return f(p);}",
        "int main(){int x=1;ref int p=ref x;return p;}",
    ] {
        assert!(ir::lower(s).is_err(), "{s}");
    }
}
