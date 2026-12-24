//! Recover editable canonical DUR source from the admitted Genesis typed profile. Typed Shield bounds included.
//! This is not arbitrary binary decompilation or original source reconstruction.
use super::genesis_typed::{Module, Op, ScalarType, lower};
use std::collections::BTreeSet;

fn ty_name(ty: ScalarType) -> &'static str {
    match ty {
        ScalarType::Int => "int",
        ScalarType::Bool => "bool",
    }
}

const MAX_SOURCE: usize = 65_536;
type R<T> = Result<T, String>;

fn push(out: &mut String, text: &str) -> R<()> {
    if text.len() > MAX_SOURCE.saturating_sub(out.len()) {
        return Err("recovery exceeds DUR frontend source limit".into());
    }
    out.push_str(text);
    Ok(())
}

fn line(out: &mut String, indent: &str, body: &str) -> R<()> {
    push(out, indent)?;
    push(out, body)?;
    push(out, "\n")
}

fn operand(stack: &mut Vec<(String, ScalarType)>) -> R<(String, ScalarType)> {
    stack.pop().ok_or_else(|| "recovery operand missing".into())
}

fn binary(stack: &mut Vec<(String, ScalarType)>, op: &str, ty: ScalarType) -> R<()> {
    let (right, _) = operand(stack)?;
    let (left, _) = operand(stack)?;
    let mut expression = String::new();
    push(&mut expression, "(")?;
    push(&mut expression, &left)?;
    push(&mut expression, op)?;
    push(&mut expression, &right)?;
    push(&mut expression, ")")?;
    stack.push((expression, ty));
    Ok(())
}

/// Recover readable source, then compile it again and require exact structure
/// (function names, parameter names, operation sequences) except source spans.
/// Never return a merely plausible reconstruction.
pub fn recover(module: &Module) -> R<String> {
    module.validate()?;
    let mut out = String::new();
    for f in &module.functions {
        let mut occupied: BTreeSet<String> =
            module.functions.iter().map(|f| f.name.clone()).collect();
        occupied.extend(f.params.iter().map(|(name, _)| name.clone()));
        let mut locals = Vec::new();
        let mut serial = 0usize;
        let mut stack = Vec::new();
        let signature = f
            .params
            .iter()
            .map(|(name, ty)| format!("{} {name}", ty_name(*ty)))
            .collect::<Vec<_>>()
            .join(", ");
        line(
            &mut out,
            "",
            &format!("{} {}({signature}) {{", ty_name(f.ret), f.name),
        )?;
        // Branch targets name the first instruction of each else arm. The
        // emitted layout is preorder; a return can finish several else arms.
        let mut frames: Vec<(usize, bool)> = Vec::new();
        for (pc, op) in f.ops.iter().enumerate() {
            if let Some((target, in_else)) = frames.last_mut() {
                if *target == pc && !*in_else {
                    *in_else = true;
                    line(&mut out, &"    ".repeat(frames.len()), "} else {")?;
                }
            }
            match *op {
                Op::Arg(i) => stack.push(f.params.get(i).ok_or("recovery arg index")?.clone()),
                Op::Const(i) => stack.push((i.to_string(), ScalarType::Int)),
                Op::Bool(b) => stack.push((b.to_string(), ScalarType::Bool)),
                Op::Neg | Op::BitNot | Op::Not => {
                    let (child, ty) = operand(&mut stack)?;
                    let mut expr = String::from(match op {
                        Op::BitNot => "(~(",
                        Op::Not => "(!(",
                        _ => "(-(",
                    });
                    push(&mut expr, &child)?;
                    push(&mut expr, "))")?;
                    stack.push((expr, ty));
                }
                Op::Add => binary(&mut stack, " + ", ScalarType::Int)?,
                Op::Sub => binary(&mut stack, " - ", ScalarType::Int)?,
                Op::Mul => binary(&mut stack, " * ", ScalarType::Int)?,
                Op::Div => binary(&mut stack, " / ", ScalarType::Int)?,
                Op::Rem => binary(&mut stack, " % ", ScalarType::Int)?,
                Op::BitAnd => binary(&mut stack, " & ", ScalarType::Int)?,
                Op::BitOr => binary(&mut stack, " | ", ScalarType::Int)?,
                Op::BitXor => binary(&mut stack, " ^ ", ScalarType::Int)?,
                Op::Shl => binary(&mut stack, " << ", ScalarType::Int)?,
                Op::Shr => binary(&mut stack, " >> ", ScalarType::Int)?,

                Op::Eq => binary(&mut stack, " == ", ScalarType::Bool)?,
                Op::Ne => binary(&mut stack, " != ", ScalarType::Bool)?,
                Op::Lt => binary(&mut stack, " < ", ScalarType::Bool)?,
                Op::Le => binary(&mut stack, " <= ", ScalarType::Bool)?,
                Op::Gt => binary(&mut stack, " > ", ScalarType::Bool)?,
                Op::Ge => binary(&mut stack, " >= ", ScalarType::Bool)?,
                Op::Bind(i) => {
                    let (expr, ty) = operand(&mut stack)?;
                    if i != locals.len() {
                        return Err("recovery bad local initialization".into());
                    }
                    let name = loop {
                        let name = format!("genesis_local_{serial}");
                        serial += 1;
                        if occupied.insert(name.clone()) {
                            break name;
                        }
                    };
                    line(
                        &mut out,
                        "    ",
                        &format!("{} {name} = {expr};", ty_name(ty)),
                    )?;
                    locals.push((name, ty));
                }
                Op::Local(i) => stack.push(locals.get(i).ok_or("recovery local index")?.clone()),
                Op::Call(i) => {
                    let callee = module.functions.get(i).ok_or("recovery call index")?;
                    let split = stack
                        .len()
                        .checked_sub(callee.params.len())
                        .ok_or("recovery call operands")?;
                    let args = stack.split_off(split);
                    let mut expr = String::new();
                    push(&mut expr, &callee.name)?;
                    push(&mut expr, "(")?;
                    for (n, (arg, _)) in args.into_iter().enumerate() {
                        if n != 0 {
                            push(&mut expr, ", ")?;
                        }
                        push(&mut expr, &arg)?;
                    }
                    push(&mut expr, ")")?;
                    stack.push((expr, callee.ret));
                }
                Op::BranchFalse(target) => {
                    if frames.len() >= 16 {
                        return Err("recovery branch depth exceeds 16".into());
                    }
                    let (condition, _) = operand(&mut stack)?;
                    line(
                        &mut out,
                        &"    ".repeat(frames.len() + 1),
                        &format!("if ({condition}) {{"),
                    )?;
                    frames.push((target, false));
                }
                Op::Ret => {
                    let (expr, _) = operand(&mut stack)?;
                    line(
                        &mut out,
                        &"    ".repeat(frames.len() + 1),
                        &format!("return {expr};"),
                    )?;
                    while matches!(frames.last(), Some((_, true))) {
                        line(&mut out, &"    ".repeat(frames.len()), "}")?;
                        frames.pop();
                    }
                }
            }
        }
        if !frames.is_empty() {
            return Err("recovery incomplete branch".into());
        }
        if !stack.is_empty() {
            return Err("recovery unused operands".into());
        }
        line(&mut out, "", "}")?;
        push(&mut out, "\n")?;
    }
    let rebuilt = lower(&out)
        .map_err(|why| format!("recovered source is outside the actual frontend subset: {why}"))?;
    if rebuilt.functions.len() != module.functions.len()
        || !rebuilt
            .functions
            .iter()
            .zip(&module.functions)
            .all(|(a, b)| {
                a.name == b.name && a.params == b.params && a.ret == b.ret && a.ops == b.ops
            })
    {
        return Err("recovery cannot reproduce exact IR operations".into());
    }
    Ok(out)
}

