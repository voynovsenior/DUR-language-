//! Translate verified blocks to native Rust control flow. Compiler-generated
//! identifiers refer to numbered functions, locals, blocks and temporaries.
use super::{
    ArrayPlace, Binary, Case, Exit, Graph, Id, LinkedFunction, Op, RecordTable, Signature,
    SumShape, Ty, Unary, VerifiedFunction, VerifiedProgram,
};
use std::borrow::Cow;
use std::fmt::{Arguments, Write as _};

pub(super) fn emit(program: &VerifiedProgram) -> (String, Option<String>) {
    // Verified local initialization spans Rust match arms. Initializers do
    // not change DUR semantics; generated Rust cannot read them prematurely.
    let mut out = "#![allow(unused_assignments)]\n".to_owned();
    out.push_str(super::super::emit::PRELUDE);
    out.push_str(super::super::emit::CHECKED_SHIFT_CORE);
    out.push_str(super::super::emit::EXECUTABLE_SHIFT_WRAPPERS);
    out.push_str(super::super::emit::CAST_PRELUDE);
    let mut bridge = None;
    let names = (0..program.functions.len())
        .map(|id| format!("dur_ir_fn_{id}"))
        .collect::<Vec<_>>();
    let records = RecordTable::default();
    for (id, function) in program.functions.iter().enumerate() {
        match function {
            LinkedFunction::Local(function) => {
                emit_function(
                    &mut out,
                    id,
                    function,
                    &program.signatures,
                    &names,
                    &records,
                );
            }
            LinkedFunction::Provider(symbol) => {
                let code = bridge.get_or_insert_with(|| {
                    out.push_str("extern crate dur_provider_bridge;\n");
                    super::provider_bridge::start()
                });
                super::provider_bridge::function(
                    &mut out,
                    code,
                    id,
                    symbol,
                    &program.signatures[id],
                    &names[id],
                );
            }
        }
    }
    let entry = &names[program.entry];
    writeln!(out, "fn main() {{ println!(\"{{}}\", {entry}()); }}").unwrap();
    (out, bridge.map(super::provider_bridge::finish))
}

fn sum_path(sum: SumShape) -> &'static str {
    match sum {
        SumShape::Option(_) => "::std::option::Option",
        SumShape::Result(..) => "::std::result::Result",
    }
}

fn ty<'a>(t: Ty, records: &'a RecordTable<'_>) -> Cow<'a, str> {
    match t {
        Ty::Int => "i64".into(),
        Ty::UInt => "u64".into(),
        Ty::Narrow(kind) => kind.rust_type().into(),
        Ty::Wide(kind) => kind.rust_type().into(),
        Ty::Uint256 => "dur_host::numeric::U256".into(),
        Ty::Bool => "bool".into(),
        Ty::Char => "char".into(),
        Ty::Void => "()".into(),
        Ty::Never => "!".into(),
        Ty::CastError => "DurCastError".into(),
        Ty::CheckedIndex(..) => "usize".into(),
        Ty::CapturedField(_) => "()".into(),
        Ty::Float => "f64".into(),
        Ty::Float32 => "f32".into(),
        Ty::Record(id) => records.layouts[id].symbol.as_str().into(),
        Ty::Sum(SumShape::Option(atom)) => format!(
            "::std::option::Option<{}>",
            ty(Ty::from_atom(atom), records)
        )
        .into(),
        Ty::Sum(SumShape::Result(ok, err)) => format!(
            "::std::result::Result<{}, {}>",
            ty(Ty::from_atom(ok), records),
            ty(Ty::from_atom(err), records)
        )
        .into(),
        Ty::Array(atom, len) => format!("[{}; {len}]", ty(Ty::from_atom(atom), records)).into(),
        Ty::Tuple(shape) => tuple(
            shape
                .members()
                .iter()
                .map(|&item| ty(Ty::from_atom(item), records)),
        )
        .into(),
    }
}

fn tuple<'a>(items: impl Iterator<Item = Cow<'a, str>>) -> String {
    let mut rendered = String::from("(");
    for item in items {
        write!(rendered, "{item},").unwrap();
    }
    rendered.push(')');
    rendered
}

