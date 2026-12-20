//! Translate an already-checked DUR Next program to stable, safe Rust.
use super::{ast::*, builtins};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

// Only compiler-owned, disjoint namespaces enter Rust syntax. Encode bytes
// injectively, including Unicode; never interpolate untrusted identifiers raw.
fn identifier(prefix: &str, name: &str) -> String {
    let mut result = String::with_capacity(prefix.len() + name.len() * 2);
    result.push_str(prefix);
    for byte in name.bytes() {
        write!(result, "{byte:02x}").expect("writing to String cannot fail");
    }
    result
}

fn local(name: &str) -> String {
    identifier("dur_v_", name)
}
pub(super) fn function(name: &str) -> String {
    identifier("dur_fn_", name)
}
pub(super) fn record(name: &str) -> String {
    identifier("dur_ty_", name)
}
fn type_parameter(name: &str) -> String {
    identifier("dur_param_", name)
}
fn marker_trait(name: &str) -> String {
    identifier("dur_trait_", name)
}
fn dispatch_method(name: &str) -> String {
    identifier("dur_dispatch_", name)
}
fn associated_name(name: &str) -> String {
    identifier("DurAssoc_", name)
}
pub(super) fn field(name: &str) -> String {
    identifier("dur_field_", name)
}

fn variant(name: &str) -> String {
    identifier("dur_variant_", name)
}

fn standard_path(name: &str) -> Option<&'static str> {
    match name {
        "Option" => Some("::std::option::Option"),
        "Result" => Some("::std::result::Result"),
        _ => None,
    }
}

fn standard_tag(name: &str, tag: &str) -> &'static str {
    match (name, tag) {
        ("Option", "None") => "None",
        ("Option", "Some") => "Some",
        ("Result", "Ok") => "Ok",
        ("Result", "Err") => "Err",
        _ => unreachable!("checked standard enum variant"),
    }
}

#[derive(Default)]
struct Features {
    ownership: bool,
    scalar_ref: bool,
    record_loans: BTreeMap<String, bool>,
    // Per-function setting, replaced before emitting each body.
    exclusive_return_origin: Option<bool>,
    return_projection: Vec<String>,
}

// Generated name cannot overlap with a DUR parameter or a shadowing local.
const BORROW_ORIGIN_BINDING: &str = "dur_borrow_origin";

// This exact line cannot be injected into emitted source by a literal or
// identifier: strings escape newlines and names are hex-encoded.
const OWNERSHIP_MARKER: &str = "\n// DUR: native ownership\n";
const OWNERSHIP_PATH: &str = "dur_host::ownership::";

fn ty(value: &Type, type_params: &[String], features: &mut Features) -> String {
    match value {
        Type::Auto(_) => unreachable!("checked auto local must be materialized before emission"),
        Type::Int => "i64".into(),
        Type::UInt => "u64".into(),
        Type::Narrow(kind) => kind.rust_type().into(),
        Type::Wide(kind) => kind.rust_type().into(),
        Type::Uint256 => "dur_host::numeric::U256".into(),
        Type::OwnBytes | Type::RefBytes | Type::MutRefBytes => {
            features.ownership = true;
            let reference = match value {
                Type::RefBytes => "&",
                Type::MutRefBytes => "&mut ",
                _ => "",
            };
            format!("{reference}{OWNERSHIP_PATH}OwnBytes")
        }
        Type::ScalarRef(scalar, exclusive) => {
            features.scalar_ref = true;
            let pointee = ty(&scalar.value_type(), type_params, features);
            format!("&{}{pointee}", if *exclusive { "mut " } else { "" })
        }
        Type::RecordRef(name, exclusive) => {
            *features.record_loans.entry(name.clone()).or_default() |= exclusive;
            format!("&{}{}", if *exclusive { "mut " } else { "" }, record(name))
        }
        Type::Float => "f64".into(),
        Type::Float32 => "f32".into(),
        Type::IntVec => "dur_host::collections::IntVec".into(),
        Type::IntMap => "dur_host::collections::IntMap".into(),
        Type::Vector(kind) => format!("dur_host::collections::ScalarVec<{}>", kind.rust_type()),
        Type::Bool => "bool".into(),
        Type::Char => "char".into(),
        Type::Void => "()".into(),
        Type::Never => "!".into(),
        Type::CastError => "DurCastError".into(),
        Type::StorageReadCap => "dur_host::cap_io::StorageReadCap".into(),
        Type::LoopbackTcpCap => "dur_host::cap_io::LoopbackTcpCap".into(),
        Type::Bytes => "dur_host::Bytes".into(),
        Type::Text => "dur_host::Text".into(),
        Type::Json => "dur_host::Json".into(),
        Type::IntResult => "dur_host::results::IntResult".into(),
        Type::BytesResult => "dur_host::results::BytesResult".into(),
        Type::Param(name) => type_parameter(name),
        // Parsed annotations retain Named; the checker resolves these names
        // in function scope. Globals (including record fields) use [].
        Type::Named(name) if type_params.contains(name) => type_parameter(name),
        Type::Named(name) => record(name),
        Type::Option(item) => format!("::std::option::Option<{}>", ty(item, type_params, features)),
        Type::Result(ok, err) => format!(
            "::std::result::Result<{}, {}>",
            ty(ok, type_params, features),
            ty(err, type_params, features)
        ),
        Type::Tuple(items) => {
            let entries = items.iter().map(|item|ty(item,type_params,features)).collect::<Vec<_>>().join(", ");
            format!("({entries},)")
        }
        Type::Array(inner, len) => format!("[{}; {len}]", ty(inner, type_params, features)),
    }
}

fn emit_field_path(out: &mut String, root: &str, path: &[String]) {
    out.push_str(&local(root));
    for member in path {
        write!(out, ".{}", field(member)).unwrap();
    }
}

