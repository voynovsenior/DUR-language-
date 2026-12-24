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

/// Layout of validated terminal if/else trees. A true arm stops at the false
/// target; a false arm stops at the enclosing arm boundary. No join is needed.
#[derive(Default)]
pub(super) struct BranchLayout {
    // (else entry, end of enclosing region, currently in false arm)
    frames: Vec<(usize, usize, bool)>,
}

impl BranchLayout {
    pub(super) fn depth(&self) -> usize {
        self.frames.len()
    }

    pub(super) fn enter(&mut self, target: usize, function_end: usize) {
        let end = self.frames.last().map_or(
            function_end,
            |&(split, end, in_else)| {
                if in_else {
                    end
                } else {
                    split
                }
            },
        );
        self.frames.push((target, end, false));
    }

    /// Close inner regions before opening an outer else at the same offset.
    pub(super) fn advance(&mut self, i: usize, mut boundary: impl FnMut(usize, bool)) {
        while self.frames.last().is_some_and(|&(_, end, _)| end == i) {
            self.frames.pop();
            boundary(self.depth(), false);
        }
        let depth = self.depth();
        if let Some((split, _, in_else)) = self.frames.last_mut() {
            if *split == i {
                *in_else = true;
                boundary(depth - 1, true);
            }
        }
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
    let has_div = module.functions.iter().any(|f| f.ops.contains(&Op::Div));
    let has_rem = module.functions.iter().any(|f| f.ops.contains(&Op::Rem));
    let has_shl = module.functions.iter().any(|f| f.ops.contains(&Op::Shl));
    let has_shr = module.functions.iter().any(|f| f.ops.contains(&Op::Shr));
    let trap = if has_div || has_rem || has_shl || has_shr {
        "DUR: arithmetic trap"
    } else {
        "DUR: arithmetic trap: overflow"
    };
    if c && has_div {
        out.push_str("static inline dur_result dur_div(int64_t a, int64_t b) {\n    if (b == 0 || (a == INT64_MIN && b == -1)) return dur_overflow();\n    return dur_ok(a / b);\n}\n");
    }
    if c && has_rem {
        out.push_str("static inline dur_result dur_rem(int64_t a, int64_t b) {\n    if (b == 0 || (a == INT64_MIN && b == -1)) return dur_overflow();\n    return dur_ok(a % b);\n}\n");
    }
    if c && (has_shl
        || has_shr
        || module.functions.iter().any(|f| {
            f.ops
                .iter()
                .any(|op| matches!(op, Op::BitAnd | Op::BitOr | Op::BitXor | Op::BitNot))
        }))
    {
        // uint64_t conversion is modulo 2^64. Reconstruct the signed value
        // without converting an out-of-range unsigned integer to int64_t.
        out.push_str("static inline int64_t dur_from_bits(uint64_t u) {\n    if (u <= (uint64_t)INT64_MAX) return (int64_t)u;\n    return -INT64_C(1) - (int64_t)(UINT64_MAX - u);\n}\n");
    }
    if c && has_shl {
        // Bounds are on unsigned magnitudes, never a signed left shift.
        // The negative magnitude has one extra admissible value (2^63).
        out.push_str("static inline dur_result dur_shl(int64_t a, int64_t b) {\n    if (b < 0 || b > 63) return dur_overflow();\n    uint64_t magnitude = a < 0 ? UINT64_C(0) - (uint64_t)a : (uint64_t)a;\n    uint64_t bound = a < 0 ? (UINT64_C(1) << 63) : (uint64_t)INT64_MAX;\n    if (magnitude > (bound >> b)) return dur_overflow();\n    return dur_ok(dur_from_bits((uint64_t)a << b));\n}\n");
    }
    if c && has_shr {
        // Explicit sign extension: never shift a signed negative integer;
        // zero count must not evaluate a shift by 64 to form the sign mask.
        out.push_str("static inline dur_result dur_shr(int64_t a, int64_t b) {\n    if (b < 0 || b > 63) return dur_overflow();\n    uint64_t bits = (uint64_t)a >> b;\n    if (a < 0 && b != 0) bits |= UINT64_MAX << (64 - b);\n    return dur_ok(dur_from_bits(bits));\n}\n");
    }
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
        let mut layout = BranchLayout::default();
        let mut returned = false;
        let boundary = |out: &mut String, depth, is_else| {
            let indent = "    ".repeat(1 + depth);
            out.push_str(&indent);
            out.push_str(if is_else { "} else {\n" } else { "}\n" });
        };
        for (i, op) in f.ops.iter().enumerate() {
            layout.advance(i, |depth, is_else| boundary(&mut out, depth, is_else));
            let indent = "    ".repeat(1 + layout.depth());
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
                        writeln!(out, "{indent}const bool t{i} = {lhs} {operator} {rhs};").unwrap();
                    } else {
                        writeln!(out, "{indent}let t{i} = {lhs} {operator} {rhs};").unwrap();
                    }
                    format!("t{i}")
                }
                Op::BranchFalse(target) => {
                    let condition = stack.pop().ok_or_else(bad)?;
                    if c {
                        writeln!(out, "{indent}if ({condition}) {{").unwrap();
                    } else {
                        writeln!(out, "{indent}if {condition} {{").unwrap();
                    }
                    layout.enter(*target, f.ops.len());
                    continue;
                }
                Op::Ret => {
                    let value = stack.pop().ok_or_else(bad)?;
                    if c {
                        writeln!(out, "{indent}return dur_ok({value});").unwrap();
                    } else {
                        writeln!(out, "{indent}Some({value})").unwrap();
                    }
                    returned = true;
                    continue;
                }
                Op::Bind(idx) => {
                    let value = stack.pop().ok_or_else(bad)?;
                    if c {
                        writeln!(out, "{indent}const int64_t dur_local_{idx} = {value};\n{indent}(void)dur_local_{idx};").unwrap();
                    } else {
                        writeln!(out, "{indent}let dur_local_{idx}: i64 = {value};").unwrap();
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
                        writeln!(out, "{indent}const dur_result t{i} = {symbol}({args});\n{indent}if (!t{i}.ok) return t{i};").unwrap();
                        format!("t{i}.value")
                    } else {
                        writeln!(out, "{indent}let t{i} = {symbol}({args})?;").unwrap();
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
                    writeln!(out, "{indent}let t{i}: i64 = {n};").unwrap();
                    format!("t{i}")
                }
                Op::Shl | Op::Shr => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let lhs = stack.pop().ok_or_else(bad)?;
                    if c {
                        let helper = if matches!(op, Op::Shl) { "shl" } else { "shr" };
                        writeln!(out, "{indent}const dur_result t{i} = dur_{helper}({lhs}, {rhs});\n{indent}if (!t{i}.ok) return t{i};").unwrap();
                        format!("t{i}.value")
                    } else {
                        // Rust checked_shl checks the count, not signed overflow.
                        // A widened i128 shift is exact for every i64 and count <=63.
                        writeln!(
                            out,
                            "{indent}if !(0..=63).contains(&{rhs}) {{ return None; }}"
                        )
                        .unwrap();
                        if matches!(op, Op::Shl) {
                            writeln!(out, "{indent}let t{i} = <i64 as std::convert::TryFrom<i128>>::try_from(({lhs} as i128) << ({rhs} as u32)).ok()?;").unwrap();
                        } else {
                            writeln!(out, "{indent}let t{i} = {lhs} >> ({rhs} as u32);").unwrap();
                        }
                        format!("t{i}")
                    }
                }
                Op::BitAnd | Op::BitOr | Op::BitXor | Op::BitNot => {
                    let rhs = stack.pop().ok_or_else(bad)?;
                    let expr = if matches!(op, Op::BitNot) {
                        if c {
                            format!("~(uint64_t)({rhs})")
                        } else {
                            format!("!({rhs})")
                        }
                    } else {
                        let lhs = stack.pop().ok_or_else(bad)?;
                        let sym = match op {
                            Op::BitAnd => "&",
                            Op::BitOr => "|",
                            Op::BitXor => "^",
                            _ => unreachable!(),
                        };
                        if c {
                            format!("(uint64_t)({lhs}) {sym} (uint64_t)({rhs})")
                        } else {
                            format!("({lhs}) {sym} ({rhs})")
                        }
                    };
                    if c {
                        writeln!(out, "{indent}const int64_t t{i} = dur_from_bits({expr});")
                            .unwrap();
                    } else {
                        writeln!(out, "{indent}let t{i}: i64 = {expr};").unwrap();
                    }
                    format!("t{i}")
                }
                Op::Add | Op::Sub | Op::Mul | Op::Div | Op::Rem | Op::Neg => {
                    let operator = match op {
                        Op::Add => "add",
                        Op::Sub => "sub",
                        Op::Mul => "mul",
                        Op::Div => "div",
                        Op::Rem => "rem",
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
                        writeln!(out, "{indent}const dur_result t{i} = dur_{operator}({lhs}{suffix});\n{indent}if (!t{i}.ok) return t{i};").unwrap();
                        format!("t{i}.value")
                    } else {
                        writeln!(
                            out,
                            "{indent}let t{i} = {lhs}.checked_{operator}({})?;",
                            rhs.unwrap_or_default()
                        )
                        .unwrap();
                        format!("t{i}")
                    }
                }
            };
            stack.push(name);
        }
        if returned {
            layout.advance(f.ops.len(), |depth, is_else| {
                boundary(&mut out, depth, is_else)
            });
            out.push_str("}\n");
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
    let entry = if c {
        "\nint main(void) {\n    const dur_result r = dur_fn_main();\n    if (!r.ok) { fputs(\"DUR: arithmetic trap: overflow\\n\", stderr); return 1; }\n    printf(\"%\" PRId64 \"\\n\", r.value);\n    return 0;\n}\n"
    } else {
        "\nfn main() {\n    match dur_fn_main() {\n        Some(value) => println!(\"{}\", value),\n        None => { eprintln!(\"DUR: arithmetic trap: overflow\"); std::process::exit(1); }\n    }\n}\n"
    };
    out.push_str(&entry.replace("DUR: arithmetic trap: overflow", trap));
    Ok(out)
}
