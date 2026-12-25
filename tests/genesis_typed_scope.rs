#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn nested_shadows_initializer_outer_and_mutation_restores_binding() {
    let source="int f(int x){mut int y=0;{int x=x+1;y=x;}{mut int x=20;{int x=x+1;y+=x;}}return y+x;}int main(){return f(10);}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    let result = vm::execute(&m, "main", &[], 128, 128).unwrap();
    assert_eq!(result.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    let recovered = durc::next::genesis_typed_aux::recover(&m).unwrap();
    assert_eq!(
        vm::execute(&ir::lower(&recovered).unwrap(), "main", &[], 128, 0)
            .unwrap()
            .outcome,
        result.outcome
    );
}
#[test]
fn eager_unused_local_trap_and_final_scoped_terminal() {
    let source="int f(int x){ {int x=x+1; {bool b=x>0;if(b){return x;}else{return 42;}}} } int main(){return f(41);}";
    let m = ir::lower(source).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 128, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    let src = "int f(int x){{int unused=1/x;}return 42;}int main(){return f(1);}";
    let m = ir::lower(src).unwrap();
    assert!(
        matches!(vm::execute(&m,"f",&[vm::Value::Int(0)],128,0).unwrap().outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::DivisionByZero)
    );
}
#[test]
fn scope_leak_immutable_assignment_and_unsupported_shapes_refused() {
    // Phase75 admits checked local loans inside bounded lexical scopes.
    let m = ir::lower("int main(){{int x=1;ref int v=ref x;}return 42;}").unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 128, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    for s in [
        "int main(){{int x=42;}return x;}",
        "int main(){int x=1;{x=2;}return x;}",
        "int main(){{int x=1;int x=2;}return 42;}",
        "int main(){{auto x=42;}return 0;}",
        "int main(){{int x=42;if(true){return x;}else{return 0;}}return 0;}",
        "int main(){{mut int x=1;while(x<3){x+=1;}}return 42;}",
        "int main(){{int x=1;ref int v=ref x;}return *v;}",
    ] {
        assert!(ir::lower(s).is_err(), "{s}");
    }
}
