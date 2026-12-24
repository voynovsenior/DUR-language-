//! Editable Go source export of the validated Genesis IR1–7 scalar profile.
//! The generated program needs only Go's standard library. No source
//! imports, host execution, code eval, or arbitrary Go syntax is admitted.
use super::genesis::{Module, Op};
use super::genesis_morph::BranchLayout;
use std::fmt::Write as _;

// Guard all arithmetic before signed evaluation. Unsigned shift magnitude
// checks cover the asymmetric i64 range; Go integer conversions preserve
// the low 64 bits and Go signed right shift extends the sign.
const PRELUDE: &str = r#"// DUR Genesis Morph: editable Go, checked signed 64-bit arithmetic.
package main

import (
    "fmt"
    "os"
)

const durMin int64 = -9223372036854775808
const durMax int64 = 9223372036854775807

func durAdd(a, b int64) (int64, bool) {
    if (b > 0 && a > durMax-b) || (b < 0 && a < durMin-b) {
        return 0, false
    }
    return a+b, true
}

func durSub(a, b int64) (int64, bool) {
    if (b > 0 && a < durMin+b) || (b < 0 && a > durMax+b) {
        return 0, false
    }
    return a-b, true
}

func durMul(a, b int64) (int64, bool) {
    if (a > 0 && b > 0 && a > durMax/b) ||
        (a > 0 && b < 0 && b < durMin/a) ||
        (a < 0 && b > 0 && a < durMin/b) ||
        (a < 0 && b < 0 && a < durMax/b) {
        return 0, false
    }
    return a*b, true
}

func durNeg(a int64) (int64, bool) {
    if a == durMin { return 0, false }
    return -a, true
}

func durDiv(a, b int64) (int64, bool) {
    if b == 0 || (a == durMin && b == -1) { return 0, false }
    return a/b, true
}

func durRem(a, b int64) (int64, bool) {
    if b == 0 || (a == durMin && b == -1) { return 0, false }
    return a%b, true
}

func durShl(a, b int64) (int64, bool) {
    if b < 0 || b > 63 { return 0, false }
    magnitude := uint64(a)
    bound := uint64(durMax)
    if a < 0 {
        magnitude = uint64(0) - magnitude
        bound = uint64(1) << 63
    }
    if magnitude > (bound >> uint(b)) { return 0, false }
    return int64(uint64(a) << uint(b)), true
}

func durShr(a, b int64) (int64, bool) {
    if b < 0 || b > 63 { return 0, false }
    return a >> uint(b), true
}
"#;

/// Injective name encoding, preserving ASCII letters/digits and escaping all
/// other bytes. Prefixes isolate Go reserved words, builtins and temporaries.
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

