//! Versioned scalar C ABI. Unlike the native executable backend, defined DUR
//! traps return status values; no C pointer is accepted or dereferenced.
use super::{ast::*, builtins};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

const MAX_FUNCTIONS: usize = 32;
const MAX_PARAMS: usize = 8;
const MAX_NODES: usize = 256; // Per function, including expressions.
const MAX_CALL_DEPTH: usize = 16;

pub struct CAbi {
    pub rust: String,
    pub header: String,
    pub stem: String,
}

struct Admission<'p> {
    nodes: usize,
    allowed: &'p BTreeMap<&'p str, usize>,
    calls: BTreeSet<usize>,
}

fn scalar(t: &Type) -> bool {
    matches!(t, Type::Int | Type::Bool)
}

fn unavailable(feature: &str) -> String {
    format!("C ABI v1 does not support {feature}")
}

impl Admission<'_> {
    fn tick(&mut self) -> Result<(), String> {
        self.nodes += 1;
        if self.nodes > MAX_NODES {
            return Err(format!(
                "C ABI v1: more than {MAX_NODES} AST nodes in a function"
            ));
        }
        Ok(())
    }

    fn expr(&mut self, e: &Expr) -> Result<(), String> {
        self.tick()?;
        match e {
            Expr::Int(_) | Expr::Bool(_) | Expr::Name(..) => {}
            Expr::Unary(_, inner) => self.expr(inner)?,
            Expr::Binary(_, a, b) => {
                self.expr(a)?;
                self.expr(b)?;
            }
            Expr::Call(name, args) => {
                let Some(&target) = self.allowed.get(name.as_str()) else {
                    return Err(unavailable("runtime or unexported calls"));
                };
                if builtins::resolve(name).is_some() {
                    return Err(unavailable("runtime calls"));
                }
                self.calls.insert(target);
                for arg in args {
                    self.expr(arg)?;
                }
            }
            _ => return Err(unavailable("non-scalar expressions")),
        }
        Ok(())
    }

    fn block(&mut self, block: &[Stmt]) -> Result<(), String> {
        for s in block {
            self.tick()?;
            match s {
                Stmt::Let { ty, value, .. } => {
                    if !scalar(ty) {
                        return Err(unavailable("non-scalar locals"));
                    }
                    self.expr(value)?;
                }
                Stmt::Assign { value, .. } | Stmt::Return(value) => self.expr(value)?,
                Stmt::Block(block) => self.block(block)?,
                Stmt::If { cond, yes, no } => {
                    self.expr(cond)?;
                    self.block(yes)?;
                    self.block(no)?;
                }
                Stmt::While { cond, body } => {
                    self.expr(cond)?;
                    self.block(body)?;
                }
                Stmt::Break | Stmt::Continue => {}
                _ => return Err(unavailable("non-scalar statements")),
            }
        }
        Ok(())
    }
}

fn depth(i: usize, calls: &[BTreeSet<usize>], marks: &mut [usize]) -> Result<usize, String> {
    if marks[i] == usize::MAX {
        return Err(unavailable("recursive call graphs"));
    }
    if marks[i] != 0 {
        return Ok(marks[i]);
    }
    marks[i] = usize::MAX;
    let mut height = 1;
    for &callee in &calls[i] {
        height = height.max(1 + depth(callee, calls, marks)?);
    }
    if height > MAX_CALL_DEPTH {
        return Err(format!("C ABI v1: call depth exceeds {MAX_CALL_DEPTH}"));
    }
    marks[i] = height;
    Ok(height)
}

fn safe_c_name(name: &str) -> bool {
    let b = name.as_bytes();
    (1..=64).contains(&b.len())
        && (b[0].is_ascii_alphabetic() || b[0] == b'_')
        && b.iter().all(|c| c.is_ascii_alphanumeric() || *c == b'_')
}

pub(super) fn emit(program: &Program, namespace: &str) -> Result<CAbi, String> {
    emit_for(program, namespace, false).map(|(abi, _)| abi)
}

pub(super) fn emit_freestanding(
    program: &Program,
    namespace: &str,
) -> Result<(CAbi, Vec<String>), String> {
    emit_for(program, namespace, true)
}

