#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_flow as flow, genesis_typed_vm as vm};
use flow::{
    Argument::{Literal, ResultOf},
    Task, TaskOutcome,
};
fn task(function: &str, args: Vec<flow::Argument>) -> Task {
    Task {
        function: function.into(),
        args,
    }
}
fn n(value: i64) -> flow::Argument {
    Literal(vm::Value::Int(value))
}
#[test]
fn dependency_traps_cancel_only_dependents_and_propagate() {
    let m = ir::lower(
        "int add(int a,int b){return a+b;}int div(int a,int b){return a/b;}int main(){return 0;}",
    )
    .unwrap();
    let tasks = vec![
        task("div", vec![n(1), n(0)]),
        task("add", vec![n(i64::MAX), n(1)]),
        task("add", vec![ResultOf(1), ResultOf(0)]),
        task("add", vec![n(20), n(22)]),
        task("add", vec![ResultOf(3), n(1)]),
        task("add", vec![ResultOf(2), ResultOf(4)]),
    ];
    for workers in [1, 2, 8] {
        let r = flow::execute(&m, &tasks, workers, 128, 64).unwrap();
        assert_eq!(r.workers_per_wave, vec![workers.min(3), 1, 0]);
        assert_eq!(r.rows[2].outcome, TaskOutcome::Cancelled { predecessor: 0 });
        assert_eq!(r.rows[5].outcome, TaskOutcome::Cancelled { predecessor: 2 });
        assert!(
            matches!(&r.rows[4].outcome,TaskOutcome::Executed{result,..} if result.report.outcome==vm::Outcome::Value(vm::Value::Int(43)))
        );
        assert_eq!(r, flow::execute(&m, &tasks, workers, 128, 64).unwrap());
    }
}
#[test]
fn preflight_rejects_invalid_even_when_predecessor_would_trap() {
    let m =
        ir::lower("int div(int a,int b){return a/b;}bool yes(){return true;}int main(){return 0;}")
            .unwrap();
    let trap = task("div", vec![n(1), n(0)]);
    for bad in [
        task("missing", vec![ResultOf(0)]),
        task("div", vec![ResultOf(1), n(1)]),
        task("div", vec![ResultOf(0), Literal(vm::Value::Bool(true))]),
        task("div", vec![ResultOf(0)]),
    ] {
        assert!(flow::execute(&m, &[trap.clone(), bad], 2, 128, 64).is_err());
    }
    assert!(flow::execute(
        &m,
        &[
            trap,
            task("yes", vec![]),
            task("div", vec![ResultOf(1), n(1)])
        ],
        2,
        128,
        64
    )
    .is_err());
}