fn default_value(t: Ty, records: &RecordTable<'_>) -> Cow<'static, str> {
    match t {
        Ty::Int => "0i64".into(),
        Ty::UInt => "0u64".into(),
        Ty::Narrow(kind) => format!("0{}", kind.rust_type()).into(),
        Ty::Wide(kind) => format!("0{}", kind.rust_type()).into(),
        Ty::Uint256 => "dur_host::numeric::U256::ZERO".into(),
        Ty::Bool => "false".into(),
        Ty::Void => "()".into(),
        Ty::Never => unreachable!("never cannot be a verified operand slot"),
        Ty::CastError => "DurCastError::OutOfRange".into(),
        Ty::Char => r#"'\0'"#.into(),
        Ty::CheckedIndex(..) | Ty::CapturedField(_) => {
            unreachable!("checked lvalues are never local slots")
        }
        Ty::Float => "0.0f64".into(),
        Ty::Float32 => "0.0f32".into(),
        Ty::Sum(SumShape::Option(_)) => "::std::option::Option::None".into(),
        Ty::Sum(SumShape::Result(ok, _)) => format!(
            "::std::result::Result::Ok({})",
            default_value(Ty::from_atom(ok), records)
        )
        .into(),
        Ty::Tuple(shape) => tuple(
            shape
                .members()
                .iter()
                .map(|&item| default_value(Ty::from_atom(item), records)),
        )
        .into(),
        Ty::Array(atom, len) => {
            format!("[{}; {len}]", default_value(Ty::from_atom(atom), records)).into()
        }
        Ty::Record(id) => {
            let layout = &records.layouts[id];
            let mut value = format!("{} {{ ", layout.symbol);
            for &(field, kind) in &layout.fields {
                write!(
                    value,
                    "{}: {}, ",
                    records.field_symbols[field],
                    default_value(kind, records)
                )
                .unwrap();
            }
            value.push('}');
            value.into()
        }
    }
}

pub(super) fn emit_function(
    out: &mut String,
    id: Id,
    function: &VerifiedFunction,
    signatures: &[Signature],
    names: &[String],
    records: &RecordTable<'_>,
) {
    let sig = &signatures[id];
    let name = &names[id];
    let VerifiedFunction {
        graph,
        block_stacks,
        ..
    } = function;
    let Graph { blocks, locals, .. } = graph;
    write!(out, "fn {name}(").unwrap();
    for (slot, &kind) in sig.params.iter().enumerate() {
        write!(out, "dur_slot_{slot}: {}, ", ty(kind, records)).unwrap();
    }
    writeln!(out, ") -> {} {{", ty(sig.ret, records)).unwrap();
    out.push_str("    let _dur_depth = dur_enter();\n");
    for (slot, &kind) in locals.iter().enumerate().skip(sig.params.len()) {
        writeln!(
            out,
            "    let mut dur_slot_{slot}: {} = {};",
            ty(kind, records),
            default_value(kind, records)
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
                    .map(|&kind| ty(kind, records))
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
        for (i, op) in block.ops.iter().enumerate() {
            match *op {
                Op::Tick => out.push_str("                dur_tick();\n"),
                Op::Unit => push(out, &mut stack, i, format_args!("()")),
                Op::DiscardUnit => {
                    let _ = pop(&mut stack);
                }
                Op::DiscardAtom(_) => {
                    let value = pop(&mut stack);
                    writeln!(out, "                let _ = {value};").unwrap();
                }
                Op::Int(i64::MIN) => push(out, &mut stack, i, format_args!("i64::MIN")),
                Op::Int(n) => push(out, &mut stack, i, format_args!("{n}i64")),
                Op::Bool(b) => push(out, &mut stack, i, format_args!("{b}")),
                Op::Char(c) => push(out, &mut stack, i, format_args!("{c:?}")),
                Op::CastError => push(out, &mut stack, i, format_args!("DurCastError::OutOfRange")),
                Op::Cast(target) => {
                    let value = pop(&mut stack);
                    let kind = ty(Ty::from_atom(target), records);
                    push(
                        out,
                        &mut stack,
                        i,
                        format_args!("dur_cast::<{kind}, _>({value})"),
                    );
                }
                Op::CodePoint => {
                    let value = pop(&mut stack);
                    push(
                        out,
                        &mut stack,
                        i,
                        format_args!("i64::from(u32::from({value}))"),
                    );
                }
                Op::Float(bits) => push(
                    out,
                    &mut stack,
                    i,
                    format_args!("f64::from_bits(0x{bits:016x}u64)"),
                ),
                Op::UInt(value) => push(out, &mut stack, i, format_args!("{value}u64")),
                Op::Narrow(kind, value) => push(
                    out,
                    &mut stack,
                    i,
                    format_args!("{value}{}", kind.rust_type()),
                ),
                Op::Wide(kind, bits) => push(
                    out,
                    &mut stack,
                    i,
                    format_args!("{}", kind.format_value(bits)),
                ),
                Op::Float32(bits) => push(
                    out,
                    &mut stack,
                    i,
                    format_args!("f32::from_bits(0x{bits:08x}u32)"),
                ),
                Op::Uint256(hi, lo) => push(
                    out,
                    &mut stack,
                    i,
                    format_args!("dur_host::numeric::U256::from_words({hi}u128, {lo}u128)"),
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
                        Unary::Not | Unary::BitNot => format!("!{rhs}"),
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
                        Binary::Shl => format!("dur_shl({lhs}, {rhs})"),
                        Binary::Shr => format!("dur_shr({lhs}, {rhs})"),
                        Binary::BitAnd => format!("{lhs} & {rhs}"),
                        Binary::BitXor => format!("{lhs} ^ {rhs}"),
                        Binary::BitOr => format!("{lhs} | {rhs}"),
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
                Op::Wrapping(operation) => {
                    let rhs = pop(&mut stack);
                    let lhs = pop(&mut stack);
                    let target = operation.target();
                    push(out, &mut stack, i, format_args!("{target}({lhs}, {rhs})"));
                }
                Op::MakeArray(len) => {
                    let items = stack.split_off(stack.len() - len).join(", ");
                    push(out, &mut stack, i, format_args!("[{items}]"));
                }
                Op::MakeTuple(len) => {
                    let items = stack.split_off(stack.len() - len).join(", ");
                    push(out, &mut stack, i, format_args!("({items},)"));
                }
                Op::TupleIndex(index) => {
                    let base = pop(&mut stack);
                    push(out, &mut stack, i, format_args!("{base}.{index}"));
                }
                Op::MakeSum(sum, case) => {
                    let kind = ty(Ty::Sum(sum), records);
                    let tag = sum.tag(case);
                    if sum.payload(case).is_some() {
                        let value = pop(&mut stack);
                        push(out, &mut stack, i, format_args!("<{kind}>::{tag}({value})"));
                    } else {
                        push(out, &mut stack, i, format_args!("<{kind}>::{tag}"));
                    }
                }
                Op::MakeRecord(id, ref order) => {
                    let layout = &records.layouts[id];
                    let items = stack.split_off(stack.len() - order.len());
                    let mut literal = format!("{} {{ ", layout.symbol);
                    for (&field_index, item) in order.iter().zip(items) {
                        let field = &records.field_symbols[layout.fields[field_index].0];
                        write!(literal, "{field}: {item}, ").unwrap();
                    }
                    literal.push('}');
                    push(out, &mut stack, i, format_args!("{literal}"));
                }
                Op::Field(id) => {
                    let record = pop(&mut stack);
                    let field = &records.field_symbols[id];
                    push(out, &mut stack, i, format_args!("{record}.{field}"));
                }
                Op::ArrayLen => {
                    let array = pop(&mut stack);
                    push(out, &mut stack, i, format_args!("dur_array_len({array})"));
                }
                Op::Index | Op::ArrayGet => {
                    let index = pop(&mut stack);
                    let array = pop(&mut stack);
                    push(
                        out,
                        &mut stack,
                        i,
                        format_args!(
                            "{}({array}, {index})",
                            if matches!(op, Op::ArrayGet) {
                                "dur_array_get"
                            } else {
                                "dur_index"
                            }
                        ),
                    );
                }
                Op::CheckIndex(place) => {
                    let index = pop(&mut stack);
                    let path = indexed_path(graph, records, place);
                    push(
                        out,
                        &mut stack,
                        i,
                        format_args!("dur_offset({index}, {path}.len())"),
                    );
                }
                Op::ReadIndexed(place) => {
                    let offset = stack.last().expect("verified offset");
                    let value = format!("dur_value_{i}");
                    let path = indexed_path(graph, records, place);
                    writeln!(
                        out,
                        "                let {value} = dur_slot_value(&{path}, {offset});"
                    )
                    .unwrap();
                    stack.push(value);
                }
                Op::WriteIndexed(place, _) => {
                    let value = pop(&mut stack);
                    let offset = pop(&mut stack);
                    let path = indexed_path(graph, records, place);
                    writeln!(
                        out,
                        "                dur_slot_set(&mut {path}, {offset}, {value});"
                    )
                    .unwrap();
                }
                Op::CaptureField(place) => {
                    let path = write_path(graph, records, place);
                    stack.push("()".into());
                    push(out, &mut stack, i, format_args!("{path}"));
                }
                Op::WriteField { place, compound } => {
                    let value = pop(&mut stack);
                    if compound {
                        let _ = pop(&mut stack);
                    }
                    let path = write_path(graph, records, place);
                    writeln!(out, "                {path} = {value};").unwrap();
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
            Exit::NeverCall(id) => {
                let count = signatures[id].params.len();
                let args = stack.split_off(stack.len() - count).join(", ");
                writeln!(out, "                {}({args});", names[id]).unwrap();
            }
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
            Exit::Try(sum, success) => {
                let value = pop(&mut stack);
                let path = sum_path(sum);
                let ok = sum.tag(sum.success_case());
                let failed = sum.failure_case();
                let tag = sum.tag(failed);
                writeln!(out, "                dur_next = match {value} {{").unwrap();
                write!(out, "                    {path}::{ok}(dur_payload) => ").unwrap();
                stack.push("dur_payload".into());
                target(out, success, &stack);
                out.push_str(",\n");
                let residual = if sum.payload(failed).is_some() {
                    "(dur_error)"
                } else {
                    ""
                };
                writeln!(
                    out,
                    "                    {path}::{tag}{residual} => return {path}::{tag}{residual},"
                )
                .unwrap();
                out.push_str("                };\n");
            }
            Exit::Match(sum, targets) => {
                let value = pop(&mut stack);
                writeln!(out, "                dur_next = match {value} {{").unwrap();
                for (case, to) in Case::ALL.into_iter().zip(targets) {
                    let path = sum_path(sum);
                    let tag = sum.tag(case);
                    write!(out, "                    {path}::{tag}").unwrap();
                    if sum.payload(case).is_some() {
                        out.push_str("(dur_payload) => ");
                        target(out, to, &["dur_payload".to_owned()]);
                    } else {
                        out.push_str(" => ");
                        target(out, to, &[]);
                    }
                    out.push_str(",\n");
                }
                out.push_str("                };\n");
            }
        }
        out.push_str("            }\n");
    }
    out.push_str("        }\n    }\n}\n\n");
}

fn indexed_path(graph: &Graph, records: &RecordTable<'_>, place: ArrayPlace) -> String {
    match place {
        ArrayPlace::Local(id) => format!("dur_slot_{id}"),
        ArrayPlace::Projected(id) => write_path(graph, records, id),
    }
}

fn write_path(graph: &Graph, records: &RecordTable<'_>, place: Id) -> String {
    let place = &graph.record_writes.places[place];
    let mut path = format!("dur_slot_{}", place.local);
    for &field in &place.fields {
        write!(path, ".{}", records.field_symbols[field]).unwrap();
    }
    path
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