fn emit_for(
    program: &Program,
    namespace: &str,
    freestanding: bool,
) -> Result<(CAbi, Vec<String>), String> {
    let n = namespace.as_bytes();
    if !(1..=24).contains(&n.len())
        || !n[0].is_ascii_lowercase()
        || !n
            .iter()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
    {
        return Err("C ABI v1 namespace must match [a-z][a-z0-9]{0,23}".into());
    }
    if !program.structs.is_empty()
        || !program.enums.is_empty()
        || !program.traits.is_empty()
        || !program.static_methods.is_empty()
        || !program.impls.is_empty()
    {
        return Err(unavailable("records, enums, and traits"));
    }
    // A standard CLI main can coexist with exports, but never becomes reachable
    // from a wrapper: only the checked functions below enter the closed graph.
    let functions: Vec<_> = program
        .functions
        .iter()
        .filter(|f| f.name != "main")
        .collect();
    if functions.is_empty() || functions.len() > MAX_FUNCTIONS {
        return Err(format!(
            "C ABI v1 expects 1..={MAX_FUNCTIONS} export functions"
        ));
    }
    let allowed: BTreeMap<&str, usize> = functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let mut calls = Vec::new();
    for f in &functions {
        if !safe_c_name(&f.name) {
            return Err(format!(
                "C ABI v1 export name is not a portable identifier: {}",
                f.name
            ));
        }
        if !f.type_params.is_empty() || !f.type_bounds.is_empty() {
            return Err(unavailable("generic functions"));
        }
        if f.params.len() > MAX_PARAMS {
            return Err(format!(
                "C ABI v1: more than {MAX_PARAMS} parameters in {}",
                f.name
            ));
        }
        if !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t)) {
            return Err(unavailable("exports other than int/int64 and bool"));
        }
        let mut pass = Admission {
            nodes: 0,
            allowed: &allowed,
            calls: BTreeSet::new(),
        };
        pass.block(&f.body)
            .map_err(|e| format!("{}: {e}", f.name))?;
        calls.push(pass.calls);
    }
    let mut marks = vec![0; functions.len()];
    for i in 0..functions.len() {
        depth(i, &calls, &mut marks)?;
    }

    let prefix = if freestanding {
        "dur_freestanding_v1"
    } else {
        "dur_abi_v1"
    };
    let stem = format!("{prefix}_{namespace}");
    let upper = stem.to_ascii_uppercase();
    let mut rust = String::new();
    if freestanding {
        rust.push_str("#![no_std]\n");
    }
    rust.push_str(RUNTIME);
    rust.push_str(if freestanding {
        FREESTANDING_BOUNDARY
    } else {
        HOSTED_BOUNDARY
    });
    let mut header = format!("#ifndef {upper}_H\n#define {upper}_H\n#include <stdint.h>\n");
    if freestanding {
        header.push_str(
            &HEADER
                .replace("DUR_ABI_V1", "DUR_FREESTANDING_V1")
                .replace("dur_abi_v1", "dur_freestanding_v1"),
        );
    } else {
        header.push_str(HEADER);
    }
    let mut exports = Vec::new();
    for f in functions {
        write!(rust, "fn {}(", encoded("dur_impl_", &f.name)).unwrap();
        for (t, p) in &f.params {
            write!(rust, "{}: {}, ", encoded("dur_bind_", p), rust_type(t)).unwrap();
        }
        writeln!(
            rust,
            "fuel: &mut u64) -> Result<{}, i64> {{\n    dur_tick(fuel)?;",
            rust_type(&f.ret)
        )
        .unwrap();
        emit_block(&mut rust, &f.body, 1)?;
        rust.push_str("    Err(DUR_INTERNAL)\n}\n");

        let symbol = format!("{stem}_{}", f.name);
        // The only lint exception is ABI symbol naming for a checked literal;
        // the generated wrapper contains only a safe call and conversions.
        writeln!(
            rust,
            "#[allow(unsafe_code)]\n#[unsafe(no_mangle)]\npub extern \"C\" fn {symbol}("
        )
        .unwrap();
        write!(header, "{prefix}_result {symbol}(").unwrap();
        if f.params.is_empty() {
            header.push_str("void");
        }
        for (i, (t, _)) in f.params.iter().enumerate() {
            if i != 0 {
                header.push_str(", ");
            }
            let (wire, c) = if *t == Type::Int {
                ("i64", "int64_t")
            } else {
                ("u8", "uint8_t")
            };
            writeln!(rust, "    arg{i}: {wire},").unwrap();
            write!(header, "{c} arg{i}").unwrap();
        }
        header.push_str(");\n");
        rust.push_str(") -> DurResult {\n    dur_boundary(|| {\n");
        for (i, (t, _)) in f.params.iter().enumerate() {
            if *t == Type::Bool {
                writeln!(rust, "        let arg{i} = match arg{i} {{ 0 => false, 1 => true, _ => return Err(DUR_INPUT) }};").unwrap();
            }
        }
        rust.push_str("        let mut fuel = 1_000_000;\n");
        write!(
            rust,
            "        let value = {}(",
            encoded("dur_impl_", &f.name)
        )
        .unwrap();
        for i in 0..f.params.len() {
            write!(rust, "arg{i}, ").unwrap();
        }
        rust.push_str("&mut fuel)?;\n");
        if f.ret == Type::Bool {
            rust.push_str("        Ok(if value { 1 } else { 0 })\n");
        } else {
            rust.push_str("        Ok(value)\n");
        }
        rust.push_str("    })\n}\n");
        exports.push(symbol);
    }
    header.push_str("#ifdef __cplusplus\n}\n#endif\n#endif\n");
    Ok((CAbi { rust, header, stem }, exports))
}