fn expr(out: &mut String, value: &Expr, type_params: &[String], features: &mut Features) {
    match value {
        Expr::Int(i64::MIN) => out.push_str("i64::MIN"),
        Expr::Int(n) => write!(out, "({n}i64)").unwrap(),
        // Embed the binary64 representation decided by the front end, not
        // source text or a new decimal spelling. This preserves signed zero
        // and subnormals, and never permits a non-finite value into DUR.
        Expr::UInt(value) => write!(out, "{value}u64").unwrap(),
        Expr::Narrow(kind, value) => write!(out, "{value}{}", kind.rust_type()).unwrap(),
        Expr::Wide(kind, bits) => out.push_str(&kind.format_value(*bits)),
        Expr::Uint256(hi, lo) => write!(out, "dur_host::numeric::U256::from_words({hi}u128, {lo}u128)").unwrap(),
        Expr::Float32(value) if value.is_finite() => {
            write!(out, "f32::from_bits(0x{:08x}u32)", value.to_bits()).unwrap();
        }
        Expr::Float32(_) => out.push_str("dur_trap(\"non-finite float32 literal\")"),
        Expr::Float(value) if value.is_finite() => {
            write!(out, "f64::from_bits(0x{:016x}u64)", value.to_bits()).unwrap()
        }
        Expr::Float(_) => out.push_str("dur_trap(\"non-finite float literal\")"),
        Expr::Bool(b) => write!(out, "{b}").unwrap(),
        Expr::Unit => out.push_str("()"),
        Expr::Char(scalar) => write!(out, "{scalar:?}").unwrap(),
        Expr::CastError => out.push_str("DurCastError::OutOfRange"),
        Expr::Cast(target, operand) => {
            write!(out, "dur_cast::<{}, _>(", ty(target, type_params, features)).unwrap();
            expr(out, operand, type_params, features);
            out.push(')');
        }
        Expr::CodePoint(item) => {
            out.push_str("i64::from(u32::from(");
            expr(out, item, type_params, features);
            out.push_str("))");
        }
        Expr::Text(s) => write!(out, "dur_host::text_literal({s:?})").unwrap(),
        Expr::Name(name, _) => out.push_str(&local(name)),
        Expr::Move(name, _) => {
            features.ownership = true;
            // Keep explicit transfer by value even under a match pattern
            // that does not read a payload (including a currently empty tag).
            write!(out, "{{ let dur_moved = {}; dur_moved }}", local(name)).unwrap();
        }
        Expr::MoveField { root, path, .. } => {
            features.ownership = true;
            out.push_str("{ let dur_moved = ");
            emit_field_path(out, root, path);
            out.push_str("; dur_moved }");
        }
        Expr::Borrow(name, _) => {
            write!(out, "({}.dur_reborrow_shared())", local(name)).unwrap();
        }
        Expr::BorrowMut(name, _) => {
            write!(out, "({}.dur_reborrow_mut())", local(name)).unwrap();
        }
        Expr::BorrowField {
            root,
            path,
            exclusive,
            ..
        } => {
            out.push_str(if *exclusive { "(&mut " } else { "(&" });
            emit_field_path(out, root, path);
            out.push(')');
        }
        Expr::Deref(name, _) => {
            write!(out, "(*{})", local(name)).unwrap();
        }
        Expr::Try(operand) => {
            out.push_str("((");
            expr(out, operand, type_params, features);
            out.push_str(")?)");
        }
        Expr::Unary(Unary::Neg, inner) => {
            out.push_str("dur_neg(");
            expr(out, inner, type_params, features);
            out.push(')');
        }
        Expr::Unary(Unary::Not | Unary::BitNot, inner) => {
            out.push_str("(!(");
            expr(out, inner, type_params, features);
            out.push_str("))");
        }
        Expr::Binary(operator, lhs, rhs) => {
            let lower = match operator {
                Binary::Add => Ok("dur_add"),
                Binary::Sub => Ok("dur_sub"),
                Binary::Mul => Ok("dur_mul"),
                Binary::Div => Ok("dur_div"),
                Binary::Rem => Ok("dur_rem"),
                Binary::Shl => Ok("dur_shl"),
                Binary::Shr => Ok("dur_shr"),
                Binary::BitAnd => Err("&"),
                Binary::BitXor => Err("^"),
                Binary::BitOr => Err("|"),
                Binary::Eq => Err("=="),
                Binary::Ne => Err("!="),
                Binary::Lt => Err("<"),
                Binary::Le => Err("<="),
                Binary::Gt => Err(">"),
                Binary::Ge => Err(">="),
                Binary::And => Err("&&"),
                Binary::Or => Err("||"),
            };
            match lower {
                Ok(call) => {
                    write!(out, "{call}(").unwrap();
                    expr(out, lhs, type_params, features);
                    out.push_str(", ");
                    expr(out, rhs, type_params, features);
                    out.push(')');
                }
                Err(infix) => {
                    out.push('(');
                    expr(out, lhs, type_params, features);
                    write!(out, " {infix} ").unwrap();
                    expr(out, rhs, type_params, features);
                    out.push(')');
                }
            }
        }
        Expr::Call(name, args, _) => {
            let target =
                if let Some((callee, signature)) = super::associated::explicit_call_parts(name) {
                    let types: Vec<_> = signature
                        .split(',')
                        .map(|tag| {
                            let scalar = super::associated::explicit_scalar(tag)
                                .expect("checked explicit generic scalar");
                            ty(&scalar, &[], features)
                        })
                        .collect();
                    format!("{}::<{}>", function(callee), types.join(", "))
                } else if let Some((owner, method)) = inferred_method(name) {
                    format!(
                        "<_ as {}>::{}",
                        marker_trait(owner),
                        dispatch_method(method)
                    )
                } else {
                    builtins::resolve(name).map_or_else(|| function(name), |b| b.rust.into())
                };
            features.ownership |= target.starts_with(OWNERSHIP_PATH);
            write!(out, "{target}(").unwrap();
            for (i, arg) in args.iter().enumerate() {
                if i != 0 {
                    out.push_str(", ");
                }
                expr(out, arg, type_params, features);
            }
            out.push(')');
        }
        Expr::Variant(ty, tag, arguments) => {
            write!(out, "{}::{}", record(ty), variant(tag)).unwrap();
            if !arguments.is_empty() {
                out.push('(');
                for arg in arguments {
                    expr(out, arg, type_params, features);
                    out.push_str(", ");
                }
                out.push(')');
            }
        }
        Expr::StdVariant(kind, tag, arguments) => {
            let name = match kind {
                Type::Option(item) => {
                    write!(
                        out,
                        "::std::option::Option::<{}>",
                        ty(item, type_params, features)
                    )
                    .unwrap();
                    "Option"
                }
                Type::Result(ok, err) => {
                    write!(
                        out,
                        "::std::result::Result::<{}, {}>",
                        ty(ok, type_params, features),
                        ty(err, type_params, features)
                    )
                    .unwrap();
                    "Result"
                }
                _ => unreachable!("checked standard enum type"),
            };
            write!(out, "::{}", standard_tag(name, tag)).unwrap();
            if let Some(argument) = arguments.first() {
                out.push('(');
                expr(out, argument, type_params, features);
                out.push(')');
            }
        }
        Expr::Record(name, entries) => {
            // Temporary values enforce source order independently of field order.
            // Every literal creates a new scope; these names cannot match a local.
            out.push_str("({ ");
            for (i, (_, value)) in entries.iter().enumerate() {
                write!(out, "let dur_init_{i} = ").unwrap();
                expr(out, value, type_params, features);
                out.push_str("; ");
            }
            write!(out, "{} {{ ", record(name)).unwrap();
            for (i, (name, _)) in entries.iter().enumerate() {
                write!(out, "{}: dur_init_{i}, ", field(name)).unwrap();
            }
            out.push_str("} })");
        }
        Expr::VectorNew(kind) => write!(out, "dur_host::collections::vector_new::<{}>()", kind.rust_type()).unwrap(),
        Expr::VectorOp(op, args) => {
            write!(out, "dur_host::collections::{}(", op.name()).unwrap();
            for (i, arg) in args.iter().enumerate() {
                if i != 0 {out.push_str(", ");}
                expr(out, arg, type_params, features);
            }
            out.push(')');
        }
        Expr::Tuple(items) => {
            out.push('(');
            for item in items { expr(out, item, type_params, features); out.push_str(", "); }
            out.push(')');
        }
        Expr::TupleIndex(value,index) => {
            out.push('(');
            expr(out, value, type_params, features);
            write!(out, ").{index}").unwrap();
        }
        Expr::Array(entries) => {
            out.push('[');
            for item in entries {
                expr(out, item, type_params, features);
                out.push_str(", ");
            }
            out.push(']');
        }
        Expr::ArrayLen(array) => {
            out.push_str("dur_array_len(");
            expr(out, array, type_params, features);
            out.push(')');
        }
        Expr::Index(array, index) | Expr::ArrayGet(array, index) => {
            // Rust evaluates these operands left-to-right; the array is copied
            // before evaluating its index, never held as a mutable borrow.
            out.push_str(if matches!(value, Expr::ArrayGet(..)) {
                "dur_array_get("
            } else {
                "dur_index("
            });
            expr(out, array, type_params, features);
            out.push_str(", ");
            expr(out, index, type_params, features);
            out.push(')');
        }
        Expr::Field(base, name, _) => {
            out.push('(');
            expr(out, base, type_params, features);
            write!(out, ").{}", field(name)).unwrap();
        }
    }
}

