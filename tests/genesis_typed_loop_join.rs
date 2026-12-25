#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_vm as vm};
fn run(s: &str, flag: bool) -> vm::RunReport {
    let m = ir::lower(s).unwrap();
    vm::execute(&m, "f", &[vm::Value::Bool(flag)], 65536, 4096).unwrap()
}
const SOURCE:&str="int step(int n){return n;} bool bad(){return 1/0==0;} int f(bool b){mut int x=10;for(int i in -1..2){x+=step(i);}if(b||bad()){x+=2;}else{x=0;}for(int j in 1..4){x+=step(j);}x+=24;return x;} int main(){return f(true);}";
#[test]
fn mixed_order_and_lazy() {
    let m = ir::lower(SOURCE).unwrap();
    let got = run(SOURCE, true);
    assert_eq!(got.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(
        got.trace
            .iter()
            .filter(|e| e.function == "step" && e.pc == 0 && e.phase == vm::Phase::Before)
            .count(),
        6
    );
    assert!(!got.trace.iter().any(|e| e.function == "bad"));
    let vm::Outcome::Trap(t) = run(SOURCE, false).outcome else {
        panic!("missing lazy-selected trap")
    };
    assert_eq!(t.kind, vm::TrapKind::DivisionByZero);
    let r = run(SOURCE, false);
    assert_eq!(
        r.trace
            .iter()
            .filter(|e| e.function == "step" && e.pc == 0 && e.phase == vm::Phase::Before)
            .count(),
        3
    );
    let recovered = ir::lower(&aux::recover(&m).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&recovered, "f", &[vm::Value::Bool(true)], 65536, 0)
            .unwrap()
            .outcome,
        got.outcome
    );
}
#[test]
fn sequential_empty_and_first_trap() {
    for (s,k) in [
 ("int f(bool b){mut int x=0;for(int i in 0..2){x+=1;}if(b){x=9223372036854775807;}else{x=0;}for(int j in 0..2){x+=1;}x=1/0;return x;}int main(){return f(true);}",vm::TrapKind::Overflow),
 ("int f(bool b){mut int x=0;for(int i in 0..2){x+=1/(1-i);}if(b){x=9223372036854775807;}else{x=0;}for(int j in 0..2){x+=1;}return x;}int main(){return f(true);}",vm::TrapKind::DivisionByZero)
 ]{
 let vm::Outcome::Trap(t)=run(s,true).outcome else{panic!("missing trap")};assert_eq!(t.kind,k);
 }
    let s="int f(bool b){mut int x=40;for(int i in 2..1){x=1/0;}for(int i in 0..2){x+=1;}return x;}int main(){return f(true);}";
    assert_eq!(run(s, true).outcome, vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn rejects_erased_recursion_nested_and_budget() {
    for s in [
 "int f(int n){mut int x=n;for(int i in 1..0){x=f(n);}for(int j in 0..1){x+=j;}return x;}int main(){return f(1);}",
 "int main(){mut int x=0;for(int i in 0..1){if(i==1){x=1;}else{x=2;}}for(int j in 0..1){x+=j;}return x;}",
 "int main(){mut int x=0;for(int i in 0..1){x+=1;}if(true){for(int i in 0..1){x+=1;}}else{x=0;}return x;}",
 ] {assert!(ir::lower(s).is_err(),"{s}");}
    let x = format!(
        "int main(){{mut int x=0;{}return x;}}",
        "for(int i in 0..1){x+=1;}".repeat(9)
    );
    assert!(ir::lower(&x).is_err());
}
