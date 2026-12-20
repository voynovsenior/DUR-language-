//! Versioned scalar C ABI. Unlike the native executable backend, defined DUR
//! traps return status values; no C pointer is accepted or dereferenced.
use super::{ast::*, builtins};
mod records;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

const MAX_FUNCTIONS: usize = 32;
const MAX_PARAMS: usize = 8;
const MAX_NODES: usize = 256; // Per function, including expressions.
const MAX_CALL_DEPTH: usize = 16;

pub(super) const RESULT_SIZE: usize = 16;
pub(super) const RESULT_ALIGN: usize = 8;
pub(super) const VALUE_OFFSET: usize = 0;
pub(super) const STATUS_OFFSET: usize = 8;
pub(super) const FAILURE_VALUE: i64 = 0;
pub(super) const STATUS_CODES: [(&str, i64); 5] = [
    ("OK", 0),
    ("ARITHMETIC", 1),
    ("FUEL", 2),
    ("INPUT", 3),
    ("INTERNAL", 4),
];

struct Export {
    symbol: String,
    parameters: Vec<String>,
    success_value: &'static str,
}

pub struct CAbi {
    pub rust: String,
    pub header: String,
    pub stem: String,
    prefix: &'static str,
    word: bool,
    exports: Vec<Export>,
    records: Vec<records::Record>,
}

fn json_text(out: &mut String, value: &str) {
    out.push('"');
    for c in value.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if c <= '\u{1f}' => write!(out, "\\u{:04x}", u32::from(c)).unwrap(),
            c => out.push(c),
        }
    }
    out.push('"');
}

impl CAbi {
    /// Describe the scalar declarations shared by the emitted C header and
    /// Rust library. The CLI supplies the concrete supported target and filenames.
    /// This is layout metadata, not conformance evidence for arbitrary binaries.
    pub fn layout_manifest(
        &self,
        target: &str,
        archive: &str,
        header: &str,
        response: &str,
    ) -> String {
        let format = if self.word {
            "dur-c-word-abi-layout-v1"
        } else if self.records.is_empty() {
            "dur-c-abi-layout-v1"
        } else {
            "dur-c-record-abi-layout-v1"
        };
        let mut out = format!("{{\n  \"format\":\"{format}\",\n  \"abi\":");
        json_text(&mut out, self.prefix);
        out.push_str(",\n  \"target\":");
        json_text(&mut out, target);
        out.push_str(",\n  \"calling_convention\":\"target-c\",\n  \"endianness\":\"little\",");
        out.push_str("\n  \"artifacts\":{\"archive\":");
        json_text(&mut out, archive);
        out.push_str(",\"header\":");
        json_text(&mut out, header);
        out.push_str(",\"link_response\":");
        json_text(&mut out, response);
        let value_type = if self.word { "uint64_t" } else { "int64_t" };
        let status_type = if self.word {
            r#","status_field_type":"int64_t""#
        } else {
            ""
        };
        writeln!(
            out,
            "}},\n  \"result\":{{\"size\":{RESULT_SIZE},\"align\":{RESULT_ALIGN},\"value_offset\":{VALUE_OFFSET},\"status_offset\":{STATUS_OFFSET},\"field_type\":\"{value_type}\"{status_type},\"failure_value\":{FAILURE_VALUE}}},"
        )
        .unwrap();
        out.push_str("  \"statuses\":{");
        for (i, (name, value)) in STATUS_CODES.iter().enumerate() {
            if i != 0 {
                out.push(',');
            }
            write!(out, "\"{}\":{value}", name.to_ascii_lowercase()).unwrap();
        }
        out.push_str("},\n");
        if !self.records.is_empty() {
            out.push_str("  \"records\":[");
            for (i, record) in self.records.iter().enumerate() {
                if i != 0 {
                    out.push(',');
                }
                record.describe(&mut out);
            }
            out.push_str("],\n");
        }
        out.push_str("  \"exports\":[\n");
        for (i, export) in self.exports.iter().enumerate() {
            if i != 0 {
                out.push_str(",\n");
            }
            out.push_str("    {\"symbol\":");
            json_text(&mut out, &export.symbol);
            out.push_str(",\"parameters\":[");
            for (j, parameter) in export.parameters.iter().enumerate() {
                if j != 0 {
                    out.push(',');
                }
                json_text(&mut out, parameter);
            }
            out.push_str("],\"success_value\":");
            json_text(&mut out, export.success_value);
            out.push('}');
        }
        out.push_str("\n  ]\n}\n");
        out
    }
}