fn assignment_helper(op: &AssignOp) -> Option<&'static str> {
    match op {
        AssignOp::Set => None,
        AssignOp::Add => Some("dur_add"),
        AssignOp::Sub => Some("dur_sub"),
        AssignOp::Mul => Some("dur_mul"),
        AssignOp::Div => Some("dur_div"),
        AssignOp::Rem => Some("dur_rem"),
        AssignOp::BitAnd => Some("dur_bit_and"),
        AssignOp::BitXor => Some("dur_bit_xor"),
        AssignOp::BitOr => Some("dur_bit_or"),
        AssignOp::Shl => Some("dur_shl"),
        AssignOp::Shr => Some("dur_shr"),
    }
}

fn stmt(
    out: &mut String,
    statement: &Stmt,
    depth: usize,
    type_params: &[String],
    features: &mut Features,
) {
    for _ in 0..depth {
        out.push_str("    ");
    }
    out.push_str("dur_tick();\n");
    for _ in 0..depth {
        out.push_str("    ");
    }
    match statement {
        Stmt::Let {
            mutable,
            ty: kind,
            name,
            value,
            ..
        } => {
            write!(
                out,
                "let {}{}: {} = ",
                if *mutable { "mut " } else { "" },
                local(name),
                ty(kind, type_params, features)
            )
            .unwrap();
            if let (Type::RecordRef(_, true), Expr::Name(parent, _)) = (kind, value) {
                // A named exclusive alias is a reborrow, not a transfer
                // of the Rust &mut binding. The parent can be used again
                // after this child loan's last use.
                write!(out, "&mut *{}", local(parent)).unwrap();
            } else {
                expr(out, value, type_params, features);
            }
            out.push_str(";\n");
        }
        Stmt::UninitOwner { name, .. } => {
            let item = ty(&Type::OwnBytes, type_params, features);
            writeln!(out, "let mut {}: {item};", local(name)).unwrap();
        }
        Stmt::Assign {
            name, op, value, ..
        } => {
            let dst = local(name);
            write!(out, "{dst} = ").unwrap();
            let call = assignment_helper(op);
            if let Some(call) = call {
                write!(out, "{call}({dst}, ").unwrap();
            }
            expr(out, value, type_params, features);
            if call.is_some() {
                out.push(')');
            }
            out.push_str(";\n");
        }
        Stmt::AssignField {
            root,
            path,
            op,
            value,
            ..
        } => {
            emit_field_path(out, root, path);
            out.push_str(" = ");
            let call = assignment_helper(op);
            if let Some(call) = call {
                write!(out, "{call}(").unwrap();
                // The old numeric value is copied before the RHS; no
                // borrow of the destination crosses RHS evaluation.
                emit_field_path(out, root, path);
                out.push_str(", ");
            }
            expr(out, value, type_params, features);
            if call.is_some() {
                out.push(')');
            }
            out.push_str(";\n");
        }
        Stmt::AssignDeref { name, value, .. } => {
            out.push_str("{ let dur_deref_value = ");
            expr(out, value, type_params, features);
            writeln!(out, "; *{} = dur_deref_value; }}", local(name)).unwrap();
        }
        Stmt::AssignIndex {
            name,
            path,
            index,
            op,
            value,
            ..
        } => {
            let mut dst = String::new();
            emit_field_path(&mut dst, name, path);
            out.push_str("{ let dur_idx_value = ");
            expr(out, index, type_params, features);
            write!(out, "; let dur_idx_slot = dur_offset(dur_idx_value, {dst}.len()); let dur_idx_result = ").unwrap();
            let call = assignment_helper(op);
            if let Some(call) = call {
                // Capture the old element before evaluating the RHS, but do
                // not hold a mutable borrow while RHS may read this array.
                write!(out, "{call}(dur_slot_value(&{dst}, dur_idx_slot), ").unwrap();
            }
            expr(out, value, type_params, features);
            if call.is_some() {
                out.push(')');
            }
            writeln!(
                out,
                "; dur_slot_set(&mut {dst}, dur_idx_slot, dur_idx_result); }}"
            )
            .unwrap();
        }
        Stmt::Drop(value) => {
            out.push_str("::core::mem::drop(");
            expr(out, value, type_params, features);
            out.push_str(");\n");
        }
        Stmt::CallStatement(call) => {
            expr(out, call, type_params, features);
            out.push_str(";\n");
        }
        Stmt::Return(value, _) => {
            if let Some(exclusive) = features.exclusive_return_origin {
                // The checker proves the exact input place, including the
                // path for a projected result. Evaluate the
                // source expression once (including any call, effect or
                // trap), then end its temporary reborrow before the Rust
                // return. This avoids forcing a conditional/loop reborrow
                // to live for the complete input lifetime in Rust.
                out.push_str("let _ = ");
                expr(out, value, type_params, features);
                if features.return_projection.is_empty() {
                    let access = if exclusive { "" } else { "&*" };
                    writeln!(out, "; return {access}{BORROW_ORIGIN_BINDING};").unwrap();
                } else {
                    let access = if exclusive { "&mut " } else { "&" };
                    write!(out, "; return {access}{BORROW_ORIGIN_BINDING}").unwrap();
                    for component in &features.return_projection {
                        write!(out, ".{}", field(component)).unwrap();
                    }
                    out.push_str(";\n");
                }
            } else {
                out.push_str("return ");
                expr(out, value, type_params, features);
                out.push_str(";\n");
            }
        }
        Stmt::If { cond, yes, no, .. } => {
            out.push_str("if ");
            expr(out, cond, type_params, features);
            out.push(' ');
            block(out, yes, depth, type_params, features);
            if !no.is_empty() {
                out.push_str(" else ");
                block(out, no, depth, type_params, features);
            }
            out.push('\n');
        }
        Stmt::Match { value, arms } => {
            out.push_str("match ");
            // Parentheses also disambiguate constructors or block expressions.
            out.push('(');
            expr(out, value, type_params, features);
            out.push_str(
                ") {
",
            );
            for arm in arms {
                for _ in 0..depth + 1 {
                    out.push_str("    ");
                }
                if arm.wildcard() {
                    out.push('_');
                } else if let Some(path) = standard_path(&arm.enum_name) {
                    write!(
                        out,
                        "{path}::{}",
                        standard_tag(&arm.enum_name, &arm.variant)
                    )
                    .unwrap();
                } else {
                    write!(out, "{}::{}", record(&arm.enum_name), variant(&arm.variant)).unwrap();
                }
                if !arm.bindings.is_empty() {
                    out.push('(');
                    for binding in &arm.bindings {
                        if binding == "_" { out.push_str("_, "); }
                        else { write!(out, "{}, ", local(binding)).unwrap(); }
                    }
                    out.push(')');
                }
                out.push_str(" => ");
                block(out, &arm.body, depth + 1, type_params, features);
                out.push_str(
                    ",
",
                );
            }
            for _ in 0..depth {
                out.push_str("    ");
            }
            out.push_str(
                "}
",
            );
        }
        Stmt::While { cond, body, .. } => {
            out.push_str("while { dur_tick(); ");
            expr(out, cond, type_params, features);
            out.push_str(" } ");
            block(out, body, depth, type_params, features);
            out.push('\n');
        }
        Stmt::Loop(body) => {
            out.push_str("loop {\n");
            let inner = "    ".repeat(depth + 1);
            writeln!(out, "{inner}dur_tick();").unwrap();
            for statement in body {
                stmt(out, statement, depth + 1, type_params, features);
            }
            writeln!(out, "{}}}", "    ".repeat(depth)).unwrap();
        }
        Stmt::Block(body) => {
            block(out, body, depth, type_params, features);
            out.push('\n');
        }
        Stmt::Break => out.push_str("break;\n"),
        Stmt::Continue => out.push_str("continue;\n"),
    }
}