/// Each op costs one unit, including a Call or explicit Ret. Callee execution is
/// charged additionally. All branches contribute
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
    /// Conservative total simultaneously live logical scalar slots across active VM
    /// frames (arguments, initialized locals and operand values). Not bytes, Vec
    /// capacity, allocator/call-stack overhead, native code, or trace storage.
    pub max_live_scalar_slots: usize,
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
        max_live_scalar_slots: f.params.len(),
    };
    let mut stack = 0usize;
    let mut locals = 0usize;
    for op in &f.ops {
        let (pops, pushes) = match op {
            Op::Arg(_) | Op::Const(_) | Op::Bool(_) | Op::Local(_) => (0, 1),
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
            Op::Neg | Op::BitNot | Op::Not => (1, 1),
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
                let count = module.functions[*callee].params.len();
                // The caller's argument slice and locals remain; operands passed
                // to the callee are moved out of its operand stack and are counted
                // once in the child's bound. All active ancestor slots persist.
                let residual = stack.checked_sub(count).ok_or("Shield operand underflow")?;
                let live = f
                    .params
                    .len()
                    .checked_add(locals)
                    .and_then(|n| n.checked_add(residual))
                    .and_then(|n| n.checked_add(child.max_live_scalar_slots))
                    .ok_or("Shield live slot overflow")?;
                plan.max_live_scalar_slots = plan.max_live_scalar_slots.max(live);
                (count, 1)
            }
        };
        stack = stack
            .checked_sub(pops)
            .ok_or("Shield operand underflow")?
            .checked_add(pushes)
            .ok_or("Shield operand overflow")?;
        plan.max_frame_stack = plan.max_frame_stack.max(stack);
        plan.max_frame_locals = plan.max_frame_locals.max(locals);
        let live = f
            .params
            .len()
            .checked_add(locals)
            .and_then(|n| n.checked_add(stack))
            .ok_or("Shield live slot overflow")?;
        plan.max_live_scalar_slots = plan.max_live_scalar_slots.max(live);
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
    pub fn require_slot_budget(&self, budget: usize) -> Result<(), String> {
        if self.max_live_scalar_slots > budget {
            Err(format!(
                "Shield: static live scalar slot bound {} exceeds budget {budget}",
                self.max_live_scalar_slots
            ))
        } else {
            Ok(())
        }
    }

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
