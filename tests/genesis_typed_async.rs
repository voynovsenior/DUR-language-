#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_async as a, genesis_typed_flow as flow,
    genesis_typed_vm as vm,
};
#[test]
fn typed_future_source_lowers_to_real_flow_and_preserves_return_and_trap() {
    let m=ir::lower("int add(int a,int b){return a+b;}bool pos(int x){return x>0;}int select(bool b,int x,int y){if(b){return x;}else{return y;}}int div(int a,int b){return a/b;}int main(){return 0;}").unwrap();
    let p=a::lower(&m,"async flow { int answer = spawn add(20,22); bool positive = spawn pos(await answer); int selected = spawn select(await positive,await answer,0); int trap = spawn div(1,0); int cancelled = spawn add(await trap,0); await selected; await cancelled; }").unwrap();
    assert_eq!(
        p.names,
        ["answer", "positive", "selected", "trap", "cancelled"]
    );
    assert_eq!(p.awaited, [2, 4]);
    assert_eq!(
        a::encode(&p),
        "DURFLOW 1\njob add 20 22\njob pos @0\njob select @1 @0 0\njob div 1 0\njob add @3 0\n"
    );
    let r = flow::execute(&m, &p.tasks, 4, 128, 64).unwrap();
    assert_eq!(r.workers_per_wave, [2, 1, 1]);
    assert!(
        matches!(&r.rows[2].outcome,flow::TaskOutcome::Executed{result,..} if result.report.outcome==vm::Outcome::Value(vm::Value::Int(42)))
    );
    assert_eq!(
        r.rows[4].outcome,
        flow::TaskOutcome::Cancelled { predecessor: 3 }
    );
}
#[test]
fn rejects_unobserved_or_ill_typed_futures() {
    let m = ir::lower(
        "int add(int a,int b){return a+b;}bool pos(int x){return x>0;}int main(){return 0;}",
    )
    .unwrap();
    for s in [
        "async flow { int a=spawn add(1,2); }",
        "async flow { int a=spawn add(1,2);int b=spawn add(1,2);await a; }",
        "async flow { bool a=spawn add(1,2);await a; }",
        "async flow { int a=spawn add(await a,2);await a; }",
        "async flow { int a=spawn add(1,2);int b=spawn add(a,2);await b; }",
        "async flow { int a=spawn add(1,2);await a;await a; }",
        "async flow { int a=spawn add(1,2);await a;int b=spawn add(1,2);await b; }",
        "async flow { bool b=spawn pos(2);int a=spawn add(await b,2);await a; }",
    ] {
        assert!(a::lower(&m, s).is_err(), "{s}");
    }
}
