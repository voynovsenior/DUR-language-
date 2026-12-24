//! LLVM-text backend for the bounded Genesis scalar profile.
//! Source types and operation ordering come from Genesis IR, not host C arithmetic.
use super::genesis::{Module, Op};
use std::collections::BTreeSet;
use std::fmt::Write;

/// Fixed object families; no arbitrary target triple, raw LLVM, or compiler flags.
pub fn triple(target: &str) -> Result<&'static str, String> {
    match target {
        "arm64-macos" | "arm64-apple-macosx11.0.0" => Ok("arm64-apple-macosx11.0.0"),
        "arm64-linux" | "aarch64-unknown-linux-gnu" => Ok("aarch64-unknown-linux-gnu"),
        "x86_64-linux" | "x86_64-unknown-linux-gnu" => Ok("x86_64-unknown-linux-gnu"),
        _ => Err("Turbo: unsupported target; use arm64-macos, arm64-linux, or x86_64-linux".into()),
    }
}

fn name_ok(name: &str) -> bool {
    let mut b = name.bytes();
    matches!(b.next(), Some(b'a'..=b'z' | b'A'..=b'Z' | b'_'))
        && b.all(|c| c.is_ascii_alphanumeric() || c == b'_')
}

/// Each C ABI entry returns 0 and initializes *out, or 1 on checked arithmetic failure
/// without writing *out. The caller supplies one valid aligned writable i64.
pub fn emit(module: &Module, target: &str) -> Result<String, String> {
    module.validate()?;
    let target = triple(target)?;
    let mut s = format!(
        "; DUR Genesis Turbo v1\nsource_filename = \"genesis\"\ntarget triple = \"{target}\"\n\n"
    );
    for i in ["sadd", "ssub", "smul"] {
        writeln!(
            s,
            "declare {{ i64, i1 }} @llvm.{i}.with.overflow.i64(i64, i64)"
        )
        .unwrap();
    }
    for f in &module.functions {
        if !name_ok(&f.name) {
            return Err("Turbo: unsupported LLVM identifier".into());
        }
        let mut args = (0..f.params.len())
            .map(|i| format!("i64 %a{i}"))
            .collect::<Vec<_>>();
        args.push("ptr %out".into());
        writeln!(
            s,
            "\ndefine i32 @dur3_{}({}) {{\nentry:",
            f.name,
            args.join(", ")
        )
        .unwrap();
        let mut stack = Vec::<String>::new();
        let mut locals = Vec::<String>::new();
        let mut checked = false;
        let mut comparison = None;
        // A nested true subtree can begin before its enclosing false subtree.
        // Collect targets per function so inner branches never discard outer labels.
        let else_targets: BTreeSet<usize> = f
            .ops
            .iter()
            .filter_map(|op| match op {
                Op::BranchFalse(j) => Some(*j),
                _ => None,
            })
            .collect();
        let mut explicit_ret = false;
        for (i, op) in f.ops.iter().enumerate() {
            if else_targets.contains(&i) {
                writeln!(s, "else{i}:").unwrap();
            }
            match op {
                Op::Const(v) => stack.push(v.to_string()),
                Op::Arg(j) if *j < f.params.len() => stack.push(format!("%a{j}")),
                Op::Arg(_) => return Err("Turbo: argument index out of bounds".into()),
                Op::Bind(j) => {
                    if *j != locals.len() {
                        return Err("Turbo: nonsequential local binding".into());
                    }
                    locals.push(stack.pop().ok_or("Turbo: missing local initializer")?);
                }
                Op::Local(j) => {
                    stack.push(locals.get(*j).ok_or("Turbo: uninitialized local")?.clone())
                }
                Op::Call(j) => {
                    let callee = module
                        .functions
                        .get(*j)
                        .ok_or("Turbo: call target out of bounds")?;
                    let argc = callee.params.len();
                    let start = stack
                        .len()
                        .checked_sub(argc)
                        .ok_or("Turbo: missing call arguments")?;
                    let mut args = stack
                        .split_off(start)
                        .into_iter()
                        .map(|value| format!("i64 {value}"))
                        .collect::<Vec<_>>();
                    args.push(format!("ptr %callout{i}"));
                    writeln!(s, "  %callout{i} = alloca i64, align 8\n  %status{i} = call i32 @dur3_{}({})\n  %failed{i} = icmp ne i32 %status{i}, 0\n  br i1 %failed{i}, label %overflow, label %ok{i}\nok{i}:\n  %v{i} = load i64, ptr %callout{i}, align 8", callee.name, args.join(", ")).unwrap();
                    stack.push(format!("%v{i}"));
                    checked = true;
                }
                Op::Eq | Op::Ne | Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                    let right = stack.pop().ok_or("Turbo: missing comparison rhs")?;
                    let left = stack.pop().ok_or("Turbo: missing comparison lhs")?;
                    let pred = match op {
                        Op::Eq => "eq",
                        Op::Ne => "ne",
                        Op::Lt => "slt",
                        Op::Le => "sle",
                        Op::Gt => "sgt",
                        Op::Ge => "sge",
                        _ => unreachable!(),
                    };
                    writeln!(s, "  %cmp{i} = icmp {pred} i64 {left}, {right}").unwrap();
                    comparison = Some(format!("%cmp{i}"));
                }
                Op::BranchFalse(j) => {
                    let cond = comparison.take().ok_or("Turbo: missing branch condition")?;
                    writeln!(
                        s,
                        "  br i1 {cond}, label %then{i}, label %else{j}\nthen{i}:"
                    )
                    .unwrap();
                }
                Op::Ret => {
                    let value = stack.pop().ok_or("Turbo: missing explicit return value")?;
                    writeln!(s, "  store i64 {value}, ptr %out, align 8\n  ret i32 0").unwrap();
                    explicit_ret = true;
                }
                Op::BitAnd | Op::BitOr | Op::BitXor | Op::BitNot => {
                    let right = stack.pop().ok_or("Turbo: missing bitwise operand")?;
                    let (inst, left) = match op {
                        Op::BitNot => ("xor", "-1".into()),
                        Op::BitAnd => ("and", stack.pop().ok_or("Turbo: missing lhs")?),
                        Op::BitOr => ("or", stack.pop().ok_or("Turbo: missing lhs")?),
                        Op::BitXor => ("xor", stack.pop().ok_or("Turbo: missing lhs")?),
                        _ => unreachable!(),
                    };
                    writeln!(s, "  %v{i} = {inst} i64 {left}, {right}").unwrap();
                    stack.push(format!("%v{i}"));
                }
                Op::Shl | Op::Shr => {
                    let right = stack.pop().ok_or("Turbo: missing shift count")?;
                    let left = stack.pop().ok_or("Turbo: missing shift operand")?;
                    // Unsigned comparison rejects both negative counts and counts >=64.
                    // The LLVM shift must be emitted only in the guarded successor.
                    writeln!(s, "  %badshift{i} = icmp ugt i64 {right}, 63\n  br i1 %badshift{i}, label %overflow, label %shift{i}\nshift{i}:").unwrap();
                    if matches!(op, Op::Shl) {
                        // An unflagged shl has modulo-2^64 semantics. Signed
                        // representability is exactly restored by arithmetic
                        // shifting the result back by the same valid count.
                        writeln!(s, "  %v{i} = shl i64 {left}, {right}\n  %back{i} = ashr i64 %v{i}, {right}\n  %leftoverflow{i} = icmp ne i64 %back{i}, {left}\n  br i1 %leftoverflow{i}, label %overflow, label %ok{i}\nok{i}:").unwrap();
                    } else {
                        writeln!(s, "  %v{i} = ashr i64 {left}, {right}").unwrap();
                    }
                    stack.push(format!("%v{i}"));
                    checked = true;
                }
                Op::Div | Op::Rem => {
                    let right = stack.pop().ok_or("Turbo: missing divisor")?;
                    let left = stack.pop().ok_or("Turbo: missing dividend")?;
                    let inst = if matches!(op, Op::Div) {
                        "sdiv"
                    } else {
                        "srem"
                    };
                    // Both checked operators reject zero and MIN/-1. The actual
                    // LLVM instruction exists only in the guarded success block.
                    writeln!(s, "  %zero{i} = icmp eq i64 {right}, 0\n  %min{i} = icmp eq i64 {left}, -9223372036854775808\n  %negone{i} = icmp eq i64 {right}, -1\n  %badpair{i} = and i1 %min{i}, %negone{i}\n  %baddiv{i} = or i1 %zero{i}, %badpair{i}\n  br i1 %baddiv{i}, label %overflow, label %ok{i}\nok{i}:\n  %v{i} = {inst} i64 {left}, {right}").unwrap();
                    stack.push(format!("%v{i}"));
                    checked = true;
                }
                Op::Add | Op::Sub | Op::Mul | Op::Neg => {
                    let right = stack.pop().ok_or("Turbo: missing operand")?;
                    let (intr, left) = match op {
                        Op::Neg => ("ssub", "0".into()),
                        Op::Add => ("sadd", stack.pop().ok_or("Turbo: missing lhs")?),
                        Op::Sub => ("ssub", stack.pop().ok_or("Turbo: missing lhs")?),
                        Op::Mul => ("smul", stack.pop().ok_or("Turbo: missing lhs")?),
                        _ => unreachable!(),
                    };
                    writeln!(s, "  %p{i} = call {{ i64, i1 }} @llvm.{intr}.with.overflow.i64(i64 {left}, i64 {right})\n  %of{i} = extractvalue {{ i64, i1 }} %p{i}, 1\n  br i1 %of{i}, label %overflow, label %ok{i}\nok{i}:\n  %v{i} = extractvalue {{ i64, i1 }} %p{i}, 0").unwrap();
                    stack.push(format!("%v{i}"));
                    checked = true;
                }
            }
        }
        if !explicit_ret {
            if stack.len() != 1 {
                return Err("Turbo: expression must produce exactly one value".into());
            }
            writeln!(
                s,
                "  store i64 {}, ptr %out, align 8\n  ret i32 0",
                stack[0]
            )
            .unwrap();
        }
        if checked {
            s.push_str("overflow:\n  ret i32 1\n");
        }
        s.push_str("}\n");
    }
    Ok(s)
}