fn encoded(prefix: &str, name: &str) -> String {
    let mut out = prefix.to_string();
    for b in name.bytes() {
        write!(out, "{b:02x}").unwrap();
    }
    out
}

fn rust_type(t: &Type) -> &'static str {
    match t {
        Type::Int => "i64",
        Type::Bool => "bool",
        _ => unreachable!("types admitted before emission"),
    }
}

fn arithmetic(op: &Binary) -> Option<&'static str> {
    match op {
        Binary::Add => Some("checked_add"),
        Binary::Sub => Some("checked_sub"),
        Binary::Mul => Some("checked_mul"),
        Binary::Div => Some("checked_div"),
        Binary::Rem => Some("checked_rem"),
        _ => None,
    }
}

fn emit_expr(out: &mut String, e: &Expr) -> Result<(), String> {
    match e {
        Expr::Int(i64::MIN) => out.push_str("i64::MIN"),
        Expr::Int(n) => write!(out, "({n}i64)").unwrap(),
        Expr::Bool(b) => write!(out, "{b}").unwrap(),
        Expr::Name(name, _) => out.push_str(&encoded("dur_bind_", name)),
        Expr::Unary(op, inner) => {
            out.push('(');
            if *op == Unary::Not {
                out.push('!');
            }
            emit_expr(out, inner)?;
            out.push(')');
            if *op == Unary::Neg {
                out.push_str(".checked_neg().ok_or(DUR_ARITHMETIC)?");
            }
        }
        Expr::Binary(op, a, b) => {
            out.push('(');
            if let Some(method) = arithmetic(op) {
                out.push('(');
                emit_expr(out, a)?;
                write!(out, ").{method}(").unwrap();
                emit_expr(out, b)?;
                out.push_str(").ok_or(DUR_ARITHMETIC)?");
            } else {
                emit_expr(out, a)?;
                out.push_str(match op {
                    Binary::Eq => " == ",
                    Binary::Ne => " != ",
                    Binary::Lt => " < ",
                    Binary::Le => " <= ",
                    Binary::Gt => " > ",
                    Binary::Ge => " >= ",
                    Binary::And => " && ",
                    Binary::Or => " || ",
                    _ => return Err(unavailable("unknown binary operators")),
                });
                emit_expr(out, b)?;
            }
            out.push(')');
        }
        Expr::Call(name, args) => {
            write!(out, "{}(", encoded("dur_impl_", name)).unwrap();
            for arg in args {
                emit_expr(out, arg)?;
                out.push_str(", ");
            }
            out.push_str("fuel)?");
        }
        _ => return Err(unavailable("non-scalar expressions")),
    }
    Ok(())
}