struct Admission<'p> {
    record_inputs: bool,
    word: bool,
    nodes: usize,
    allowed: &'p BTreeMap<&'p str, usize>,
    calls: BTreeSet<usize>,
}

fn scalar(t: &Type, word: bool) -> bool {
    matches!(t, Type::Int | Type::Bool) || word && *t == Type::UInt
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
            Expr::UInt(_) if self.word => {}
            Expr::Unary(_, inner) => self.expr(inner)?,
            Expr::Field(base, _, _) if self.record_inputs => self.expr(base)?,
            Expr::Binary(_, a, b) => {
                self.expr(a)?;
                self.expr(b)?;
            }
            Expr::Call(name, args, _) => {
                if let Some(operation) = builtins::Wrapping::for_name(name) {
                    if operation.unsigned && !self.word {
                        return Err(unavailable("unsigned wrapping outside word mode"));
                    }
                    for arg in args {
                        self.expr(arg)?;
                    }
                    return Ok(());
                }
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
                    if !scalar(ty, self.word) {
                        return Err(unavailable("non-scalar locals"));
                    }
                    self.expr(value)?;
                }
                Stmt::Assign { value, .. } | Stmt::Return(value, _) => self.expr(value)?,
                Stmt::Block(block) | Stmt::Loop(block) => self.block(block)?,
                Stmt::If { cond, yes, no, .. } => {
                    self.expr(cond)?;
                    self.block(yes)?;
                    self.block(no)?;
                }
                Stmt::While { cond, body, .. } => {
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
    emit_for(program, namespace, AbiMode::Scalar, None)
}

pub(super) fn emit_word(program: &Program, namespace: &str) -> Result<CAbi, String> {
    emit_for(program, namespace, AbiMode::Word, None)
}

pub(super) fn emit_freestanding(
    program: &Program,
    namespace: &str,
) -> Result<(CAbi, Vec<String>), String> {
    let abi = emit_for(program, namespace, AbiMode::Freestanding, None)?;
    let names = abi
        .exports
        .iter()
        .map(|export| export.symbol.clone())
        .collect();
    Ok((abi, names))
}

#[derive(PartialEq, Eq)]
enum AbiMode {
    Scalar,
    Word,
    Records,
    Freestanding,
    Provider,
}

pub(super) fn emit_provider(
    program: &Program,
    namespace: &str,
    aliases: &BTreeMap<String, String>,
) -> Result<CAbi, String> {
    emit_for(program, namespace, AbiMode::Provider, Some(aliases))
}

pub(super) fn emit_records(program: &Program, namespace: &str) -> Result<CAbi, String> {
    emit_for(program, namespace, AbiMode::Records, None)
}

fn validate_namespace(namespace: &str) -> Result<(), String> {
    let n = namespace.as_bytes();
    if !(1..=24).contains(&n.len())
        || !n[0].is_ascii_lowercase()
        || !n
            .iter()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
    {
        return Err("C ABI v1 namespace must match [a-z][a-z0-9]{0,23}".into());
    }
    Ok(())
}

pub(super) fn provider_stem(namespace: &str) -> Result<String, String> {
    validate_namespace(namespace)?;
    Ok(format!("dur_provider_v1_{namespace}"))
}

fn emit_for(
    program: &Program,
    namespace: &str,
    mode: AbiMode,
    aliases: Option<&BTreeMap<String, String>>,
) -> Result<CAbi, String> {
    let freestanding = matches!(mode, AbiMode::Freestanding | AbiMode::Provider);
    let record_inputs = mode == AbiMode::Records;
    let word = mode == AbiMode::Word;
    validate_namespace(namespace)?;
    if (!record_inputs && !program.structs.is_empty())
        || !program.enums.is_empty()
        || !program.traits.is_empty()
        || !program.static_methods.is_empty()
        || !program.impls.is_empty()
    {
        return Err(unavailable("records, enums, and traits"));
    }
    let prefix = match mode {
        AbiMode::Scalar => "dur_abi_v1",
        AbiMode::Word => "dur_word_abi_v1",
        AbiMode::Records => "dur_record_abi_v1",
        AbiMode::Freestanding => "dur_freestanding_v1",
        AbiMode::Provider => "dur_provider_v1",
    };
    let stem = format!("{prefix}_{namespace}");
    let records = if record_inputs {
        records::collect(program, &stem)?
    } else {
        Vec::new()
    };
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
        if !scalar(&f.ret, word)
            || f.params.iter().any(|(t, _)| {
                !scalar(t, word)
                    && !matches!(t, Type::Named(name) if records.iter().any(|r| r.name == *name))
            })
        {
            return Err(unavailable(if word {
                "word exports other than int/int64, uint64 and bool"
            } else {
                "exports other than int/int64 and bool"
            }));
        }
        let mut pass = Admission {
            record_inputs,
            word,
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

    let upper = stem.to_ascii_uppercase();
    let mut rust = String::new();
    if freestanding {
        rust.push_str("#![no_std]\n");
    }
    let value_rust_type = if word { "u64" } else { "i64" };
    let value_c_type = if word { "uint64_t" } else { "int64_t" };
    if word {
        rust.push_str(&RUNTIME.replacen("DurResult { value: i64,", "DurResult { value: u64,", 1));
    } else {
        rust.push_str(RUNTIME);
    }
    rust.push_str(super::emit::CHECKED_SHIFT_CORE);
    rust.push_str(if word {
        WORD_SHIFT_WRAPPERS
    } else {
        SHIFT_WRAPPERS
    });
    for (name, status) in STATUS_CODES {
        writeln!(rust, "const DUR_{name}: i64 = {status};").unwrap();
    }
    writeln!(
        rust,
        "const DUR_FAILURE_VALUE: {value_rust_type} = {FAILURE_VALUE};\n\
         const _: () = {{\n\
             assert!(cfg!(target_endian = \"little\"));\n\
             assert!(core::mem::size_of::<DurResult>() == {RESULT_SIZE});\n\
             assert!(core::mem::align_of::<DurResult>() == {RESULT_ALIGN});\n\
             assert!(core::mem::offset_of!(DurResult, value) == {VALUE_OFFSET});\n\
             assert!(core::mem::offset_of!(DurResult, status) == {STATUS_OFFSET});\n\
         }};"
    )
    .unwrap();
    if freestanding {
        rust.push_str(FREESTANDING_BOUNDARY);
    } else {
        write!(rust, "fn dur_boundary(f: impl FnOnce() -> Result<{value_rust_type}, i64> + std::panic::UnwindSafe) -> DurResult ").unwrap();
        rust.push_str(HOSTED_BOUNDARY_BODY);
    }
    let macros = prefix.to_ascii_uppercase();
    let mut header = format!(
        "#ifndef {upper}_H\n#define {upper}_H\n#include <stdint.h>\n\n\
         #ifndef {macros}_COMMON\n#define {macros}_COMMON\n\
         typedef struct {prefix}_result {{\n    {value_c_type} value;\n    int64_t status;\n}} {prefix}_result;\n"
    );
    for (name, status) in STATUS_CODES {
        writeln!(header, "#define {macros}_{name} {status}").unwrap();
    }
    if word {
        header.push_str(WORD_C_SIGNED_HELPER);
    }
    header.push_str("#endif\n");
    if record_inputs {
        header.push_str("#include <stddef.h>\n");
    }
    header.push_str("#ifdef __cplusplus\nextern \"C\" {\n#endif\n");
    if record_inputs {
        header.push_str("#ifdef __cplusplus\n#define DUR_RECORD_ABI_V1_LAYOUT_ASSERT static_assert\n#define DUR_RECORD_ABI_V1_LAYOUT_ALIGN alignof\n#else\n#define DUR_RECORD_ABI_V1_LAYOUT_ASSERT _Static_assert\n#define DUR_RECORD_ABI_V1_LAYOUT_ALIGN _Alignof\n#endif\n");
        writeln!(header, "DUR_RECORD_ABI_V1_LAYOUT_ASSERT(sizeof({prefix}_result) == {RESULT_SIZE} && DUR_RECORD_ABI_V1_LAYOUT_ALIGN({prefix}_result) == {RESULT_ALIGN} && offsetof({prefix}_result, value) == {VALUE_OFFSET} && offsetof({prefix}_result, status) == {STATUS_OFFSET}, \"DUR result layout mismatch\");").unwrap();
        for record in &records {
            record.declare(&mut rust, &mut header);
        }
        header.push_str(
            "#undef DUR_RECORD_ABI_V1_LAYOUT_ASSERT\n#undef DUR_RECORD_ABI_V1_LAYOUT_ALIGN\n",
        );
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

        let suffix = if let Some(aliases) = aliases {
            let Some(alias) = aliases.get(&f.name) else {
                continue;
            };
            alias
        } else {
            &f.name
        };
        let symbol = format!("{stem}_{suffix}");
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
        let mut parameters = Vec::with_capacity(f.params.len());
        for (i, (t, _)) in f.params.iter().enumerate() {
            if i != 0 {
                header.push_str(", ");
            }
            let (wire, c) = match t {
                Type::Int => ("i64".into(), "int64_t".into()),
                Type::UInt => ("u64".into(), "uint64_t".into()),
                Type::Bool => ("u8".into(), "uint8_t".into()),
                Type::Named(name) => {
                    let r = records
                        .iter()
                        .find(|r| r.name == *name)
                        .ok_or_else(|| unavailable("unknown record"))?;
                    (rust_type(t), format!("struct {}", r.tag))
                }
                _ => return Err(unavailable("non-ABI parameter")),
            };
            writeln!(rust, "    arg{i}: {wire},").unwrap();
            write!(header, "{c} arg{i}").unwrap();
            parameters.push(c);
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
        } else if word && f.ret == Type::Int {
            rust.push_str("        Ok(u64::from_ne_bytes(value.to_ne_bytes()))\n");
        } else {
            rust.push_str("        Ok(value)\n");
        }
        rust.push_str("    })\n}\n");
        exports.push(Export {
            symbol,
            parameters,
            success_value: match f.ret {
                Type::Bool => "bool01",
                Type::UInt => "uint64_t",
                Type::Int if word => "int64_twos_complement",
                _ => "int64_t",
            },
        });
    }
    if aliases.is_some_and(|aliases| exports.len() != aliases.len()) {
        return Err("C ABI provider export inventory disagrees with checked interface".into());
    }
    header.push_str("#ifdef __cplusplus\n}\n#endif\n#endif\n");
    Ok(CAbi {
        rust,
        header,
        stem,
        prefix,
        word,
        exports,
        records,
    })
}

fn encoded(prefix: &str, name: &str) -> String {
    let mut out = prefix.to_string();
    for b in name.bytes() {
        write!(out, "{b:02x}").unwrap();
    }
    out
}

fn rust_type(t: &Type) -> String {
    match t {
        Type::Int => "i64".into(),
        Type::UInt => "u64".into(),
        Type::Bool => "bool".into(),
        Type::Named(name) => encoded("DurRecord", name),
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
        Expr::UInt(n) => write!(out, "({n}u64)").unwrap(),
        Expr::Bool(b) => write!(out, "{b}").unwrap(),
        Expr::Name(name, _) => out.push_str(&encoded("dur_bind_", name)),
        Expr::Field(base, field, _) => {
            out.push('(');
            emit_expr(out, base)?;
            write!(out, ").dur_{field}").unwrap();
        }
        Expr::Unary(op, inner) => {
            out.push('(');
            if matches!(op, Unary::Not | Unary::BitNot) {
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
            if matches!(op, Binary::Shl | Binary::Shr) {
                out.push_str(if *op == Binary::Shl {
                    "dur_shl("
                } else {
                    "dur_shr("
                });
                emit_expr(out, a)?;
                out.push_str(", ");
                emit_expr(out, b)?;
                out.push_str(")?");
            } else if let Some(method) = arithmetic(op) {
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
                    Binary::BitAnd => " & ",
                    Binary::BitXor => " ^ ",
                    Binary::BitOr => " | ",
                    Binary::And => " && ",
                    Binary::Or => " || ",
                    _ => return Err(unavailable("unknown binary operators")),
                });
                emit_expr(out, b)?;
            }
            out.push(')');
        }
        Expr::Call(name, args, _) => {
            if let Some(operation) = builtins::Wrapping::for_name(name) {
                write!(out, "{}(", operation.target()).unwrap();
                for (i, arg) in args.iter().enumerate() {
                    if i != 0 {
                        out.push_str(", ");
                    }
                    emit_expr(out, arg)?;
                }
                out.push(')');
                return Ok(());
            }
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
                ..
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
                    AssignOp::BitAnd
                    | AssignOp::BitXor
                    | AssignOp::BitOr
                    | AssignOp::Shl
                    | AssignOp::Shr => {
                        let shift = match op {
                            AssignOp::Shl => Some("dur_shl"),
                            AssignOp::Shr => Some("dur_shr"),
                            _ => None,
                        };
                        if let Some(helper) = shift {
                            write!(out, "{helper}({dst}, ").unwrap();
                        } else {
                            let symbol = match op {
                                AssignOp::BitAnd => "&",
                                AssignOp::BitXor => "^",
                                AssignOp::BitOr => "|",
                                _ => unreachable!(),
                            };
                            write!(out, "{dst} {symbol} ").unwrap();
                        }
                        emit_expr(out, value)?;
                        if shift.is_some() {
                            out.push_str(")?");
                        }
                        out.push_str(";\n");
                        continue;
                    }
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
            Stmt::Return(e, _) => {
                out.push_str("return Ok(");
                emit_expr(out, e)?;
                out.push_str(");\n");
            }
            Stmt::If { cond, yes, no, .. } => {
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
            Stmt::While { cond, body, .. } => {
                out.push_str("while { dur_tick(fuel)?; ");
                emit_expr(out, cond)?;
                out.push_str(" } {\n");
                emit_block(out, body, d + 1)?;
                writeln!(out, "{prefix}}}").unwrap();
            }
            Stmt::Loop(body) => {
                out.push_str("loop {\n");
                writeln!(out, "{prefix}    dur_tick(fuel)?;").unwrap();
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

const SHIFT_WRAPPERS: &str = r#"
fn dur_shl(value: i64, count: i64) -> Result<i64, i64> {
    let count = dur_shift_count(count).ok_or(DUR_ARITHMETIC)?;
    dur_checked_shl(value, count).ok_or(DUR_ARITHMETIC)
}
fn dur_shr(value: i64, count: i64) -> Result<i64, i64> {
    let count = dur_shift_count(count).ok_or(DUR_ARITHMETIC)?;
    Ok(value.wrapping_shr(count))
}
"#;

const WORD_SHIFT_WRAPPERS: &str = r#"
trait DurShift: Sized {
    fn dur_left(self, count: Self) -> Result<Self, i64>;
    fn dur_right(self, count: Self) -> Result<Self, i64>;
}
impl DurShift for i64 {
    fn dur_left(self, count: Self) -> Result<Self, i64> {
        let count = dur_shift_count(count).ok_or(DUR_ARITHMETIC)?;
        dur_checked_shl(self, count).ok_or(DUR_ARITHMETIC)
    }
    fn dur_right(self, count: Self) -> Result<Self, i64> {
        let count = dur_shift_count(count).ok_or(DUR_ARITHMETIC)?;
        Ok(self.wrapping_shr(count))
    }
}
impl DurShift for u64 {
    fn dur_left(self, count: Self) -> Result<Self, i64> {
        if count >= 64 { return Err(DUR_ARITHMETIC); }
        let count = count as u32;
        let result = self << count;
        if result >> count == self { Ok(result) } else { Err(DUR_ARITHMETIC) }
    }
    fn dur_right(self, count: Self) -> Result<Self, i64> {
        if count >= 64 { return Err(DUR_ARITHMETIC); }
        Ok(self >> (count as u32))
    }
}
fn dur_shl<T: DurShift>(value: T, count: T) -> Result<T, i64> { value.dur_left(count) }
fn dur_shr<T: DurShift>(value: T, count: T) -> Result<T, i64> { value.dur_right(count) }
"#;

const WORD_C_SIGNED_HELPER: &str = r#"
static inline int64_t dur_word_abi_v1_signed_value(uint64_t value) {
    if (value <= (uint64_t)INT64_MAX) { return (int64_t)value; }
    return -INT64_C(1) - (int64_t)(UINT64_MAX - value);
}
"#;

const RUNTIME: &str = r#"#![deny(unsafe_code)]
#![allow(dead_code, unused_parens, unused_mut, unused_variables, unreachable_code)]
#[repr(C)]
pub struct DurResult { value: i64, status: i64 }
fn dur_tick(fuel: &mut u64) -> Result<(), i64> {
    *fuel = fuel.checked_sub(1).ok_or(DUR_FUEL)?;
    Ok(())
}
"#;

const HOSTED_BOUNDARY_BODY: &str = r#"{
    match std::panic::catch_unwind(f) {
        Ok(Ok(value)) => DurResult { value, status: DUR_OK },
        Ok(Err(status)) => DurResult { value: DUR_FAILURE_VALUE, status },
        // A panic payload destructor can itself panic; do not let it run across
        // a C boundary. This path is not a DUR trap and should never be needed.
        Err(payload) => {
            std::mem::forget(payload);
            DurResult { value: DUR_FAILURE_VALUE, status: DUR_INTERNAL }
        }
    }
}
"#;

const FREESTANDING_BOUNDARY: &str = r#"fn dur_boundary(f: impl FnOnce() -> Result<i64, i64>) -> DurResult {
    match f() {
        Ok(value) => DurResult { value, status: DUR_OK },
        Err(status) => DurResult { value: DUR_FAILURE_VALUE, status },
    }
}
"#;
