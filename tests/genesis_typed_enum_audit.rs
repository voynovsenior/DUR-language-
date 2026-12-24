#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn rejects_unsafe_abi_uninitialized_shadowed_and_recursion() {
    for source in [
 "extern int source(); enum E{V(int),N} int main(){E e=E::V(source());match(e){_=>{return 42;}}}",
 "enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{unsafe{return 0;}}}}",
 "enum E{V(int),N} E f(){return E::V(42);} int main(){E e=f();match(e){_=>{return 0;}}}",
 "enum E{V(int),N} int f(E a){match(a){E::V(x)=>{return x;},_=>{return 0;}}} int main(){return f(E::N);}",
 "enum E{V(int),N} int main(){E e=E::V(true);match(e){_=>{return 42;}}}",
 "enum E{V(int),N} int main(){E e=E::V(x);match(e){_=>{return 42;}}}",
 "enum E{V(int),N} int main(){E e=E::V(42);match(e){_=>{return 0;},E::V(x)=>{return x;}}}",
 "enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},E::N=>{return main();}}}",
 "enum E{V(int),N} int rec(){E e=E::V(42);match(e){E::V(x)=>{return x;},E::N=>{return helper();}}}int helper(){return rec();}int main(){return rec();}",
 "enum E{V(int),N} int main(){E e=E::V(main());match(e){_=>{return 42;}}}",
 "enum E{V(int),N} int f(int x){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return 0;}}}int main(){return f(1);}",
 "enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(e)=>{return e;},_=>{return 0;}}}",
 "enum E{V(int),N} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return absent();}}}",
 ]{assert!(ir::lower(source).is_err(),"unexpected admission: {source}");}
}
#[test]
fn payload_fuel_and_fieldless_condition_evaluation() {
    let source="enum E{V(int,bool),N} int twice(int x){return x+x;} int main(){E e=E::V(twice(21),false);match(e){E::V(v,_)=>{return v;},_=>{return 0;}}}";
    let m = ir::lower(source).unwrap();
    let full = vm::execute(&m, "main", &[], 10000, 0).unwrap();
    assert_eq!(full.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    for fuel in 0..full.fuel_used {
        let r = vm::execute(&m, "main", &[], fuel, 0).unwrap();
        assert!(matches!(r.outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::FuelExhausted));
    }
    assert_eq!(
        vm::execute(&m, "main", &[], full.fuel_used, 0)
            .unwrap()
            .outcome,
        full.outcome
    );
    let fault="enum E{A,B} int main(){mut E e=E::A;if(1/0==0){e=E::A;}else{e=E::B;}match(e){_=>{return 42;}}}";
    let r = vm::execute(&ir::lower(fault).unwrap(), "main", &[], 10000, 0).unwrap();
    assert!(matches!(r.outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::DivisionByZero));
}
#[test]
fn rejects_expanded_call_budget_and_wrong_runtime_type() {
    let mut source = String::from("enum E{V(int),N} int f0(int x){return x;}");
    for i in 1..20 {
        source.push_str(&format!(
            "int f{i}(int x){{return f{}(x)+f{}(x);}}",
            i - 1,
            i - 1
        ));
    }
    source.push_str("int main(){E e=E::V(f19(1));match(e){_=>{return 42;}}}");
    let error = ir::lower(&source).unwrap_err();
    assert!(error.contains("budget"), "{error}");
    let module=ir::lower("enum E{V(int),N} int f(int x){E e=E::V(x);match(e){E::V(n)=>{return n;},_=>{return 0;}}}int main(){return f(42);}").unwrap();
    assert!(vm::execute(&module, "f", &[vm::Value::Bool(true)], 100, 0).is_err());
    assert!(vm::execute(&module, "f", &[], 100, 0).is_err());
}