fn block(
    out: &mut String,
    body: &[Stmt],
    depth: usize,
    type_params: &[String],
    features: &mut Features,
) {
    out.push_str("{\n");
    for statement in body {
        stmt(out, statement, depth + 1, type_params, features);
    }
    for _ in 0..depth {
        out.push_str("    ");
    }
    out.push('}');
}

fn function_body(
    out: &mut String,
    body: &[Stmt],
    type_params: &[String],
    features: &mut Features,
    origin: Option<&(Type, String)>,
) {
    out.push_str("{\n    let _dur_depth = dur_enter();\n");
    if let Some((kind, name)) = origin {
        // The user-visible parameter binding supplies ordinary short-lived
        // reborrows. Its hidden input retains the original referent even
        // under lexical shadowing of the language-level parameter name.
        let access = if kind.exclusive_loan() { "&mut *" } else { "" };
        writeln!(
            out,
            "    let {} = {access}{BORROW_ORIGIN_BINDING};",
            local(name)
        )
        .unwrap();
    }
    for statement in body {
        stmt(out, statement, 1, type_params, features);
    }
    out.push('}');
}

pub(super) const PRELUDE: &str = r#"#![forbid(unsafe_code)]
// Give DUR users source diagnostics, not warnings about generated bindings.
#![allow(dead_code, non_camel_case_types, unused_parens, unused_variables, unused_mut, unused_assignments)]

std::thread_local! {
    static DUR_FUEL: std::cell::Cell<u64> = const { std::cell::Cell::new(1_000_000) };
    static DUR_DEPTH: std::cell::Cell<u16> = const { std::cell::Cell::new(0) };
}

#[cold]
fn dur_limit(message: &str) -> ! {
    eprintln!("DUR: execution limit: {message}");
    std::process::exit(1)
}

fn dur_tick() {
    DUR_FUEL.with(|fuel| match fuel.get().checked_sub(1) {
        Some(remaining) => fuel.set(remaining),
        None => dur_limit("statement and loop budget exhausted"),
    });
}

struct DurDepth;
impl Drop for DurDepth {
    fn drop(&mut self) { DUR_DEPTH.with(|depth| depth.set(depth.get() - 1)); }
}

fn dur_enter() -> DurDepth {
    dur_tick();
    DUR_DEPTH.with(|depth| {
        if depth.get() >= 128 { dur_limit("call depth exceeded"); }
        depth.set(depth.get() + 1);
    });
    DurDepth
}

#[cold]
fn dur_bad_index() -> ! {
    eprintln!("DUR: execution trap: index out of bounds");
    std::process::exit(1)
}

fn dur_offset(index: i64, len: usize) -> usize {
    match usize::try_from(index) {
        Ok(offset) if offset < len => offset,
        _ => dur_bad_index(),
    }
}

fn dur_slot_value<T: Copy, const N: usize>(array: &[T; N], offset: usize) -> T {
    array.get(offset).copied().unwrap_or_else(|| dur_bad_index())
}

fn dur_slot_set<T, const N: usize>(array: &mut [T; N], offset: usize, value: T) {
    match array.get_mut(offset) {
        Some(element) => *element = value,
        None => dur_bad_index(),
    }
}

fn dur_index<T: Copy, const N: usize>(array: [T; N], index: i64) -> T {
    dur_slot_value(&array, dur_offset(index, N))
}

fn dur_array_len<T: Copy, const N: usize>(_array: [T; N]) -> i64 {
    N as i64
}

fn dur_array_get<T: Copy, const N: usize>(array: [T; N], index: i64) -> Option<T> {
    let index = usize::try_from(index).ok()?;
    array.get(index).copied()
}

#[cold]
fn dur_trap(message: &str) -> ! {
    eprintln!("DUR: arithmetic trap: {message}");
    std::process::exit(1)
}

// The front end requires both operands to have the same type; the generic
// signature preserves that rule in Rust as well. Rust call operands are
// evaluated once, left to right, before any arithmetic or zero checks.
trait DurNumber: Copy {
    fn is_zero(self) -> bool;
    fn neg(self) -> Option<Self>;
    fn add(self, b: Self) -> Option<Self>;
    fn sub(self, b: Self) -> Option<Self>;
    fn mul(self, b: Self) -> Option<Self>;
    fn div(self, b: Self) -> Option<Self>;
    fn rem(self, b: Self) -> Option<Self>;
}

impl DurNumber for i64 {
    fn is_zero(self) -> bool { self == 0 }
    fn neg(self) -> Option<Self> { self.checked_neg() }
    fn add(self, b: Self) -> Option<Self> { self.checked_add(b) }
    fn sub(self, b: Self) -> Option<Self> { self.checked_sub(b) }
    fn mul(self, b: Self) -> Option<Self> { self.checked_mul(b) }
    fn div(self, b: Self) -> Option<Self> { self.checked_div(b) }
    fn rem(self, b: Self) -> Option<Self> { self.checked_rem(b) }
}