fn emit_block(out: &mut String, block: &[Stmt], d: usize) -> Result<(), String> {
    let prefix = "    ".repeat(d);
    for s in block {
        write!(out, "{prefix}dur_tick(fuel)?;\n{prefix}").unwrap();
        match s {
            Stmt::Let {
                mutable,
                ty,
                name,
                value,
            } => {
                let mutable = if *mutable { "mut " } else { "" };
                write!(
                    out,
                    "let {mutable}{}: {} = ",
                    encoded("dur_bind_", name),
                    rust_type(ty)
                )
                .unwrap();
                emit_expr(out, value)?;
                out.push_str(";\n");
            }
            Stmt::Assign {
                name, op, value, ..
            } => {
                let dst = encoded("dur_bind_", name);
                write!(out, "{dst} = ").unwrap();
                let checked = match op {
                    AssignOp::Set => None,
                    AssignOp::Add => Some("checked_add"),
                    AssignOp::Sub => Some("checked_sub"),
                    AssignOp::Mul => Some("checked_mul"),
                    AssignOp::Div => Some("checked_div"),
                    AssignOp::Rem => Some("checked_rem"),
                };
                if let Some(method) = checked {
                    write!(out, "{dst}.{method}(").unwrap();
                }
                emit_expr(out, value)?;
                if checked.is_some() {
                    out.push_str(").ok_or(DUR_ARITHMETIC)?");
                }
                out.push_str(";\n");
            }
            Stmt::Return(e) => {
                out.push_str("return Ok(");
                emit_expr(out, e)?;
                out.push_str(");\n");
            }
            Stmt::If { cond, yes, no } => {
                out.push_str("if ");
                emit_expr(out, cond)?;
                out.push_str(" {\n");
                emit_block(out, yes, d + 1)?;
                write!(out, "{prefix}}}").unwrap();
                if !no.is_empty() {
                    out.push_str(" else {\n");
                    emit_block(out, no, d + 1)?;
                    write!(out, "{prefix}}}").unwrap();
                }
                out.push('\n');
            }
            Stmt::While { cond, body } => {
                out.push_str("while { dur_tick(fuel)?; ");
                emit_expr(out, cond)?;
                out.push_str(" } {\n");
                emit_block(out, body, d + 1)?;
                writeln!(out, "{prefix}}}").unwrap();
            }
            Stmt::Block(block) => {
                out.push_str("{\n");
                emit_block(out, block, d + 1)?;
                writeln!(out, "{prefix}}}").unwrap();
            }
            Stmt::Break => out.push_str("break;\n"),
            Stmt::Continue => out.push_str("continue;\n"),
            _ => return Err(unavailable("non-scalar statements")),
        }
    }
    Ok(())
}

const HEADER: &str = r#"
#ifndef DUR_ABI_V1_COMMON
#define DUR_ABI_V1_COMMON
typedef struct dur_abi_v1_result {
    int64_t value;
    int64_t status;
} dur_abi_v1_result;
#define DUR_ABI_V1_OK 0
#define DUR_ABI_V1_ARITHMETIC 1
#define DUR_ABI_V1_FUEL 2
#define DUR_ABI_V1_INPUT 3
#define DUR_ABI_V1_INTERNAL 4
#endif
#ifdef __cplusplus
extern "C" {
#endif
"#;

const RUNTIME: &str = r#"#![deny(unsafe_code)]
#![allow(dead_code, unused_parens, unused_mut, unused_variables, unreachable_code)]
const DUR_ARITHMETIC: i64 = 1;
const DUR_FUEL: i64 = 2;
const DUR_INPUT: i64 = 3;
const DUR_INTERNAL: i64 = 4;
#[repr(C)]
pub struct DurResult { value: i64, status: i64 }
fn dur_tick(fuel: &mut u64) -> Result<(), i64> {
    *fuel = fuel.checked_sub(1).ok_or(DUR_FUEL)?;
    Ok(())
}
"#;

const HOSTED_BOUNDARY: &str = r#"fn dur_boundary(f: impl FnOnce() -> Result<i64, i64> + std::panic::UnwindSafe) -> DurResult {
    match std::panic::catch_unwind(f) {
        Ok(Ok(value)) => DurResult { value, status: 0 },
        Ok(Err(status)) => DurResult { value: 0, status },
        // A panic payload destructor can itself panic; do not let it run across
        // a C boundary. This path is not a DUR trap and should never be needed.
        Err(payload) => {
            std::mem::forget(payload);
            DurResult { value: 0, status: DUR_INTERNAL }
        }
    }
}
"#;

const FREESTANDING_BOUNDARY: &str = r#"fn dur_boundary(f: impl FnOnce() -> Result<i64, i64>) -> DurResult {
    match f() {
        Ok(value) => DurResult { value, status: 0 },
        Err(status) => DurResult { value: 0, status },
    }
}
"#;
