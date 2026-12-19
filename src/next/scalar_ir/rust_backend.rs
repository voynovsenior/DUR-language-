//! Translate verified blocks to native Rust control flow. Compiler-generated
//! identifiers refer to numbered functions, locals, blocks and temporaries.
use super::{Binary, Exit, Graph, Id, Op, Signature, Ty, Unary, VerifiedFunction, VerifiedProgram};
use std::borrow::Cow;
use std::fmt::{Arguments, Write as _};

pub(super) fn emit(program: &VerifiedProgram) -> String {
    // Verified local initialization spans Rust match arms. Initializers do
    // not change DUR semantics; generated Rust cannot read them prematurely.
    let mut out = "#![allow(unused_assignments)]\n".to_owned();
    out.push_str(super::super::emit::PRELUDE);
    let names = (0..program.functions.len())
        .map(|id| format!("dur_ir_fn_{id}"))
        .collect::<Vec<_>>();
    for (id, function) in program.functions.iter().enumerate() {
        emit_function(&mut out, id, function, &program.signatures, &names);
    }
    let entry = &names[program.entry];
    writeln!(out, "fn main() {{ println!(\"{{}}\", {entry}()); }}").unwrap();
    out
}

fn ty(t: Ty) -> Cow<'static, str> {
    match t {
        Ty::Int => "i64".into(),
        Ty::Bool => "bool".into(),
        Ty::CheckedIndex(_) => "usize".into(),
        Ty::Float => "f64".into(),
        Ty::Array(atom, len) => format!("[{}; {len}]", ty(Ty::from_atom(atom))).into(),
    }
}

fn default_value(t: Ty) -> Cow<'static, str> {
    match t {
        Ty::Int => "0i64".into(),
        Ty::Bool => "false".into(),
        Ty::CheckedIndex(_) => unreachable!("checked offsets are never local slots"),
        Ty::Float => "0.0f64".into(),
        Ty::Array(atom, len) => format!("[{}; {len}]", default_value(Ty::from_atom(atom))).into(),
    }
}

