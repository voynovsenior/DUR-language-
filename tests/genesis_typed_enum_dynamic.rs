#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_vm as vm};
const BODY: &str = "enum E{A(int,bool),B(int),C} int id(int x){return x;} int f(bool choice,int x){mut E e=E::A(id(x),false);if(choice){e=E::B(id(x)+1);}else{e=E::A(id(x),true);}match(e){E::A(a,b)=>{return a+1;},E::B(b)=>{return b;},_=>{return 0;}}} int main(){return f(true,41);}";
#[test]
fn dynamic_payload_branches_and_scalar_recovery() {
    let m = ir::lower(BODY).unwrap();
    let wire = ir::decode(&m.encode()).unwrap();
    assert_eq!(m, wire);
    let rec = ir::lower(&aux::recover(&m).unwrap()).unwrap();
    for b in [false, true] {
        for x in [i64::MIN, -100, -1, 0, 41, 1234, i64::MAX - 1, i64::MAX] {
            let args = [vm::Value::Bool(b), vm::Value::Int(x)];
            let a = vm::execute(&m, "f", &args, 10000, 0).unwrap().outcome;
            let r = vm::execute(&rec, "f", &args, 10000, 0).unwrap().outcome;
            match x.checked_add(1) {
                Some(x) => {
                    assert_eq!(a, vm::Outcome::Value(vm::Value::Int(x)));
                    assert_eq!(a, r);
                }
                None => {
                    assert!(matches!(a,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::Overflow));
                    assert!(matches!(r,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::Overflow));
                }
            }
        }
    }
    for target in ["c", "rust", "python", "go"] {
        assert!(durc::next::genesis_typed_morph::emit(&m, target).is_ok());
    }
}
#[test]
fn eager_initial_payload_and_only_selected_branch() {
    for (init, yes, no, b, kind) in [
        ("1/0", "42", "42", true, Some(vm::TrapKind::DivisionByZero)),
        (
            "9223372036854775807+1",
            "1/0",
            "42",
            false,
            Some(vm::TrapKind::Overflow),
        ),
        ("0", "1/0", "42", false, None),
        ("0", "42", "1/0", true, None),
        ("0", "1/0", "42", true, Some(vm::TrapKind::DivisionByZero)),
    ] {
        let s = format!(
            "enum E{{A(int),B(int)}} int f(bool b){{mut E e=E::A({init});if(b){{e=E::A({yes});}}else{{e=E::B({no});}}match(e){{E::A(x)=>{{return x;}},E::B(y)=>{{return y;}}}}}} int main(){{return f({b});}}"
        );
        let r = vm::execute(&ir::lower(&s).unwrap(), "main", &[], 10000, 0)
            .unwrap()
            .outcome;
        if let Some(kind) = kind {
            assert!(matches!(r,vm::Outcome::Trap(t) if t.kind==kind));
        } else {
            assert_eq!(r, vm::Outcome::Value(vm::Value::Int(42)));
        }
    }
}
#[test]
fn rejects_unsupported_escaping_and_graphs() {
    for source in [
        "enum E{A(int),B} int f(bool b){mut E e=E::A(2);if(b){e=E::A(4);}else{e=E::B;}match(e){E::A(x)=>{return f(b);},_=>{return 0;}}} int main(){return f(true);}",
        "enum E{A(int),B} int f(bool b){mut E e=E::A(2);if(b){e=E::A(4);}else{e=E::B;}match(e){E::A(x)=>{return x;}}} int main(){return f(true);}",
        "enum E{A(int),B} int f(bool b){mut E e=E::A(2);if(b){e=E::A(4);e=E::B;}else{e=E::B;}match(e){E::A(x)=>{return x;},_=>{return 0;}}} int main(){return f(true);}",
    ] {
        assert!(ir::lower(source).is_err(), "admitted {source}");
    }
}
