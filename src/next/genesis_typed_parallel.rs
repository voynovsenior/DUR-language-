//! Bounded real host worker threads for independent pure typed VM invocations.
//! No shared mutable DUR state, asynchronous language syntax, or general race proof.
use super::genesis_typed::Module;
use super::genesis_typed_aux::plan;
use super::genesis_typed_vm::{self, SlotRunReport, Value};
use std::thread;

pub const MAX_JOBS: usize = 64;
pub const MAX_WORKERS: usize = 8;
pub const MAX_JOB_FUEL: u64 = 65_536;
pub const MAX_JOB_SLOTS: usize = 4096;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Job {
    pub function: String,
    pub args: Vec<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct JobReport {
    pub index: usize,
    /// Deterministic worker ordinal (not an OS thread ID).
    pub worker: usize,
    pub result: SlotRunReport,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BatchReport {
    pub workers_started: usize,
    pub job_fuel: u64,
    pub job_slot_budget: usize,
    pub total_fuel_limit: u64,
    pub concurrent_slot_limit: usize,
    pub rows: Vec<JobReport>,
}

fn preflight(
    module: &Module,
    jobs: &[Job],
    workers: usize,
    fuel: u64,
    slots: usize,
) -> Result<(), String> {
    if jobs.is_empty() || jobs.len() > MAX_JOBS {
        return Err("Genesis parallel requires 1..64 jobs".into());
    }
    if !(1..=MAX_WORKERS).contains(&workers) {
        return Err("Genesis parallel requires 1..8 workers".into());
    }
    if fuel > MAX_JOB_FUEL {
        return Err("Genesis parallel per-job fuel exceeds 65536".into());
    }
    if slots > MAX_JOB_SLOTS {
        return Err("Genesis parallel per-job logical slots exceed 4096".into());
    }
    module.validate()?;
    // Reject the whole batch before spawning any worker if any job has a
    // malformed signature or exceeds the static slot admission bound.
    for (index, job) in jobs.iter().enumerate() {
        let f = module
            .functions
            .iter()
            .find(|f| f.name == job.function)
            .ok_or_else(|| format!("Genesis parallel job {index}: unknown function"))?;
        if f.params.len() != job.args.len() {
            return Err(format!(
                "Genesis parallel job {index}: argument arity mismatch"
            ));
        }
        if !f
            .params
            .iter()
            .zip(&job.args)
            .all(|((_, ty), arg)| *ty == arg.scalar_type())
        {
            return Err(format!(
                "Genesis parallel job {index}: argument type mismatch"
            ));
        }
        plan(module, &job.function)?
            .require_slot_budget(slots)
            .map_err(|why| format!("Genesis parallel job {index}: {why}"))?;
    }
    Ok(())
}

type WorkerResult = (thread::ThreadId, Vec<JobReport>);

fn execute_workers(
    module: &Module,
    jobs: &[Job],
    requested: usize,
    fuel: u64,
    slots: usize,
) -> Result<(BatchReport, Vec<thread::ThreadId>), String> {
    preflight(module, jobs, requested, fuel, slots)?;
    let workers = requested.min(jobs.len());
    let (mut rows, ids) = thread::scope(|scope| {
        let mut handles = Vec::with_capacity(workers);
        let mut failure = None;
        for worker in 0..workers {
            let spawned = thread::Builder::new()
                .name(format!("dur-genesis-job-{worker}"))
                .spawn_scoped(scope, move || -> Result<WorkerResult, String> {
                    let mut out = Vec::new();
                    for index in (worker..jobs.len()).step_by(workers) {
                        let j = &jobs[index];
                        let result = genesis_typed_vm::execute_with_slot_budget(
                            module,
                            &j.function,
                            &j.args,
                            fuel,
                            slots,
                        )
                        .map_err(|why| format!("Genesis parallel job {index}: {why}"))?;
                        out.push(JobReport {
                            index,
                            worker,
                            result,
                        });
                    }
                    Ok((thread::current().id(), out))
                });
            match spawned {
                Ok(handle) => handles.push(handle),
                Err(why) => {
                    failure = Some(format!("Genesis parallel worker creation failed: {why}"));
                    break;
                }
            }
        }
        let mut rows = Vec::with_capacity(jobs.len());
        let mut ids = Vec::with_capacity(workers);
        // Explicitly join every launched worker even if another refused or
        // panicked. No partial result is exposed on infrastructure failure.
        for handle in handles {
            match handle.join() {
                Ok(Ok((id, work))) => {
                    ids.push(id);
                    rows.extend(work);
                }
                Ok(Err(why)) => {
                    if failure.is_none() {
                        failure = Some(why);
                    }
                }
                Err(_) => {
                    if failure.is_none() {
                        failure = Some("Genesis parallel worker panicked".into());
                    }
                }
            }
        }
        match failure {
            Some(why) => Err(why),
            None => Ok((rows, ids)),
        }
    })?;
    rows.sort_unstable_by_key(|row| row.index);
    if rows.len() != jobs.len() || rows.iter().enumerate().any(|(i, row)| i != row.index) {
        return Err("Genesis parallel lost or duplicated row".into());
    }
    Ok((
        BatchReport {
            workers_started: ids.len(),
            job_fuel: fuel,
            job_slot_budget: slots,
            total_fuel_limit: fuel * jobs.len() as u64,
            concurrent_slot_limit: slots * workers,
            rows,
        },
        ids,
    ))
}

/// Actual scoped threads share only an immutable verified module. Every job
/// allocates its own VM Run and logical frame state. Results are returned in
/// input order, including per-job semantic traps; host thread IDs are hidden.
pub fn execute(
    module: &Module,
    jobs: &[Job],
    workers: usize,
    fuel: u64,
    slots: usize,
) -> Result<BatchReport, String> {
    execute_workers(module, jobs, workers, fuel, slots).map(|(report, _)| report)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;
    #[test]
    fn actual_distinct_os_worker_threads_not_calling_thread() {
        let module =
            super::super::genesis_typed::lower("int id(int n){return n;}int main(){return 0;}")
                .unwrap();
        let jobs = (0..12)
            .map(|n| Job {
                function: "id".into(),
                args: vec![Value::Int(n)],
            })
            .collect::<Vec<_>>();
        let (report, ids) = execute_workers(&module, &jobs, 4, 100, 100).unwrap();
        assert_eq!(report.workers_started, 4);
        assert!(ids.iter().all(|id| *id != thread::current().id()));
        assert_eq!(ids.into_iter().collect::<HashSet<_>>().len(), 4);
        assert_eq!(
            report.rows.iter().map(|r| r.index).collect::<Vec<_>>(),
            (0..12).collect::<Vec<_>>()
        );
    }
}