pub fn emit(module: &Module) -> Result<String, String> {
    module.validate()?;
    let mut out = PRELUDE.to_owned();
    for f in &module.functions {
        let params: Vec<_> = f.params.iter().map(|p| ident("dur_arg_", p)).collect();
        let signature = params
            .iter()
            .map(|p| format!("{p} int64"))
            .collect::<Vec<_>>()
            .join(", ");
        writeln!(
            out,
            "\n// DUR source byte range [{}..{}).\nfunc {}({signature}) (int64, bool) {{",
            f.span.0,
            f.span.1,
            ident("dur_fn_", &f.name)
        )
        .unwrap();
        let mut stack = Vec::<String>::new();
        let mut layout = BranchLayout::default();
        let mut returned = false;
        for (i, op) in f.ops.iter().enumerate() {
            layout.advance(i, |depth, is_else| {
                writeln!(
                    out,
                    "{}{}",
                    "    ".repeat(1 + depth),
                    if is_else { "} else {" } else { "}" }
                )
                .unwrap();
            });
            let indent = "    ".repeat(1 + layout.depth());
            let bad = || format!("Morph Go: {} op {i}: invalid operand stack", f.name);
            let name = match op {
                Op::Arg(idx) => params.get(*idx).ok_or_else(bad)?.clone(),
                Op::Const(n) => format!("int64({n})"),
                Op::Bind(idx) => {
                    let value = stack.pop().ok_or_else(bad)?;
                    // Unused immutable locals still evaluate and can trap.
                    writeln!(
                        out,
                        "{indent}dur_local_{idx} := {value}\n{indent}_ = dur_local_{idx}"
                    )
                    .unwrap();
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
                    // Actual argument evaluation has already been materialized.
                    writeln!(out,"{indent}t{i}, ok{i} := {}({args})\n{indent}if !ok{i} {{ return 0, false }}",ident("dur_fn_",&callee.name)).unwrap();
                    format!("t{i}")
                }
                Op::Add | Op::Sub | Op::Mul | Op::Div | Op::Rem | Op::Shl | Op::Shr | Op::Neg => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let (helper, args) = if matches!(op, Op::Neg) {
                        ("durNeg", rhs)
                    } else {
                        let lhs = stack.pop().ok_or_else(bad)?;
                        let helper = match op {
                            Op::Add => "durAdd",
                            Op::Sub => "durSub",
                            Op::Mul => "durMul",
                            Op::Div => "durDiv",
                            Op::Rem => "durRem",
                            Op::Shl => "durShl",
                            Op::Shr => "durShr",
                            _ => unreachable!(),
                        };
                        (helper, format!("{lhs}, {rhs}"))
                    };
                    writeln!(out,"{indent}t{i}, ok{i} := {helper}({args})\n{indent}if !ok{i} {{ return 0, false }}").unwrap();
                    format!("t{i}")
                }
                Op::BitNot => {
                    let value = stack.pop().ok_or_else(bad)?;
                    writeln!(out, "{indent}t{i} := ^({value})").unwrap();
                    format!("t{i}")
                }
                Op::BitAnd
                | Op::BitOr
                | Op::BitXor
                | Op::Eq
                | Op::Ne
                | Op::Lt
                | Op::Le
                | Op::Gt
                | Op::Ge => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let lhs = stack.pop().ok_or_else(bad)?;
                    let sym = match op {
                        Op::BitAnd => "&",
                        Op::BitOr => "|",
                        Op::BitXor => "^",
                        Op::Eq => "==",
                        Op::Ne => "!=",
                        Op::Lt => "<",
                        Op::Le => "<=",
                        Op::Gt => ">",
                        Op::Ge => ">=",
                        _ => unreachable!(),
                    };
                    writeln!(out, "{indent}t{i} := ({lhs}) {sym} ({rhs})").unwrap();
                    format!("t{i}")
                }
                Op::BranchFalse(idx) => {
                    let condition = stack.pop().ok_or_else(bad)?;
                    writeln!(out, "{indent}if {condition} {{").unwrap();
                    layout.enter(*idx, f.ops.len());
                    continue;
                }
                Op::Ret => {
                    let value = stack.pop().ok_or_else(bad)?;
                    writeln!(out, "{indent}return {value}, true").unwrap();
                    returned = true;
                    continue;
                }
            };
            stack.push(name);
        }
        if returned {
            layout.advance(f.ops.len(), |depth, is_else| {
                writeln!(
                    out,
                    "{}{}",
                    "    ".repeat(1 + depth),
                    if is_else { "} else {" } else { "}" }
                )
                .unwrap();
            });
            out.push_str("}\n");
        } else {
            if stack.len() != 1 {
                return Err("Morph Go: missing return value".into());
            }
            writeln!(out, "    return {}, true\n}}", stack[0]).unwrap();
        }
    }
    let generic = module.functions.iter().any(|f| {
        f.ops
            .iter()
            .any(|op| matches!(op, Op::Div | Op::Rem | Op::Shl | Op::Shr))
    });
    let trap = if generic {
        "DUR: arithmetic trap"
    } else {
        "DUR: arithmetic trap: overflow"
    };
    writeln!(out,"\nfunc main() {{\n    result, ok := dur_fn_main()\n    if !ok {{\n        fmt.Fprintln(os.Stderr, \"{trap}\")\n        os.Exit(1)\n    }}\n    fmt.Println(result)\n}}").unwrap();
    Ok(out)
}
