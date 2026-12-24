//! Static resource envelope for the admitted pure Genesis IR1–7 scalar profile.
//! No OS isolation, external-program restrictions, or native memory safety claim.
use super::genesis::{Module, Op};

/// Each op costs one unit, including a Call or explicit Ret. Callee execution is
/// charged additionally; implicit return is free. All branches contribute
/// to the conservative upper bound even though only one can execute.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Plan {
    pub max_fuel: u64,
    pub max_call_depth: usize,
    /// Maximum number of operand values in a single reachable frame,
    /// including a Boolean comparison result. Arguments excluded.
    pub max_frame_stack: usize,
    /// Maximum number of immutable local slots in a single reachable frame.
    /// Argument slots excluded. Not a byte/native-stack measurement.
    pub max_frame_locals: usize,
}

/// The verified instruction domain contains no IO/effect/capability operations.
/// These empty sets apply only to admitted Genesis IR, not to host process APIs.
pub const EFFECTS: &[&str] = &[];
pub const CAPABILITIES: &[&str] = &[];

fn function_plan(module: &Module, index: usize, memo: &mut [Option<Plan>]) -> Result<Plan, String> {
    if let Some(plan) = memo[index] {
        return Ok(plan);
    }
    let f = &module.functions[index];
    let mut plan = Plan {
        max_fuel: f.ops.len() as u64,
        max_call_depth: 1,
        max_frame_stack: 0,
        max_frame_locals: 0,
    };
    let mut stack = 0usize;
    let mut locals = 0usize;
    for op in &f.ops {
        let (pops, pushes) = match op {
            Op::Arg(_) | Op::Const(_) | Op::Local(_) => (0, 1),
            Op::Add
            | Op::Sub
            | Op::Mul
            | Op::Div
            | Op::Rem
            | Op::BitAnd
            | Op::BitOr
            | Op::BitXor
            | Op::Shl
            | Op::Shr
            | Op::Eq
            | Op::Ne
            | Op::Lt
            | Op::Le
            | Op::Gt
            | Op::Ge => (2, 1),
            Op::Neg | Op::BitNot => (1, 1),
            Op::Bind(_) => {
                locals = locals
                    .checked_add(1)
                    .ok_or("Shield local counter overflow")?;
                (1, 0)
            }
            Op::BranchFalse(_) | Op::Ret => (1, 0),
            Op::Call(callee) => {
                // Core validation excludes cycles, invalid indices, and over-budget
                // expanded graphs before traversal; memoization visits each node once.
                let child = function_plan(module, *callee, memo)?;
                plan.max_fuel = plan
                    .max_fuel
                    .checked_add(child.max_fuel)
                    .ok_or("Shield fuel overflow")?;
                plan.max_call_depth = plan.max_call_depth.max(
                    child
                        .max_call_depth
                        .checked_add(1)
                        .ok_or("Shield depth overflow")?,
                );
                plan.max_frame_stack = plan.max_frame_stack.max(child.max_frame_stack);
                plan.max_frame_locals = plan.max_frame_locals.max(child.max_frame_locals);
                (module.functions[*callee].params.len(), 1)
            }
        };
        stack = stack
            .checked_sub(pops)
            .ok_or("Shield operand underflow")?
            .checked_add(pushes)
            .ok_or("Shield operand overflow")?;
        plan.max_frame_stack = plan.max_frame_stack.max(stack);
        plan.max_frame_locals = plan.max_frame_locals.max(locals);
    }
    memo[index] = Some(plan);
    Ok(plan)
}

/// Validate first; return a conservative envelope for this entry and all of
/// its syntactically reachable callees. Unused functions are still validated,
/// but do not inflate the selected entry's bound.
pub fn plan(module: &Module, function: &str) -> Result<Plan, String> {
    module.validate()?;
    let index = module
        .functions
        .binary_search_by(|f| f.name.as_str().cmp(function))
        .map_err(|_| format!("Shield: unknown function {function:?}"))?;
    function_plan(module, index, &mut vec![None; module.functions.len()])
}

impl Plan {
    /// A refusal means the static upper bound exceeds the requested fuel;
    /// actual lazy execution might fit, but the conservative guarantee would not.
    pub fn require_budget(&self, budget: u64) -> Result<(), String> {
        if self.max_fuel > budget {
            Err(format!(
                "Shield: static fuel bound {} exceeds budget {budget}",
                self.max_fuel
            ))
        } else {
            Ok(())
        }
    }
}
