//! Editable Python 3 export of bounded Genesis IR, preserving checked i64 semantics.
use super::genesis::{Module, Op};
use super::genesis_morph::BranchLayout;
use std::fmt::Write as _;

const PRELUDE: &str = "# DUR Genesis Morph: editable Python 3, checked signed 64-bit arithmetic.\n\nclass DurOverflow(ArithmeticError):\n    pass\n\n\ndef dur_checked(value):\n    if type(value) is not int:\n        raise TypeError('DUR: expected an exact int')\n    if not -(1 << 63) <= value <= (1 << 63) - 1:\n        raise DurOverflow()\n    return value\n";

fn ident(prefix: &str, name: &str) -> String {
    let mut result = prefix.to_owned();
    for b in name.bytes() {
        if b.is_ascii_alphanumeric() {
            result.push(char::from(b));
        } else {
            write!(result, "_{b:02x}").unwrap();
        }
    }
    result
}

/// All public functions require exact signed 64-bit Python integers (not bool,
/// subclasses, floats or coerced values). Overflow raises DurOverflow.
pub fn emit(module: &Module) -> Result<String, String> {
    module.validate()?;
    let mut out = PRELUDE.to_owned();
    let has_div = module.functions.iter().any(|f| f.ops.contains(&Op::Div));
    let has_rem = module.functions.iter().any(|f| f.ops.contains(&Op::Rem));
    let has_shl = module.functions.iter().any(|f| f.ops.contains(&Op::Shl));
    let has_shr = module.functions.iter().any(|f| f.ops.contains(&Op::Shr));
    if has_div || has_rem {
        // Keep the historical exception class for callable API compatibility.
        out.push_str("\n\ndef dur_div(a, b):\n    if b == 0 or (a == -(1 << 63) and b == -1):\n        raise DurOverflow()\n    q = abs(a) // abs(b)\n    return -q if (a < 0) != (b < 0) else q\n");
        if has_rem {
            out.push_str("\n\ndef dur_rem(a, b):\n    return a - dur_div(a, b) * b\n");
        }
    }
    if has_shl {
        out.push_str("\n\ndef dur_shl(a, b):\n    if not 0 <= b <= 63:\n        raise DurOverflow()\n    return dur_checked(a << b)\n");
    }
    if has_shr {
        out.push_str("\n\ndef dur_shr(a, b):\n    if not 0 <= b <= 63:\n        raise DurOverflow()\n    return dur_checked(a >> b)\n");
    }
    let trap = if has_div || has_rem || has_shl || has_shr {
        "DUR: arithmetic trap"
    } else {
        "DUR: arithmetic trap: overflow"
    };
    for f in &module.functions {
        let params: Vec<_> = f.params.iter().map(|p| ident("dur_arg_", p)).collect();
        writeln!(
            out,
            "\n\n# DUR source byte range [{}..{}).\ndef {}({}):",
            f.span.0,
            f.span.1,
            ident("dur_fn_", &f.name),
            params.join(", ")
        )
        .unwrap();
        // Reject values outside the domain even if they are unused by the callee.
        for p in &params {
            writeln!(out, "    dur_checked({p})").unwrap();
        }
        let mut stack = Vec::<String>::new();
        let mut layout = BranchLayout::default();
        let mut returned = false;
        for (i, op) in f.ops.iter().enumerate() {
            layout.advance(i, |depth, is_else| {
                if is_else {
                    writeln!(out, "{}else:", "    ".repeat(1 + depth)).unwrap();
                }
            });
            let indent = "    ".repeat(1 + layout.depth());
            let bad = || format!("Morph Python: {} at op {i}: invalid operand stack", f.name);
            let name = match op {
                Op::Arg(idx) => params.get(*idx).ok_or_else(bad)?.clone(),
                Op::Const(n) => n.to_string(),
                Op::Bind(idx) => {
                    let value = stack.pop().ok_or_else(bad)?;
                    writeln!(out, "{indent}dur_local_{idx} = {value}").unwrap();
                    continue;
                }
                Op::Local(idx) => format!("dur_local_{idx}"),
                Op::Call(idx) => {
                    let callee = module.functions.get(*idx).ok_or_else(bad)?;
                    let base = stack
                        .len()
                        .checked_sub(callee.params.len())
                        .ok_or_else(bad)?;
                    let args = stack.split_off(base).join(", ");
                    writeln!(
                        out,
                        "{indent}t{i} = {}({args})",
                        ident("dur_fn_", &callee.name)
                    )
                    .unwrap();
                    format!("t{i}")
                }
                Op::Add | Op::Sub | Op::Mul | Op::Neg => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let expr = if matches!(op, Op::Neg) {
                        format!("-({rhs})")
                    } else {
                        let lhs = stack.pop().ok_or_else(bad)?;
                        let sym = match op {
                            Op::Add => "+",
                            Op::Sub => "-",
                            Op::Mul => "*",
                            _ => unreachable!(),
                        };
                        format!("({lhs}) {sym} ({rhs})")
                    };
                    writeln!(out, "{indent}t{i} = dur_checked({expr})").unwrap();
                    format!("t{i}")
                }
                Op::Shl | Op::Shr => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let lhs = stack.pop().ok_or_else(bad)?;
                    let helper = if matches!(op, Op::Shl) { "shl" } else { "shr" };
                    writeln!(out, "{indent}t{i} = dur_{helper}({lhs}, {rhs})").unwrap();
                    format!("t{i}")
                }
                Op::BitAnd | Op::BitOr | Op::BitXor | Op::BitNot => {
                    // Python's infinite two's-complement sign extension is
                    // closed over signed i64 for these four operations.
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let expr = if matches!(op, Op::BitNot) {
                        format!("~({rhs})")
                    } else {
                        let lhs = stack.pop().ok_or_else(bad)?;
                        let sym = match op {
                            Op::BitAnd => "&",
                            Op::BitOr => "|",
                            Op::BitXor => "^",
                            _ => unreachable!(),
                        };
                        format!("({lhs}) {sym} ({rhs})")
                    };
                    writeln!(out, "{indent}t{i} = dur_checked({expr})").unwrap();
                    format!("t{i}")
                }
                Op::Div | Op::Rem => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let lhs = stack.pop().ok_or_else(bad)?;
                    let helper = if matches!(op, Op::Div) { "div" } else { "rem" };
                    writeln!(out, "{indent}t{i} = dur_{helper}({lhs}, {rhs})").unwrap();
                    format!("t{i}")
                }
                Op::Eq | Op::Ne | Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let lhs = stack.pop().ok_or_else(bad)?;
                    let sym = match op {
                        Op::Eq => "==",
                        Op::Ne => "!=",
                        Op::Lt => "<",
                        Op::Le => "<=",
                        Op::Gt => ">",
                        Op::Ge => ">=",
                        _ => unreachable!(),
                    };
                    writeln!(out, "{indent}t{i} = ({lhs}) {sym} ({rhs})").unwrap();
                    format!("t{i}")
                }
                Op::BranchFalse(idx) => {
                    let condition = stack.pop().ok_or_else(bad)?;
                    writeln!(out, "{indent}if {condition}:").unwrap();
                    layout.enter(*idx, f.ops.len());
                    continue;
                }
                Op::Ret => {
                    let value = stack.pop().ok_or_else(bad)?;
                    writeln!(out, "{indent}return {value}").unwrap();
                    returned = true;
                    continue;
                }
            };
            stack.push(name);
        }
        if !returned {
            if stack.len() != 1 {
                return Err("Morph Python: missing return value".into());
            }
            writeln!(out, "    return {}", stack[0]).unwrap();
        }
    }
    let entry = "\n\nif __name__ == '__main__':\n    import sys\n    try:\n        print(dur_fn_main())\n    except DurOverflow:\n        print('DUR: arithmetic trap: overflow', file=sys.stderr)\n        sys.exit(1)\n";
    out.push_str(&entry.replace("DUR: arithmetic trap: overflow", trap));
    Ok(out)
}
