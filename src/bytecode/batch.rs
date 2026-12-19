//! Strict bounded composition of existing no-host DUR3 transactions.
use super::{
    read, verify_dur3, Dur2Trap, Dur3ArgsError, Dur3RequestError, Dur3Result, Error, VerifiedDur3,
    DUR3_MAX_FUEL, MAX_BYTECODE_BYTES,
};

use std::fmt;

const MAGIC: &[u8] = b"D3B1";
pub const DUR3_BATCH_PROFILE_ID: &str = "dur3-batch-v1";
pub const DUR3_BATCH_ARGS_PROFILE_ID: &str = "dur3-batch-args-v1";
pub const DUR3_MAX_BATCH_STEPS: usize = 16;
pub const DUR3_MAX_BATCH_BYTES: usize = 256 * 1024;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Dur3BatchResult {
    Committed {
        value: i64,
        state: Vec<i64>,
    },
    RolledBack {
        step: usize,
        code: Dur2Trap,
        pc: u32,
        offset: u32,
    },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Dur3BatchOutcome {
    pub fuel_used: u64,
    pub result: Dur3BatchResult,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dur3BatchArgsError {
    SlotCount {
        expected: usize,
        state: usize,
        arguments: usize,
    },
    ReadOnlyWrite {
        step: usize,
        slot: usize,
        pc: u32,
        offset: u32,
    },
    Execution(Dur3RequestError),
}

impl fmt::Display for Dur3BatchArgsError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match *self {
            Self::SlotCount {
                expected,
                state,
                arguments,
            } => Dur3ArgsError::SlotCount {
                expected,
                state,
                arguments,
            }
            .fmt(out),
            Self::ReadOnlyWrite {
                step,
                slot,
                pc,
                offset,
            } => {
                write!(
                    out,
                    "D3B1 step {step}: {}",
                    Dur3ArgsError::ReadOnlyWrite { slot, pc, offset }
                )
            }
            Self::Execution(error) => error.fmt(out),
        }
    }
}

impl std::error::Error for Dur3BatchArgsError {}

#[derive(Debug)]
pub struct VerifiedDur3Batch {
    state_slots: usize,
    steps: Vec<(u64, VerifiedDur3)>,
}

impl VerifiedDur3Batch {
    pub fn state_slots(&self) -> usize {
        self.state_slots
    }

    pub fn step_count(&self) -> usize {
        self.steps.len()
    }

    /// The caller can only see the last state, and only if every step returns.
    pub fn execute_transaction(&self, input: &[i64]) -> Result<Dur3BatchOutcome, Dur3RequestError> {
        if input.len() != self.state_slots {
            return Err(Dur3RequestError::StateLength {
                expected: self.state_slots,
                actual: input.len(),
            });
        }
        self.execute_staged(input.to_vec())
    }

    /// Check every step against the same immutable argument boundary before
    /// any step executes. Only the persistent prefix can be committed.
    pub fn execute_with_arguments(
        &self,
        state: &[i64],
        arguments: &[i64],
    ) -> Result<Dur3BatchOutcome, Dur3BatchArgsError> {
        if state.len().checked_add(arguments.len()) != Some(self.state_slots) {
            return Err(Dur3BatchArgsError::SlotCount {
                expected: self.state_slots,
                state: state.len(),
                arguments: arguments.len(),
            });
        }
        let prefix = state.len();
        for (step, (_, program)) in self.steps.iter().enumerate() {
            if let Some((slot, pc, offset)) = program.first_argument_write(prefix) {
                return Err(Dur3BatchArgsError::ReadOnlyWrite {
                    step,
                    slot,
                    pc,
                    offset,
                });
            }
        }
        let mut scratch = Vec::with_capacity(self.state_slots);
        scratch.extend_from_slice(state);
        scratch.extend_from_slice(arguments);
        let mut outcome = self
            .execute_staged(scratch)
            .map_err(Dur3BatchArgsError::Execution)?;
        if let Dur3BatchResult::Committed { state, .. } = &mut outcome.result {
            state.truncate(prefix);
        }
        Ok(outcome)
    }