pub(super) fn emit_function(
    out: &mut String,
    id: Id,
    function: &VerifiedFunction,
    signatures: &[Signature],
    names: &[String],
) {
    let sig = &signatures[id];
    let name = &names[id];
    let VerifiedFunction {
        graph: Graph { blocks, locals },
        block_stacks,
    } = function;
    write!(out, "fn {name}(").unwrap();
    for (slot, &kind) in sig.params.iter().enumerate() {
        write!(out, "dur_slot_{slot}: {}, ", ty(kind)).unwrap();
    }
    writeln!(out, ") -> {} {{", ty(sig.ret)).unwrap();
    out.push_str("    let _dur_depth = dur_enter();\n");
    for (slot, &kind) in locals.iter().enumerate().skip(sig.params.len()) {
        writeln!(
            out,
            "    let mut dur_slot_{slot}: {} = {};",
            ty(kind),
            default_value(kind)
        )
        .unwrap();
    }
    out.push_str("    enum DurBlock {\n");
    for (id, inputs) in block_stacks.iter().enumerate() {
        write!(out, "        B{id}").unwrap();
        if !inputs.is_empty() {
            write!(
                out,
                "({})",
                inputs
                    .iter()
                    .map(|&kind| ty(kind))
                    .collect::<Vec<_>>()
                    .join(", ")
            )
            .unwrap();
        }
        out.push_str(",\n");
    }
    out.push_str(
        "    }\n    let mut dur_next = DurBlock::B0;\n    loop {\n        match dur_next {\n",
    );
    for (block_id, (block, inputs)) in blocks.iter().zip(block_stacks).enumerate() {
        let mut stack = (0..inputs.len())
            .map(|i| format!("dur_input_{i}"))
            .collect::<Vec<_>>();
        out.push_str("            ");
        target(out, block_id, &stack);
        out.push_str(" => {\n");
        for (i, &op) in block.ops.iter().enumerate() {
            match op {
                Op::Tick => out.push_str("                dur_tick();\n"),
                Op::Int(i64::MIN) => push(out, &mut stack, i, format_args!("i64::MIN")),
                Op::Int(n) => push(out, &mut stack, i, format_args!("{n}i64")),
                Op::Bool(b) => push(out, &mut stack, i, format_args!("{b}")),
                Op::Float(bits) => push(
                    out,
                    &mut stack,
                    i,
                    format_args!("f64::from_bits(0x{bits:016x}u64)"),
                ),
                Op::Read(slot) => push(out, &mut stack, i, format_args!("dur_slot_{slot}")),
                Op::Write(slot) => {
                    let value = pop(&mut stack);
                    writeln!(out, "                dur_slot_{slot} = {value};").unwrap();
                }
                Op::Unary(unary) => {
                    let rhs = pop(&mut stack);
                    let expr = match unary {
                        Unary::Neg => format!("dur_neg({rhs})"),
                        Unary::Not => format!("!{rhs}"),
                    };
                    push(out, &mut stack, i, format_args!("{expr}"));
                }
                Op::Binary(binary) => {
                    let rhs = pop(&mut stack);
                    let lhs = pop(&mut stack);
                    let expr = match binary {
                        Binary::Add => format!("dur_add({lhs}, {rhs})"),
                        Binary::Sub => format!("dur_sub({lhs}, {rhs})"),
                        Binary::Mul => format!("dur_mul({lhs}, {rhs})"),
                        Binary::Div => format!("dur_div({lhs}, {rhs})"),
                        Binary::Rem => format!("dur_rem({lhs}, {rhs})"),
                        Binary::Eq => format!("{lhs} == {rhs}"),
                        Binary::Ne => format!("{lhs} != {rhs}"),
                        Binary::Lt => format!("{lhs} < {rhs}"),
                        Binary::Le => format!("{lhs} <= {rhs}"),
                        Binary::Gt => format!("{lhs} > {rhs}"),
                        Binary::Ge => format!("{lhs} >= {rhs}"),
                        Binary::And | Binary::Or => unreachable!("verified short-circuit branches"),
                    };
                    push(out, &mut stack, i, format_args!("{expr}"));
                }
                Op::MakeArray(len) => {
                    let items = stack.split_off(stack.len() - len).join(", ");
                    push(out, &mut stack, i, format_args!("[{items}]"));
                }
                Op::Index => {
                    let index = pop(&mut stack);
                    let array = pop(&mut stack);
                    push(
                        out,
                        &mut stack,
                        i,
                        format_args!("dur_index({array}, {index})"),
                    );
                }
                Op::CheckIndex(slot) => {
                    let index = pop(&mut stack);
                    push(
                        out,
                        &mut stack,
                        i,
                        format_args!("dur_offset({index}, dur_slot_{slot}.len())"),
                    );
                }
                Op::ReadIndexed(slot) => {
                    let offset = stack.last().expect("verified offset");
                    let value = format!("dur_value_{i}");
                    writeln!(
                        out,
                        "                let {value} = dur_slot_value(&dur_slot_{slot}, {offset});"
                    )
                    .unwrap();
                    stack.push(value);
                }
                Op::WriteIndexed(slot) => {
                    let value = pop(&mut stack);
                    let offset = pop(&mut stack);
                    writeln!(
                        out,
                        "                dur_slot_set(&mut dur_slot_{slot}, {offset}, {value});"
                    )
                    .unwrap();
                }
                Op::Call(function) => {
                    let count = signatures[function].params.len();
                    let args = stack.split_off(stack.len() - count).join(", ");
                    let name = &names[function];
                    push(out, &mut stack, i, format_args!("{name}({args})"));
                }
            }
        }
        match block.exit {
            Exit::End => unreachable!("verified terminator"),
            Exit::Return => {
                let value = pop(&mut stack);
                writeln!(out, "                return {value};").unwrap();
            }
            Exit::Jump(j) => {
                out.push_str("                dur_next = ");
                target(out, j, &stack);
                out.push_str(";\n");
            }
            Exit::If(yes, no) => {
                let pred = pop(&mut stack);
                write!(out, "                dur_next = if {pred} {{ ").unwrap();
                target(out, yes, &stack);
                out.push_str(" } else { ");
                target(out, no, &stack);
                out.push_str(" };\n");
            }
        }
        out.push_str("            }\n");
    }
    out.push_str("        }\n    }\n}\n\n");
}

fn pop(stack: &mut Vec<String>) -> String {
    stack.pop().expect("verified operand")
}

fn push(out: &mut String, stack: &mut Vec<String>, i: Id, expr: Arguments<'_>) {
    let value = format!("dur_value_{i}");
    writeln!(out, "                let {value} = {expr};").unwrap();
    stack.push(value);
}

fn target(out: &mut String, id: Id, inputs: &[String]) {
    write!(out, "DurBlock::B{id}").unwrap();
    if !inputs.is_empty() {
        write!(out, "({})", inputs.join(", ")).unwrap();
    }
}
