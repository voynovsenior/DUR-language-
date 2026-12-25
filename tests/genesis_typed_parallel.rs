#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_parallel as par, genesis_typed_vm as vm};
#[test]
fn parallel_rows_match_serial_and_preserve_distinct_traps() {
    let m=ir::lower("int add(int a,int b){return a+b;}bool less(int a,int b){return a<b;}int div(int a,int b){return a/b;}int main(){return 0;}").unwrap();
    let jobs = vec![
        par::Job {
            function: "add".into(),
            args: vec![vm::Value::Int(20), vm::Value::Int(22)],
        },
        par::Job {
            function: "add".into(),
            args: vec![vm::Value::Int(i64::MAX), vm::Value::Int(1)],
        },
        par::Job {
            function: "less".into(),
            args: vec![vm::Value::Int(0), vm::Value::Int(1)],
        },
        par::Job {
            function: "div".into(),
            args: vec![vm::Value::Int(1), vm::Value::Int(0)],
        },
    ];
    for workers in [1, 2, 4, 8] {
        let report = par::execute(&m, &jobs, workers, 128, 64).unwrap();
        assert_eq!(report.workers_started, workers.min(jobs.len()));
        assert_eq!(report.total_fuel_limit, 128 * jobs.len() as u64);
        assert_eq!(report.concurrent_slot_limit, 64 * report.workers_started);
        for (i, (row, job)) in report.rows.iter().zip(&jobs).enumerate() {
            assert_eq!(row.index, i);
            assert_eq!(row.worker, i % report.workers_started);
            assert_eq!(
                row.result,
                vm::execute_with_slot_budget(&m, &job.function, &job.args, 128, 64).unwrap()
            );
        }
        assert_eq!(report, par::execute(&m, &jobs, workers, 128, 64).unwrap());
    }
    let low = par::execute(&m, &jobs, 3, 0, 64).unwrap();
    assert!(low.rows.iter().all(|r|matches!(&r.result.report.outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::FuelExhausted)));
}
#[test]
fn entire_batch_validated_before_workers_and_caps_fail_closed() {
    let m = ir::lower("int add(int a,int b){return a+b;}int main(){return 0;}").unwrap();
    let good = par::Job {
        function: "add".into(),
        args: vec![vm::Value::Int(1), vm::Value::Int(2)],
    };
    for bad in [
        par::Job {
            function: "missing".into(),
            args: vec![],
        },
        par::Job {
            function: "add".into(),
            args: vec![vm::Value::Int(1)],
        },
        par::Job {
            function: "add".into(),
            args: vec![vm::Value::Bool(true), vm::Value::Int(1)],
        },
    ] {
        assert!(par::execute(&m, &[good.clone(), bad], 2, 10, 64).is_err());
    }
    assert!(par::execute(&m, &[], 2, 10, 64).is_err());
    assert!(par::execute(&m, &vec![good.clone(); 65], 2, 10, 64).is_err());
    assert!(par::execute(&m, std::slice::from_ref(&good), 0, 10, 64).is_err());
    assert!(par::execute(&m, std::slice::from_ref(&good), 9, 10, 64).is_err());
    assert!(par::execute(&m, std::slice::from_ref(&good), 1, 65537, 64).is_err());
    assert!(par::execute(&m, std::slice::from_ref(&good), 1, 10, 4097).is_err());
    assert!(par::execute(&m, std::slice::from_ref(&good), 1, 10, 0).is_err());
}