    fn execute_staged(&self, mut state: Vec<i64>) -> Result<Dur3BatchOutcome, Dur3RequestError> {
        let mut value = 0;
        let mut fuel_used = 0;
        for (step, (budget, program)) in self.steps.iter().enumerate() {
            let outcome = program.execute_transaction(&state, *budget)?;
            fuel_used += outcome.fuel_used; // bounded by the validated sum of budgets
            match outcome.result {
                Dur3Result::Committed {
                    value: returned,
                    state: next,
                } => {
                    value = returned;
                    state = next;
                }
                Dur3Result::RolledBack { code, pc, offset } => {
                    return Ok(Dur3BatchOutcome {
                        fuel_used,
                        result: Dur3BatchResult::RolledBack {
                            step,
                            code,
                            pc,
                            offset,
                        },
                    });
                }
            }
        }
        Ok(Dur3BatchOutcome {
            fuel_used,
            result: Dur3BatchResult::Committed { value, state },
        })
    }
}

/// Parse and verify every embedded program before admitting the batch.
pub fn verify_dur3_batch(input: &[u8]) -> Result<VerifiedDur3Batch, Error> {
    if input.len() > DUR3_MAX_BATCH_BYTES || !input.starts_with(MAGIC) {
        return Err(Error::new(0, "invalid D3B1 header or size"));
    }
    let mut pos = MAGIC.len();
    let raw_count = u32::from_le_bytes(read(input, &mut pos)?);
    let count = usize::try_from(raw_count).map_err(|_| Error::new(4, "D3B1 step count limit"))?;
    if !(1..=DUR3_MAX_BATCH_STEPS).contains(&count) {
        return Err(Error::new(4, "D3B1 step count limit"));
    }
    let mut steps = Vec::with_capacity(count);
    let mut sum = 0_u64;
    let mut state_slots = None;
    for _ in 0..count {
        let start = pos;
        let fuel = u64::from(u32::from_le_bytes(read(input, &mut pos)?));
        sum += fuel; // at most 16 u32 fields
        if sum > DUR3_MAX_FUEL {
            return Err(Error::new(start, "D3B1 fuel budget limit"));
        }
        let size_offset = pos;
        let raw_len = u32::from_le_bytes(read(input, &mut pos)?);
        let len = usize::try_from(raw_len)
            .map_err(|_| Error::new(size_offset, "D3B1 embedded program size limit"))?;
        if len == 0 || len > MAX_BYTECODE_BYTES {
            return Err(Error::new(size_offset, "D3B1 embedded program size limit"));
        }
        let end = pos + len; // bounded file + bounded program size
        let code = input
            .get(pos..end)
            .ok_or_else(|| Error::new(pos, "truncated D3B1 program"))?;
        let verified =
            verify_dur3(code).map_err(|error| Error::new(pos + error.offset, error.message))?;
        let slots = verified.state_slots();
        if *state_slots.get_or_insert(slots) != slots {
            return Err(Error::new(
                pos + 4,
                "D3B1 programs declare different state lengths",
            ));
        }
        steps.push((fuel, verified));
        pos = end;
    }
    if pos != input.len() {
        return Err(Error::new(pos, "trailing data after D3B1 steps"));
    }
    Ok(VerifiedDur3Batch {
        state_slots: state_slots.unwrap_or(0),
        steps,
    })
}

/// Emit the canonical framing, or reject before yielding bytes.
pub fn encode_dur3_batch(steps: &[(u32, &[u8])]) -> Result<Vec<u8>, Error> {
    if !(1..=DUR3_MAX_BATCH_STEPS).contains(&steps.len()) {
        return Err(Error::new(4, "D3B1 step count limit"));
    }
    let mut out = MAGIC.to_vec();
    out.extend_from_slice(&(steps.len() as u32).to_le_bytes());
    for (fuel, bytes) in steps {
        if bytes.is_empty() || bytes.len() > MAX_BYTECODE_BYTES {
            return Err(Error::new(
                out.len() + 4,
                "D3B1 embedded program size limit",
            ));
        }
        if out.len() + 8 + bytes.len() > DUR3_MAX_BATCH_BYTES {
            return Err(Error::new(0, "invalid D3B1 header or size"));
        }
        out.extend_from_slice(&fuel.to_le_bytes());
        out.extend_from_slice(&(bytes.len() as u32).to_le_bytes());
        out.extend_from_slice(bytes);
    }
    verify_dur3_batch(&out)?;
    Ok(out)
}
