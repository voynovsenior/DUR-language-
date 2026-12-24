//! Recover editable canonical DUR source from the admitted Genesis IR subset.
//! This is not arbitrary binary decompilation or original source reconstruction.
use super::genesis::{lower, Module, Op};
use std::collections::BTreeSet;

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

fn operand(stack: &mut Vec<String>) -> R<String> {
    stack.pop().ok_or_else(|| "recovery operand missing".into())
}

fn binary(stack: &mut Vec<String>, op: &str) -> R<()> {
    let right = operand(stack)?;
    let left = operand(stack)?;
    let mut expression = String::new();
    push(&mut expression, "(")?;
    push(&mut expression, &left)?;
    push(&mut expression, op)?;
    push(&mut expression, &right)?;
    push(&mut expression, ")")?;
    stack.push(expression);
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
        occupied.extend(f.params.iter().cloned());
        let mut locals = Vec::new();
        let mut serial = 0usize;
        let mut stack = Vec::new();
        let signature = f
            .params
            .iter()
            .map(|p| format!("int {p}"))
            .collect::<Vec<_>>()
            .join(", ");
        line(&mut out, "", &format!("int {}({signature}) {{", f.name))?;
        let mut branched = false;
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
                Op::Const(i) => stack.push(i.to_string()),
                Op::Neg | Op::BitNot => {
                    let child = operand(&mut stack)?;
                    let mut expr = String::from(if matches!(op, Op::BitNot) {
                        "(~("
                    } else {
                        "(-("
                    });
                    push(&mut expr, &child)?;
                    push(&mut expr, "))")?;
                    stack.push(expr);
                }
                Op::Add => binary(&mut stack, " + ")?,
                Op::Sub => binary(&mut stack, " - ")?,
                Op::Mul => binary(&mut stack, " * ")?,
                Op::Div => binary(&mut stack, " / ")?,
                Op::Rem => binary(&mut stack, " % ")?,
                Op::BitAnd => binary(&mut stack, " & ")?,
                Op::BitOr => binary(&mut stack, " | ")?,
                Op::BitXor => binary(&mut stack, " ^ ")?,
                Op::Shl => binary(&mut stack, " << ")?,
                Op::Shr => binary(&mut stack, " >> ")?,

                Op::Eq => binary(&mut stack, " == ")?,
                Op::Ne => binary(&mut stack, " != ")?,
                Op::Lt => binary(&mut stack, " < ")?,
                Op::Le => binary(&mut stack, " <= ")?,
                Op::Gt => binary(&mut stack, " > ")?,
                Op::Ge => binary(&mut stack, " >= ")?,
                Op::Bind(i) => {
                    let expr = operand(&mut stack)?;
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
                    line(&mut out, "    ", &format!("int {name} = {expr};"))?;
                    locals.push(name);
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
                    for (n, arg) in args.into_iter().enumerate() {
                        if n != 0 {
                            push(&mut expr, ", ")?;
                        }
                        push(&mut expr, &arg)?;
                    }
                    push(&mut expr, ")")?;
                    stack.push(expr);
                }
                Op::BranchFalse(target) => {
                    if frames.len() >= 16 {
                        return Err("recovery branch depth exceeds 16".into());
                    }
                    let condition = operand(&mut stack)?;
                    line(
                        &mut out,
                        &"    ".repeat(frames.len() + 1),
                        &format!("if ({condition}) {{"),
                    )?;
                    frames.push((target, false));
                    branched = true;
                }
                Op::Ret => {
                    let expr = operand(&mut stack)?;
                    if frames.is_empty() {
                        return Err("recovery stray terminal return".into());
                    }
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
        if !branched {
            let expr = operand(&mut stack)?;
            line(&mut out, "    ", &format!("return {expr};"))?;
        } else if !frames.is_empty() {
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
            .all(|(a, b)| a.name == b.name && a.params == b.params && a.ops == b.ops)
    {
        return Err("recovery cannot reproduce exact IR operations".into());
    }
    Ok(out)
}
