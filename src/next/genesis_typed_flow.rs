//! Bounded typed task dependencies, scheduled in deterministic host-worker waves.
use super::genesis_typed::{Module, ScalarType};
use super::genesis_typed_aux::plan;
use super::genesis_typed_parallel as par;
use super::genesis_typed_vm::{Outcome, SlotRunReport, Value};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Argument {
    Literal(Value),
    ResultOf(usize),
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Task {
    pub function: String,
    pub args: Vec<Argument>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum TaskOutcome {
    Executed {
        worker: usize,
        result: SlotRunReport,
    },
    Cancelled {
        predecessor: usize,
    },
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Row {
    pub index: usize,
    pub wave: usize,
    pub outcome: TaskOutcome,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Report {
    pub rows: Vec<Row>,
    pub workers_per_wave: Vec<usize>,
    pub total_fuel_limit: u64,
    pub concurrent_slot_limit: usize,
}

/// Results can only reference earlier task indices. All signatures, resource
/// limits and types are checked before any job is run, even cancelled jobs.
fn schedule(
    module: &Module,
    tasks: &[Task],
    workers: usize,
    fuel: u64,
    slots: usize,
) -> Result<Vec<usize>, String> {
    if !(1..=par::MAX_JOBS).contains(&tasks.len())
        || !(1..=par::MAX_WORKERS).contains(&workers)
        || fuel > par::MAX_JOB_FUEL
        || slots > par::MAX_JOB_SLOTS
    {
        return Err("Genesis flow exceeds task/worker/fuel/slot limits".into());
    }
    module.validate()?;
    let mut types: Vec<ScalarType> = Vec::new();
    let mut waves: Vec<usize> = Vec::new();
    for (index, task) in tasks.iter().enumerate() {
        let f = module
            .functions
            .iter()
            .find(|f| f.name == task.function)
            .ok_or_else(|| format!("Genesis flow task {index}: unknown function"))?;
        if task.args.len() != f.params.len() {
            return Err(format!(
                "Genesis flow task {index}: argument arity mismatch"
            ));
        }
        let mut wave = 0;
        for (arg, (_, expected)) in task.args.iter().zip(&f.params) {
            let ty = match *arg {
                Argument::Literal(value) => value.scalar_type(),
                Argument::ResultOf(dep) => {
                    if dep >= index {
                        return Err(format!(
                            "Genesis flow task {index}: predecessor must be earlier"
                        ));
                    }
                    wave = wave.max(waves[dep] + 1);
                    types[dep]
                }
            };
            if ty != *expected {
                return Err(format!("Genesis flow task {index}: argument type mismatch"));
            }
        }
        plan(module, &task.function)?
            .require_slot_budget(slots)
            .map_err(|why| format!("Genesis flow task {index}: {why}"))?;
        types.push(f.ret);
        waves.push(wave);
    }
    Ok(waves)
}

/// Validate the entire graph and chosen caps without starting workers.
pub fn validate(
    module: &Module,
    tasks: &[Task],
    workers: usize,
    fuel: u64,
    slots: usize,
) -> Result<(), String> {
    schedule(module, tasks, workers, fuel, slots).map(|_| ())
}

/// Deterministically await each prior dependency wave. A predecessor trap or
/// cancellation prevents the dependent task from executing at all. The lowest
/// failing direct predecessor index is reported, not wall-clock failure order.
/// Independent tasks still execute. No cancellation of already-running work.
pub fn execute(
    module: &Module,
    tasks: &[Task],
    workers: usize,
    fuel: u64,
    slots: usize,
) -> Result<Report, String> {
    let waves = schedule(module, tasks, workers, fuel, slots)?;
    let mut rows: Vec<Option<Row>> = vec![None; tasks.len()];
    let mut workers_per_wave = Vec::new();
    for wave in 0..=waves
        .iter()
        .copied()
        .max()
        .ok_or("Genesis flow missing wave")?
    {
        let mut jobs = Vec::new();
        let mut indices = Vec::new();
        for (index, task) in tasks
            .iter()
            .enumerate()
            .filter(|(index, _)| waves[*index] == wave)
        {
            let mut failed = None;
            let mut args = Vec::new();
            for arg in &task.args {
                match *arg {
                    Argument::Literal(value) => args.push(value),
                    Argument::ResultOf(dep) => {
                        let previous = rows[dep]
                            .as_ref()
                            .ok_or("Genesis flow predecessor not completed")?;
                        match &previous.outcome {
                            TaskOutcome::Executed { result, .. } => match result.report.outcome {
                                Outcome::Value(value) => args.push(value),
                                Outcome::Trap(_) => {
                                    failed = Some(failed.map_or(dep, |prior: usize| prior.min(dep)))
                                }
                            },
                            TaskOutcome::Cancelled { .. } => {
                                failed = Some(failed.map_or(dep, |prior: usize| prior.min(dep)))
                            }
                        }
                    }
                }
            }
            if let Some(predecessor) = failed {
                rows[index] = Some(Row {
                    index,
                    wave,
                    outcome: TaskOutcome::Cancelled { predecessor },
                });
            } else {
                jobs.push(par::Job {
                    function: task.function.clone(),
                    args,
                });
                indices.push(index);
            }
        }
        if jobs.is_empty() {
            workers_per_wave.push(0);
            continue;
        }
        let batch = par::execute(module, &jobs, workers, fuel, slots)?;
        workers_per_wave.push(batch.workers_started);
        for r in batch.rows {
            let index = *indices
                .get(r.index)
                .ok_or("Genesis flow invalid scheduled row")?;
            if rows[index].is_some() {
                return Err("Genesis flow duplicate row".into());
            }
            rows[index] = Some(Row {
                index,
                wave,
                outcome: TaskOutcome::Executed {
                    worker: r.worker,
                    result: r.result,
                },
            });
        }
    }
    let rows = rows
        .into_iter()
        .collect::<Option<Vec<_>>>()
        .ok_or("Genesis flow missing result")?;
    let peak_workers = workers_per_wave.iter().copied().max().unwrap_or(0);
    Ok(Report {
        rows,
        workers_per_wave,
        total_fuel_limit: fuel * tasks.len() as u64,
        concurrent_slot_limit: slots * peak_workers,
    })
}
