#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn compile_time_calls_fold_to_constants_and_skip_lazy_traps() {
    let source="pure int add(int a,int b){return a+b;}pure bool bad(){return 1/0==0;}int main(){comptime int x=add(20,22);comptime bool ok=false&&bad();comptime int y=add(x,1);if(ok){return 0;}else{return y;}}";
    assert!(durc::next::check(source).is_err());
    let m = ir::lower(source).unwrap();
    assert_eq!(m.functions.len(), 3); // no synthetic helper propagates to output
    let main = m.functions.iter().find(|f| f.name == "main").unwrap();
    assert!(!main
        .ops
        .iter()
        .any(|op| matches!(op, ir::Op::Call(_) | ir::Op::Add)));
    assert!(
        main.ops.contains(&ir::Op::Const(42))
            && main.ops.contains(&ir::Op::Const(43))
            && main.ops.contains(&ir::Op::Bool(false))
    );
    let r = vm::execute(&m, "main", &[], 128, 128).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(43)));
    assert!(r.trace.iter().all(|e| e.function == "main"));
}
#[test]
fn checked_compile_time_trap_and_dynamic_inputs_fail_closed() {
    for (s,needle) in [
        ("pure int div(int x){return 1/x;}int main(){comptime int x=div(0);return 42;}","DivisionByZero"),
        ("pure int add(int x){return x+1;}int main(){comptime int x=add(9223372036854775807);return 42;}","Overflow"),
        ("int f(int n){comptime int x=n;return x;}int main(){return f(0);}","runtime or forward"),
        ("int main(){int n=42;comptime int x=n;return x;}","runtime or forward"),
        ("int hidden(){return 42;}int main(){comptime int x=hidden();return x;}","explicit ordinary pure"),
        ("int main(){if(true){comptime int a=1;return a;}else{return 0;}}","root declarations"),
    ] {
        let error=ir::lower(s).unwrap_err();assert!(error.contains(needle),"{s}: {error}");
    }
}
