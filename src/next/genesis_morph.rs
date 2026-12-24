//! Editable C11 and Rust exports of Genesis integer expressions (not an importer).
//! Both target entrypoints print a signed result, or trap before printing a value.
use super::genesis::{Module, Op};
use std::collections::BTreeSet;
use std::fmt::Write as _;

const C_PRELUDE: &str = include_str!("genesis_morph/checked.c.inc");

/// Injective target identifier encoding: preserve ASCII letters/digits, escape every
/// other UTF-8 byte (including underscore). Prefixes isolate target keywords/locals.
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

fn c_int(n: i64) -> String {
    if n == i64::MIN {
        "INT64_MIN".into()
    } else if n < 0 {
        format!("(-INT64_C({}))", -n)
    } else {
        format!("INT64_C({n})")
    }
}

/// Emit one editable translation unit. Strictly rejects malformed IR; never emits
/// an approximate translation. `dur_fn_name` is also callable with explicit args.
pub fn emit(module: &Module, target: &str) -> Result<String, String> {
    module.validate()?;
    let c = match target {
        "c" => true,
        "rust" => false,
        _ => {
            return Err(format!(
                "Morph: unsupported target {target:?}; expected c or rust"
            ))
        }
    };
    let mut out = if c {
        C_PRELUDE.to_owned()
    } else {
        "// DUR Genesis Morph: editable Rust, checked signed 64-bit arithmetic.\n#![allow(non_snake_case, unused_variables)]\n".into()
    };
    // IR2 calls may target functions defined after the caller. Emit prototypes
    // only when needed so legacy call-free IR1 text is unchanged.
    if c && module
        .functions
        .iter()
        .any(|f| f.ops.iter().any(|op| matches!(op, Op::Call(_))))
    {
        out.push_str("\n// Forward declarations for the validated acyclic call graph.\n");
        for f in &module.functions {
            let args = if f.params.is_empty() {
                "void".into()
            } else {
                f.params
                    .iter()
                    .map(|p| format!("int64_t {}", ident("dur_arg_", p)))
                    .collect::<Vec<_>>()
                    .join(", ")
            };
            writeln!(out, "dur_result {}({args});", ident("dur_fn_", &f.name)).unwrap();
        }
    }
    let mut names = BTreeSet::new();
    let mut has_main = false;
    for f in &module.functions {
        let symbol = ident("dur_fn_", &f.name);
        if !names.insert(&f.name) {
            return Err(format!("Morph: duplicate function {}", f.name));
        }
        let params: Vec<_> = f.params.iter().map(|p| ident("dur_arg_", p)).collect();
        if params.iter().collect::<BTreeSet<_>>().len() != params.len() {
            return Err(format!("Morph: duplicate parameter in {}", f.name));
        }
        if f.name == "main" {
            if !params.is_empty() {
                return Err("Morph: main must have no parameters".into());
            }
            has_main = true;
        }
        let params_decl = params
            .iter()
            .map(|p| {
                if c {
                    format!("int64_t {p}")
                } else {
                    format!("{p}: i64")
                }
            })
            .collect::<Vec<_>>()
            .join(", ");
        writeln!(
            out,
            "\n// DUR source byte range [{}..{}).",
            f.span.0, f.span.1
        )
        .unwrap();
        if c {
            let args = if params.is_empty() {
                "void"
            } else {
                &params_decl
            };
            writeln!(out, "dur_result {symbol}({args}) {{").unwrap();
            for p in &params {
                writeln!(out, "    (void){p};").unwrap();
            }
        } else {
            writeln!(out, "pub fn {symbol}({params_decl}) -> Option<i64> {{").unwrap();
        }
        let mut stack: Vec<String> = Vec::new();
        // Validation guarantees one branch, two return terminators, and balanced
        // arms. Remember source boundaries only to indent the actual lazy blocks.
        let mut branch: Option<(usize, usize)> = None; // else IR index, output offset
        let mut completed_branch = false;
        for (i, op) in f.ops.iter().enumerate() {
            let bad = || format!("Morph: {} op {i}: invalid operand stack", f.name);
            let name = match op {
                Op::Eq | Op::Ne | Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let lhs = stack.pop().ok_or_else(bad)?;
                    let operator = match op {
                        Op::Eq => "==",
                        Op::Ne => "!=",
                        Op::Lt => "<",
                        Op::Le => "<=",
                        Op::Gt => ">",
                        _ => ">=",
                    };
                    if c {
                        writeln!(out, "    const bool t{i} = {lhs} {operator} {rhs};").unwrap();
                    } else {
                        writeln!(out, "    let t{i} = {lhs} {operator} {rhs};").unwrap();
                    }
                    format!("t{i}")
                }
                Op::BranchFalse(target) => {
                    let condition = stack.pop().ok_or_else(bad)?;
                    if c {
                        writeln!(out, "    if ({condition}) {{").unwrap();
                    } else {
                        writeln!(out, "    if {condition} {{").unwrap();
                    }
                    branch = Some((*target, out.len()));
                    continue;
                }
                Op::Ret => {
                    let value = stack.pop().ok_or_else(bad)?;
                    if c {
                        writeln!(out, "    return dur_ok({value});").unwrap();
                    } else {
                        writeln!(out, "    Some({value})").unwrap();
                    }
                    let (target, start) = branch.ok_or_else(bad)?;
                    let arm = out.split_off(start);
                    for line in arm.lines() {
                        writeln!(out, "    {line}").unwrap();
                    }
                    if i + 1 == target {
                        out.push_str("    } else {\n");
                        branch = Some((target, out.len()));
                    } else {
                        out.push_str("    }\n}\n");
                        completed_branch = true;
                    }
                    continue;
                }
                Op::Bind(idx) => {
                    let value = stack.pop().ok_or_else(bad)?;
                    if c {
                        writeln!(out, "    const int64_t dur_local_{idx} = {value};\n    (void)dur_local_{idx};").unwrap();
                    } else {
                        writeln!(out, "    let dur_local_{idx}: i64 = {value};").unwrap();
                    }
                    continue;
                }
                Op::Local(idx) => format!("dur_local_{idx}"),
                Op::Call(idx) => {
                    let callee = module
                        .functions
                        .get(*idx)
                        .ok_or_else(|| format!("Morph: {} op {i}: invalid call target", f.name))?;
                    let symbol = ident("dur_fn_", &callee.name);
                    let base = stack
                        .len()
                        .checked_sub(callee.params.len())
                        .ok_or_else(bad)?;
                    // Each checked computation has already been materialized;
                    // arguments are pure reads, so C's evaluation order is irrelevant.
                    let args = stack.split_off(base).join(", ");
                    if c {
                        writeln!(out, "    const dur_result t{i} = {symbol}({args});\n    if (!t{i}.ok) return t{i};").unwrap();
                        format!("t{i}.value")
                    } else {
                        writeln!(out, "    let t{i} = {symbol}({args})?;").unwrap();
                        format!("t{i}")
                    }
                }
                Op::Arg(idx) => params
                    .get(*idx)
                    .ok_or_else(|| format!("Morph: {} op {i}: missing argument {idx}", f.name))?
                    .clone(),
                Op::Const(n) if c => c_int(*n),
                Op::Const(n) if *n == i64::MIN => "i64::MIN".into(),
                Op::Const(n) => {
                    writeln!(out, "    let t{i}: i64 = {n};").unwrap();
                    format!("t{i}")
                }
                Op::Add | Op::Sub | Op::Mul | Op::Neg => {
                    let operator = match op {
                        Op::Add => "add",
                        Op::Sub => "sub",
                        Op::Mul => "mul",
                        _ => "neg",
                    };
                    let r = stack.pop().ok_or_else(bad)?;
                    let (lhs, rhs) = if matches!(op, Op::Neg) {
                        (r, None)
                    } else {
                        (stack.pop().ok_or_else(bad)?, Some(r))
                    };
                    if c {
                        let suffix = rhs.map_or_else(String::new, |r| format!(", {r}"));
                        writeln!(out, "    const dur_result t{i} = dur_{operator}({lhs}{suffix});\n    if (!t{i}.ok) return t{i};").unwrap();
                        format!("t{i}.value")
                    } else {
                        writeln!(
                            out,
                            "    let t{i} = {lhs}.checked_{operator}({})?;",
                            rhs.unwrap_or_default()
                        )
                        .unwrap();
                        format!("t{i}")
                    }
                }
            };
            stack.push(name);
        }
        if completed_branch {
            continue;
        }
        if stack.len() != 1 {
            return Err(format!("Morph: {} must return exactly one integer", f.name));
        }
        let value = &stack[0];
        if c {
            writeln!(out, "    return dur_ok({value});\n}}").unwrap();
        } else {
            writeln!(out, "    Some({value})\n}}").unwrap();
        }
    }
    if !has_main {
        return Err("Morph: missing main".into());
    }
    if c {
        out.push_str("\nint main(void) {\n    const dur_result r = dur_fn_main();\n    if (!r.ok) { fputs(\"DUR: arithmetic trap: overflow\\n\", stderr); return 1; }\n    printf(\"%\" PRId64 \"\\n\", r.value);\n    return 0;\n}\n");
    } else {
        out.push_str("\nfn main() {\n    match dur_fn_main() {\n        Some(value) => println!(\"{}\", value),\n        None => { eprintln!(\"DUR: arithmetic trap: overflow\"); std::process::exit(1); }\n    }\n}\n");
    }
    Ok(out)
}