impl DurNumber for u64 {
    fn is_zero(self) -> bool { self == 0 }
    fn neg(self) -> Option<Self> { None } // front end and IR disallow unsigned negation
    fn add(self, b: Self) -> Option<Self> { self.checked_add(b) }
    fn sub(self, b: Self) -> Option<Self> { self.checked_sub(b) }
    fn mul(self, b: Self) -> Option<Self> { self.checked_mul(b) }
    fn div(self, b: Self) -> Option<Self> { self.checked_div(b) }
    fn rem(self, b: Self) -> Option<Self> { self.checked_rem(b) }
}

macro_rules! dur_narrow_number {
    ($($kind:ty),+) => { $(
        impl DurNumber for $kind {
            fn is_zero(self) -> bool { self == 0 }
            fn neg(self) -> Option<Self> { self.checked_neg() }
            fn add(self, b: Self) -> Option<Self> { self.checked_add(b) }
            fn sub(self, b: Self) -> Option<Self> { self.checked_sub(b) }
            fn mul(self, b: Self) -> Option<Self> { self.checked_mul(b) }
            fn div(self, b: Self) -> Option<Self> { self.checked_div(b) }
            fn rem(self, b: Self) -> Option<Self> { self.checked_rem(b) }
        }
    )+ };
}
dur_narrow_number!(i8,u8,i16,u16,i32,u32,i128,u128);

// All Float inputs are finite (literal and host ingress validated); underflow
// to signed zero is valid, as are subnormals. Non-finite results are traps.
fn dur_finite(value: f64) -> Option<f64> { value.is_finite().then_some(value) }

impl DurNumber for f64 {
    fn is_zero(self) -> bool { self == 0.0 } // includes negative zero
    fn neg(self) -> Option<Self> { dur_finite(-self) }
    fn add(self, b: Self) -> Option<Self> { dur_finite(self + b) }
    fn sub(self, b: Self) -> Option<Self> { dur_finite(self - b) }
    fn mul(self, b: Self) -> Option<Self> { dur_finite(self * b) }
    fn div(self, b: Self) -> Option<Self> { dur_finite(self / b) }
    fn rem(self, b: Self) -> Option<Self> { dur_finite(self % b) }
}

fn dur_finite32(value: f32) -> Option<f32> { value.is_finite().then_some(value) }
impl DurNumber for f32 {
    fn is_zero(self) -> bool { self == 0.0 }
    fn neg(self) -> Option<Self> { dur_finite32(-self) }
    fn add(self, b: Self) -> Option<Self> { dur_finite32(self + b) }
    fn sub(self, b: Self) -> Option<Self> { dur_finite32(self - b) }
    fn mul(self, b: Self) -> Option<Self> { dur_finite32(self * b) }
    fn div(self, b: Self) -> Option<Self> { dur_finite32(self / b) }
    fn rem(self, b: Self) -> Option<Self> { dur_finite32(self % b) }
}

fn dur_neg<T: DurNumber>(a: T) -> T { a.neg().unwrap_or_else(|| dur_trap("negation overflow")) }
fn dur_add<T: DurNumber>(a: T, b: T) -> T { a.add(b).unwrap_or_else(|| dur_trap("addition overflow")) }
fn dur_sub<T: DurNumber>(a: T, b: T) -> T { a.sub(b).unwrap_or_else(|| dur_trap("subtraction overflow")) }
fn dur_mul<T: DurNumber>(a: T, b: T) -> T { a.mul(b).unwrap_or_else(|| dur_trap("multiplication overflow")) }
fn dur_div<T: DurNumber>(a: T, b: T) -> T {
    if b.is_zero() { dur_trap("division by zero"); }
    a.div(b).unwrap_or_else(|| dur_trap("division overflow"))
}
fn dur_rem<T: DurNumber>(a: T, b: T) -> T {
    if b.is_zero() { dur_trap("remainder by zero"); }
    a.rem(b).unwrap_or_else(|| dur_trap("remainder overflow"))
}

"#;

// Identical core-only arithmetic is shared by native, C ABI and no-OS
// outputs. The C ABI maps each invalid outcome to its existing status.
pub(super) const CHECKED_SHIFT_CORE: &str = r#"
fn dur_bit_and<T: core::ops::BitAnd<Output=T>>(a: T, b: T) -> T { a & b }
fn dur_bit_xor<T: core::ops::BitXor<Output=T>>(a: T, b: T) -> T { a ^ b }
fn dur_bit_or<T: core::ops::BitOr<Output=T>>(a: T, b: T) -> T { a | b }
fn dur_shift_count(count: i64) -> Option<u32> {
    if (0..64).contains(&count) { Some(count as u32) } else { None }
}
fn dur_checked_shl(value: i64, count: u32) -> Option<i64> {
    let candidate = value.wrapping_shl(count);
    if candidate.wrapping_shr(count) == value { Some(candidate) } else { None }
}
"#;

pub(super) const EXECUTABLE_SHIFT_WRAPPERS: &str = r#"
trait DurShift: Copy {
    fn count(self) -> Option<u32>;
    fn left(self, count: u32) -> Option<Self>;
    fn right(self, count: u32) -> Self;
}
impl DurShift for i64 {
    fn count(self) -> Option<u32> { dur_shift_count(self) }
    fn left(self, count: u32) -> Option<Self> { dur_checked_shl(self, count) }
    fn right(self, count: u32) -> Self { self.wrapping_shr(count) }
}
impl DurShift for u64 {
    fn count(self) -> Option<u32> { (self < 64).then_some(self as u32) }
    fn left(self, count: u32) -> Option<Self> {
        let shifted = self.wrapping_shl(count);
        (shifted.wrapping_shr(count) == self).then_some(shifted)
    }
    fn right(self, count: u32) -> Self { self.wrapping_shr(count) }
}
macro_rules! dur_narrow_shift {
    ($($kind:ty),+) => { $(
        impl DurShift for $kind {
            fn count(self) -> Option<u32> {
                u32::try_from(self).ok().filter(|&count| count < <$kind>::BITS)
            }
            fn left(self, count: u32) -> Option<Self> {
                let candidate = self.wrapping_shl(count);
                (candidate.wrapping_shr(count) == self).then_some(candidate)
            }
            fn right(self, count: u32) -> Self { self.wrapping_shr(count) }
        }
    )+ };
}
dur_narrow_shift!(i8,u8,i16,u16,i32,u32,i128,u128);
fn dur_shl<T: DurShift>(value: T, count: T) -> T {
    let count = count.count().unwrap_or_else(|| dur_trap("shift count out of range"));
    value.left(count).unwrap_or_else(|| dur_trap("left shift overflow"))
}
fn dur_shr<T: DurShift>(value: T, count: T) -> T {
    let count = count.count().unwrap_or_else(|| dur_trap("shift count out of range"));
    value.right(count)
}
"#;

pub(super) const CAST_PRELUDE: &str = r#"
#[derive(Clone, Copy, PartialEq, Eq)]
enum DurCastError { OutOfRange }
trait DurCast<T> { fn dur_cast(self) -> Result<T, DurCastError>; }
fn dur_cast<T, S: DurCast<T>>(value: S) -> Result<T, DurCastError> { value.dur_cast() }

macro_rules! dur_int_casts {
    ($source:ty; $($target:ty),+) => { $(
        impl DurCast<$target> for $source {
            fn dur_cast(self) -> Result<$target, DurCastError> {
                <$target>::try_from(self).map_err(|_| DurCastError::OutOfRange)
            }
        }
    )+ };
}
dur_int_casts!(i8;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(u8;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(i16;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(u16;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(i32;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(u32;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(i64;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(u64;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(i128;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
dur_int_casts!(u128;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128);
impl DurCast<bool> for bool { fn dur_cast(self) -> Result<bool, DurCastError> { Ok(self) } }
impl DurCast<char> for char { fn dur_cast(self) -> Result<char, DurCastError> { Ok(self) } }
impl DurCast<f64> for f64 { fn dur_cast(self) -> Result<f64, DurCastError> {
    self.is_finite().then_some(self).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<f32> for f32 { fn dur_cast(self) -> Result<f32, DurCastError> {
    self.is_finite().then_some(self).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<f64> for f32 { fn dur_cast(self) -> Result<f64, DurCastError> {
    self.is_finite().then_some(f64::from(self)).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<f32> for f64 { fn dur_cast(self) -> Result<f32, DurCastError> {
    let candidate = self as f32;
    (candidate.is_finite() && f64::from(candidate).to_bits() == self.to_bits())
        .then_some(candidate).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<f32> for i64 { fn dur_cast(self) -> Result<f32, DurCastError> {
    let candidate = self as f32;
    (candidate as i128 == i128::from(self)).then_some(candidate).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<i64> for f32 { fn dur_cast(self) -> Result<i64, DurCastError> {
    <f64 as DurCast<i64>>::dur_cast(f64::from(self))
} }
impl DurCast<i64> for f64 { fn dur_cast(self) -> Result<i64, DurCastError> {
    const TWO63: f64 = 9_223_372_036_854_775_808.0;
    let truncated = self.trunc();
    if (-TWO63..TWO63).contains(&truncated) { Ok(truncated as i64) }
    else { Err(DurCastError::OutOfRange) }
} }
impl DurCast<f64> for i64 { fn dur_cast(self) -> Result<f64, DurCastError> {
    let candidate = self as f64;
    // Compare in i128 to avoid i64 saturation misclassifying i64::MAX.
    (candidate as i128 == i128::from(self)).then_some(candidate).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<u64> for f64 { fn dur_cast(self) -> Result<u64, DurCastError> {
    const TWO64: f64 = 18_446_744_073_709_551_616.0;
    let truncated = self.trunc();
    if (0.0..TWO64).contains(&truncated) { Ok(truncated as u64) }
    else { Err(DurCastError::OutOfRange) }
} }
impl DurCast<u64> for f32 { fn dur_cast(self) -> Result<u64, DurCastError> {
    <f64 as DurCast<u64>>::dur_cast(f64::from(self))
} }
impl DurCast<f64> for u64 { fn dur_cast(self) -> Result<f64, DurCastError> {
    let candidate = self as f64;
    (candidate as u128 == u128::from(self)).then_some(candidate).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<f32> for u64 { fn dur_cast(self) -> Result<f32, DurCastError> {
    let candidate = self as f32;
    (candidate as u128 == u128::from(self)).then_some(candidate).ok_or(DurCastError::OutOfRange)
} }
// First use the checked word conversion, then enforce the narrower bounds.
macro_rules! dur_narrow_float_casts {
    ($integer:ty, $word:ty; $($float:ty),+) => { $(
        impl DurCast<$integer> for $float {
            fn dur_cast(self) -> Result<$integer, DurCastError> {
                let whole = <Self as DurCast<$word>>::dur_cast(self)?;
                <$integer>::try_from(whole).map_err(|_| DurCastError::OutOfRange)
            }
        }
        impl DurCast<$float> for $integer {
            fn dur_cast(self) -> Result<$float, DurCastError> {
                <$word as DurCast<$float>>::dur_cast(<$word>::from(self))
            }
        }
    )+ };
}
dur_narrow_float_casts!(i8, i64; f32, f64);
dur_narrow_float_casts!(i16, i64; f32, f64);
dur_narrow_float_casts!(i32, i64; f32, f64);
dur_narrow_float_casts!(u8, u64; f32, f64);
dur_narrow_float_casts!(u16, u64; f32, f64);
dur_narrow_float_casts!(u32, u64; f32, f64);
// The exclusive upper limits are powers of two, not rounded MAX values.
const DUR_TWO127: f64 = (1u128 << 127) as f64;
const DUR_TWO128: f64 = 2.0 * DUR_TWO127;
macro_rules! dur_wide_float_casts {
    ($integer:ty, $min:expr, $excluded_max:expr; $($float:ty),+) => { $(
        impl DurCast<$integer> for $float {
            fn dur_cast(self) -> Result<$integer, DurCastError> {
                let whole = f64::from(self).trunc();
                if ($min..$excluded_max).contains(&whole) { Ok(whole as $integer) }
                else { Err(DurCastError::OutOfRange) }
            }
        }
        impl DurCast<$float> for $integer {
            fn dur_cast(self) -> Result<$float, DurCastError> {
                let candidate = self as $float;
                match <$float as DurCast<$integer>>::dur_cast(candidate) {
                    Ok(back) if back == self => Ok(candidate),
                    _ => Err(DurCastError::OutOfRange),
                }
            }
        }
    )+ };
}
dur_wide_float_casts!(i128, -DUR_TWO127, DUR_TWO127; f32, f64);
dur_wide_float_casts!(u128, 0.0, DUR_TWO128; f32, f64);
impl DurCast<char> for i64 { fn dur_cast(self) -> Result<char, DurCastError> {
    u32::try_from(self).ok().and_then(char::from_u32).ok_or(DurCastError::OutOfRange)
} }
impl DurCast<i64> for char { fn dur_cast(self) -> Result<i64, DurCastError> { Ok(i64::from(u32::from(self))) } }
impl DurCast<bool> for i64 { fn dur_cast(self) -> Result<bool, DurCastError> {
    match self { 0 => Ok(false), 1 => Ok(true), _ => Err(DurCastError::OutOfRange) }
} }
impl DurCast<i64> for bool { fn dur_cast(self) -> Result<i64, DurCastError> { Ok(i64::from(self)) } }
"#;

// The inherent OwnBytes methods remain independent. Autoderef selects the
// impl for the scalar pointee, whether the place is a value or a reference.
const SCALAR_BORROW: &str = r#"
trait DurScalarBorrow {
    fn dur_reborrow_shared(&self) -> &Self { self }
    fn dur_reborrow_mut(&mut self) -> &mut Self { self }
}
impl DurScalarBorrow for i64 {}
impl DurScalarBorrow for bool {}
impl DurScalarBorrow for u64 {}
impl DurScalarBorrow for char {}
impl DurScalarBorrow for f64 {}
impl DurScalarBorrow for i8 {}
impl DurScalarBorrow for u8 {}
impl DurScalarBorrow for i16 {}
impl DurScalarBorrow for u16 {}
impl DurScalarBorrow for i32 {}
impl DurScalarBorrow for u32 {}
impl DurScalarBorrow for i128 {}
impl DurScalarBorrow for u128 {}
impl DurScalarBorrow for f32 {}
"#;

fn signature_type(
    kind: &Type,
    type_params: &[String],
    features: &mut Features,
    origin: bool,
) -> String {
    let rust = ty(kind, type_params, features);
    if origin {
        // Tie the checked input and result to one lifetime without dropping
        // mutability. Unrelated references retain independent elision.
        let inner = rust
            .strip_prefix('&')
            .expect("checked reference in signature");
        format!("&'dur_origin {inner}")
    } else {
        rust
    }
}

// Type checking already proves finite acyclic layouts. Find all ancestors
// of a direct owner once, regardless of record declaration order.
fn affine_records(program: &Program) -> BTreeSet<&str> {
    let mut parents: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    let mut pending = Vec::new();
    let mut affine = BTreeSet::new();
    for def in &program.structs {
        let name = def.name.as_str();
        for (ty, _) in &def.fields {
            if ty
                .closed_value_layout(0)
                .is_some_and(|layout| layout.owns_bytes)
                && affine.insert(name)
            {
                pending.push(name);
            }
            if let Type::Named(child) = ty {
                parents.entry(child).or_default().push(name);
            }
        }
    }
    while let Some(child) = pending.pop() {
        for &parent in parents.get(child).into_iter().flatten() {
            if affine.insert(parent) {
                pending.push(parent);
            }
        }
    }
    affine
}

fn dispatch_type(owner: &str, value: &StaticType, features: &mut Features) -> String {
    match value {
        StaticType::Concrete(t) => ty(t, &[], features),
        StaticType::SelfType => "Self".into(),
        StaticType::SelfRef(exclusive) => if *exclusive { "&mut Self" } else { "&Self" }.into(),
        StaticType::Associated(t) => {
            format!("<Self as {}>::{}", marker_trait(owner), associated_name(t))
        }
    }
}

pub fn emit(program: &Program) -> Result<String, String> {
    let scalars = super::scalar_ir::compile_general(program)?;
    let mut out = PRELUDE.to_owned();
    out.push_str(CHECKED_SHIFT_CORE);
    out.push_str(EXECUTABLE_SHIFT_WRAPPERS);
    out.push_str(CAST_PRELUDE);
    let mut features = Features::default();
    let mut hierarchy = std::collections::BTreeMap::<_, Vec<_>>::new();
    for (child, parent) in &program.trait_parents {
        hierarchy
            .entry(child.as_str())
            .or_default()
            .push(marker_trait(parent));
    }
    let mut signatures = BTreeMap::<_, Vec<_>>::new();
    for sig in &program.static_methods {
        signatures
            .entry(sig.trait_name.as_str())
            .or_default()
            .push(sig);
    }
    let mut associations = BTreeMap::<_, Vec<_>>::new();
    for assoc in &program.associated_types {
        associations
            .entry(assoc.trait_name.as_str())
            .or_default()
            .push(&assoc.name);
    }
    for name in &program.traits {
        let owner = name.as_str();
        write!(out, "trait {}", marker_trait(name)).unwrap();
        if let Some(parents) = hierarchy.get(owner) {
            write!(out, ": {}", parents.join(" + ")).unwrap();
        }
        if !associations.contains_key(owner) && !signatures.contains_key(owner) {
            writeln!(out, " {{}}").unwrap();
            continue;
        }
        writeln!(out, " {{").unwrap();
        for member in associations.get(owner).into_iter().flatten() {
            writeln!(out, "type {};", associated_name(member)).unwrap();
        }
        for sig in signatures.get(owner).into_iter().flatten() {
            let params: Vec<_> = sig
                .params
                .iter()
                .enumerate()
                .map(|(i, (t, _))| format!("p{i}: {}", dispatch_type(owner, t, &mut features)))
                .collect();
            writeln!(
                out,
                "fn {}({}) -> {};",
                dispatch_method(&sig.method),
                params.join(", "),
                dispatch_type(owner, &sig.ret, &mut features)
            )
            .unwrap();
        }
        writeln!(out, "}}").unwrap();
    }
    for implementation in &program.impls {
        let owner = implementation.trait_name.as_str();
        write!(
            out,
            "impl {} for {}",
            marker_trait(owner),
            ty(&implementation.ty, &[], &mut features)
        )
        .unwrap();
        if implementation.associated_types.is_empty() && !signatures.contains_key(owner) {
            writeln!(out, " {{}}").unwrap();
            continue;
        }
        writeln!(out, " {{").unwrap();
        for (member, member_type) in &implementation.associated_types {
            writeln!(
                out,
                "type {} = {};",
                associated_name(member),
                ty(member_type, &[], &mut features)
            )
            .unwrap();
        }
        for sig in signatures.get(owner).into_iter().flatten() {
            let (ret, concrete) = sig.resolve(implementation)?;
            let target = method_symbol(owner, &implementation.ty, &sig.method)
                .ok_or("dispatch lowering requires a checked scalar impl")?;
            let args: Vec<_> = (0..concrete.len()).map(|i| format!("p{i}")).collect();
            let params: Vec<_> = concrete
                .iter()
                .zip(&args)
                .map(|(t, label)| format!("{label}: {}", ty(t, &[], &mut features)))
                .collect();
            writeln!(
                out,
                "fn {}({}) -> {} {{ {}({}) }}",
                dispatch_method(&sig.method),
                params.join(", "),
                ty(&ret, &[], &mut features),
                function(&target),
                args.join(", ")
            )
            .unwrap();
        }
        writeln!(out, "}}").unwrap();
    }
    let affine = affine_records(program);
    for def in &program.structs {
        if !affine.contains(def.name.as_str()) {
            out.push_str("#[derive(Clone, Copy)]\n");
        }
        writeln!(out, "struct {} {{", record(&def.name)).unwrap();
        for (kind, name) in &def.fields {
            writeln!(
                out,
                "    {}: {},",
                field(name),
                ty(kind, &[], &mut features)
            )
            .unwrap();
        }
        out.push_str("}\n\n");
    }
    for def in &program.enums {
        writeln!(
            out,
            "#[derive(Clone, Copy)]
enum {} {{",
            record(&def.name)
        )
        .unwrap();
        for (tag, payload) in &def.variants {
            write!(out, "    {}", variant(tag)).unwrap();
            if !payload.is_empty() {
                out.push('(');
                for field in payload {
                    write!(out, "{}, ", ty(field, &[], &mut features)).unwrap();
                }
                out.push(')');
            }
            out.push_str(
                ",
",
            );
        }
        out.push_str(
            "}

",
        );
    }
    for fun in &program.functions {
        if scalars.emit_function(&mut out, &fun.name) {
            continue;
        }
        let type_params = &fun.type_params;
        let borrow_origin = fun.return_borrow_parameter();
        write!(out, "fn {}", function(&fun.name)).unwrap();
        if borrow_origin.is_some() || !type_params.is_empty() {
            out.push('<');
            if borrow_origin.is_some() {
                out.push_str("'dur_origin");
            }
            for (i, name) in type_params.iter().enumerate() {
                if i != 0 || borrow_origin.is_some() {
                    out.push_str(", ");
                }
                // DUR bindings have value semantics, even when read twice.
                // No arithmetic, comparison, or other trait is implied.
                write!(out, "{}: Copy", type_parameter(name)).unwrap();
                for (param, bound) in &fun.type_bounds {
                    if param == name {
                        write!(out, " + {}", marker_trait(bound)).unwrap();
                        let mut equalities = fun
                            .bound_equalities
                            .iter()
                            .filter(|eq| &eq.parameter == name && &eq.trait_name == bound)
                            .peekable();
                        if equalities.peek().is_some() {
                            out.push('<');
                            for (i, eq) in equalities.enumerate() {
                                if i != 0 {
                                    out.push_str(", ");
                                }
                                write!(
                                    out,
                                    "{} = {}",
                                    associated_name(&eq.member),
                                    ty(&eq.ty, &[], &mut features)
                                )
                                .unwrap();
                            }
                            out.push('>');
                        }
                    }
                }
            }
            out.push('>');
        }
        out.push('(');
        for (i, (kind, name)) in fun.params.iter().enumerate() {
            if i != 0 {
                out.push_str(", ");
            }
            write!(
                out,
                "{}: {}",
                if borrow_origin == Some(i) {
                    BORROW_ORIGIN_BINDING.to_owned()
                } else {
                    local(name)
                },
                signature_type(kind, type_params, &mut features, borrow_origin == Some(i))
            )
            .unwrap();
        }
        write!(
            out,
            ") -> {} ",
            signature_type(
                &fun.ret,
                type_params,
                &mut features,
                borrow_origin.is_some()
            )
        )
        .unwrap();
        features.exclusive_return_origin = borrow_origin.map(|_| fun.ret.exclusive_loan());
        features.return_projection = fun
            .return_borrow_projection()
            .map_or_else(Vec::new, |path| {
                path.split('.').map(str::to_owned).collect()
            });
        function_body(
            &mut out,
            &fun.body,
            type_params,
            &mut features,
            borrow_origin.map(|i| &fun.params[i]),
        );
        out.push_str("\n\n");
    }
    writeln!(
        out,
        "fn main() {{ println!(\"{{}}\", {}()); }}",
        function("main")
    )
    .unwrap();
    // Collect only checked record types whose parameters or locals needed
    // spelling during this emission. Rust allows these impls after use.
    for (name, exclusive) in &features.record_loans {
        write!(
            out,
            "impl {} {{ fn dur_reborrow_shared(&self) -> &Self {{ self }}",
            record(name)
        )
        .unwrap();
        if *exclusive {
            out.push_str(" fn dur_reborrow_mut(&mut self) -> &mut Self { self }");
        }
        out.push_str(" }\n");
    }
    if features.scalar_ref {
        out.push_str(SCALAR_BORROW);
    }
    if features.ownership {
        out.push_str(OWNERSHIP_MARKER);
    }
    if features.ownership || out.contains("dur_host::") {
        out.push_str("\nmod dur_host {\n");
        out.push_str(include_str!("../../runtime/host/src/core.rs"));
        out.push_str("\npub mod cap_io {\n");
        out.push_str(include_str!("../../runtime/host/src/io.rs"));
        out.push_str("\n}\npub mod collections {\n");
        out.push_str(include_str!("../../runtime/host/src/collections.rs"));
        out.push_str("\n}\npub mod results {\n");
        out.push_str(include_str!("../../runtime/host/src/results.rs"));
        if features.ownership {
            out.push_str("\n}\npub mod ownership {\n");
            out.push_str(include_str!("../../runtime/host/src/ownership.rs"));
        }
        let numeric = out.contains("dur_host::numeric::");
        out.push_str("\n}\n}\n#[cfg(test)]\npub(crate) use dur_host::text_literal;\n");
        if numeric {
            out.push_str(U256_HOST);
            if features.scalar_ref {
                out.push_str("impl DurScalarBorrow for DurUint256 {}\n");
            }
        }
        if features.ownership {
            out.push_str("#[cfg(test)]\npub(crate) use dur_host::{make_bytes, read_bytes};\n");
        }
    }
    Ok(out)
}

const U256_HOST: &str = r#"
use dur_host::numeric::U256 as DurUint256;
impl DurNumber for DurUint256 {
    fn is_zero(self) -> bool { self == DurUint256::ZERO }
    fn neg(self) -> Option<Self> { self.checked_neg() }
    fn add(self, b: Self) -> Option<Self> { self.checked_add(b) }
    fn sub(self, b: Self) -> Option<Self> { self.checked_sub(b) }
    fn mul(self, b: Self) -> Option<Self> { self.checked_mul(b) }
    fn div(self, b: Self) -> Option<Self> { self.checked_div(b) }
    fn rem(self, b: Self) -> Option<Self> { self.checked_rem(b) }
}
impl DurShift for DurUint256 {
    fn count(self) -> Option<u32> { u32::try_from(self).ok().filter(|&count| count < 256) }
    fn left(self, count: u32) -> Option<Self> {
        let shifted = self.checked_shl(count)?;
        (shifted.checked_shr(count)? == self).then_some(shifted)
    }
    fn right(self, count: u32) -> Self {
        self.checked_shr(count).unwrap_or_else(|| dur_trap("shift count out of range"))
    }
}
dur_int_casts!(i8;DurUint256);
dur_int_casts!(u8;DurUint256);
dur_int_casts!(i16;DurUint256);
dur_int_casts!(u16;DurUint256);
dur_int_casts!(i32;DurUint256);
dur_int_casts!(u32;DurUint256);
dur_int_casts!(i64;DurUint256);
dur_int_casts!(u64;DurUint256);
dur_int_casts!(i128;DurUint256);
dur_int_casts!(u128;DurUint256);
dur_int_casts!(DurUint256;i8,u8,i16,u16,i32,u32,i64,u64,i128,u128,DurUint256);
// The upstream conversion saturates. Guard the mathematical domain first.
impl DurCast<DurUint256> for f64 { fn dur_cast(self) -> Result<DurUint256, DurCastError> {
    const TWO256: f64 = DUR_TWO128 * DUR_TWO128;
    let whole = self.trunc();
    if (0.0..TWO256).contains(&whole) { Ok(ethnum::AsU256::as_u256(whole)) }
    else { Err(DurCastError::OutOfRange) }
} }
impl DurCast<DurUint256> for f32 { fn dur_cast(self) -> Result<DurUint256, DurCastError> {
    <f64 as DurCast<DurUint256>>::dur_cast(f64::from(self))
} }
macro_rules! dur_u256_to_float {
    ($($float:ty),+) => { $(
        impl DurCast<$float> for DurUint256 {
            fn dur_cast(self) -> Result<$float, DurCastError> {
                let candidate = <$float>::from(self);
                match <$float as DurCast<DurUint256>>::dur_cast(candidate) {
                    Ok(back) if back == self => Ok(candidate),
                    _ => Err(DurCastError::OutOfRange),
                }
            }
        }
    )+ };
}
dur_u256_to_float!(f32, f64);
"#;
