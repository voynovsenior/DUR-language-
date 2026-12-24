//! LLVM-text backend for the separate checked i64/bool Genesis IR8 profile.
//! No changes to the historical dur3_* ABI or IR1–7 emitter.
use super::genesis_typed::{Module, Op, ScalarType};
use std::collections::BTreeSet;
use std::fmt::Write;

#[derive(Clone)]
struct Value {
    ty: ScalarType,
    text: String,
}

impl Value {
    fn new(ty: ScalarType, text: impl Into<String>) -> Self {
        Self {
            ty,
            text: text.into(),
        }
    }
}

fn pop(stack: &mut Vec<Value>, want: ScalarType) -> Result<Value, String> {
    let v = stack.pop().ok_or("Turbo IR8: missing operand")?;
    if v.ty != want {
        return Err("Turbo IR8: operand type mismatch".into());
    }
    Ok(v)
}

fn value_type(ty: ScalarType) -> &'static str {
    match ty {
        ScalarType::Int => "i64",
        ScalarType::Bool => "i1",
    }
}

fn storage_type(ty: ScalarType) -> (&'static str, usize) {
    match ty {
        ScalarType::Int => ("i64", 8),
        ScalarType::Bool => ("i8", 1),
    }
}

fn abi_arg(ty: ScalarType) -> &'static str {
    match ty {
        ScalarType::Int => "i64",
        ScalarType::Bool => "i8 zeroext",
    }
}

fn name_ok(name: &str) -> bool {
    let mut bytes = name.bytes();
    matches!(bytes.next(), Some(b'a'..=b'z' | b'A'..=b'Z' | b'_'))
        && bytes.all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

/// Each dur8_* function takes typed value arguments and a writable output
/// pointer, returns i32 status 0 on success or 1 on arithmetic fault or
/// a noncanonical bool argument. Int inputs/results are i64; bool inputs
/// and results are uint8_t (0/1 only), internally represented by i1.
/// Failure does not write the caller's output. Caller supplies a valid
/// aligned pointer to the selected return storage type.
pub fn emit(module: &Module, target: &str) -> Result<String, String> {
    module.validate()?;
    let target = super::genesis_llvm::triple(target)?;
    let mut s = format!(
        "; DUR Genesis Turbo IR8 typed v1\nsource_filename = \"genesis_typed\"\ntarget triple = \"{target}\"\n\n"
    );
    for op in ["sadd", "ssub", "smul"] {
        writeln!(
            s,
            "declare {{ i64, i1 }} @llvm.{op}.with.overflow.i64(i64, i64)"
        )
        .unwrap();
    }
    for f in &module.functions {
        if !name_ok(&f.name) {
            return Err("Turbo IR8: unsupported symbol name".into());
        }
        let mut signature = f
            .params
            .iter()
            .enumerate()
            .map(|(i, (_, ty))| format!("{} %a{i}", abi_arg(*ty)))
            .collect::<Vec<_>>();
        signature.push("ptr %out".into());
        writeln!(
            s,
            "\ndefine i32 @dur8_{}({}) {{\nentry:",
            f.name,
            signature.join(", ")
        )
        .unwrap();
        let mut checked = false;
        // A byte parameter is validated before truncation to prevent values
        // such as 2 or 255 silently becoming false/true.
        for (i, (_, ty)) in f.params.iter().enumerate() {
            if *ty == ScalarType::Bool {
                writeln!(s, "  %arg_bad{i} = icmp ugt i8 %a{i}, 1\n  br i1 %arg_bad{i}, label %overflow, label %arg_ok{i}\narg_ok{i}:\n  %barg{i} = trunc i8 %a{i} to i1").unwrap();
                checked = true;
            }
        }
        let else_targets: BTreeSet<_> = f
            .ops
            .iter()
            .filter_map(|op| match op {
                Op::BranchFalse(j) => Some(*j),
                _ => None,
            })
            .collect();
        let mut stack = Vec::<Value>::new();
        let mut locals = Vec::<Value>::new();
        let mut explicit_ret = false;
        for (i, op) in f.ops.iter().enumerate() {
            if else_targets.contains(&i) {
                writeln!(s, "else{i}:").unwrap();
            }
            match op {
                Op::Arg(j) => {
                    let ty = f.params.get(*j).ok_or("Turbo IR8: bad argument")?.1;
                    stack.push(Value::new(
                        ty,
                        if ty == ScalarType::Bool {
                            format!("%barg{j}")
                        } else {
                            format!("%a{j}")
                        },
                    ));
                }
                Op::Const(v) => stack.push(Value::new(ScalarType::Int, v.to_string())),
                Op::Bool(v) => stack.push(Value::new(ScalarType::Bool, v.to_string())),
                Op::Bind(j) => {
                    if *j != locals.len() {
                        return Err("Turbo IR8: nonsequential local binding".into());
                    }
                    locals.push(stack.pop().ok_or("Turbo IR8: missing local value")?);
                }
                Op::Local(j) => {
                    stack.push(locals.get(*j).ok_or("Turbo IR8: bad local")?.clone());
                }
                Op::Call(j) => {
                    let callee = module.functions.get(*j).ok_or("Turbo IR8: bad callee")?;
                    let argc = callee.params.len();
                    let start = stack
                        .len()
                        .checked_sub(argc)
                        .ok_or("Turbo IR8: missing call arguments")?;
                    let values = stack.split_off(start);
                    let mut args = Vec::new();
                    for (n, (value, (_, ty))) in values.iter().zip(&callee.params).enumerate() {
                        if value.ty != *ty {
                            return Err("Turbo IR8: call argument type mismatch".into());
                        }
                        if *ty == ScalarType::Bool {
                            writeln!(s, "  %abiarg{i}_{n} = zext i1 {} to i8", value.text).unwrap();
                            args.push(format!("i8 zeroext %abiarg{i}_{n}"));
                        } else {
                            args.push(format!("i64 {}", value.text));
                        }
                    }
                    args.push(format!("ptr %callout{i}"));
                    let (storage, align) = storage_type(callee.ret);
                    writeln!(s, "  %callout{i} = alloca {storage}, align {align}\n  %status{i} = call i32 @dur8_{}({})\n  %failed{i} = icmp ne i32 %status{i}, 0\n  br i1 %failed{i}, label %overflow, label %ok{i}\nok{i}:", callee.name, args.join(", ")).unwrap();
                    if callee.ret == ScalarType::Bool {
                        writeln!(s, "  %callbyte{i} = load i8, ptr %callout{i}, align 1\n  %v{i} = trunc i8 %callbyte{i} to i1").unwrap();
                    } else {
                        writeln!(s, "  %v{i} = load i64, ptr %callout{i}, align 8").unwrap();
                    }
                    stack.push(Value::new(callee.ret, format!("%v{i}")));
                    checked = true;
                }
                Op::Eq | Op::Ne | Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                    let right = stack.pop().ok_or("Turbo IR8: missing comparison rhs")?;
                    let left = pop(&mut stack, right.ty)?;
                    let pred = match op {
                        Op::Eq => "eq",
                        Op::Ne => "ne",
                        Op::Lt if left.ty == ScalarType::Int => "slt",
                        Op::Le if left.ty == ScalarType::Int => "sle",
                        Op::Gt if left.ty == ScalarType::Int => "sgt",
                        Op::Ge if left.ty == ScalarType::Int => "sge",
                        _ => return Err("Turbo IR8: ordered boolean comparison".into()),
                    };
                    writeln!(
                        s,
                        "  %v{i} = icmp {pred} {} {}, {}",
                        value_type(left.ty),
                        left.text,
                        right.text
                    )
                    .unwrap();
                    stack.push(Value::new(ScalarType::Bool, format!("%v{i}")));
                }
                Op::Not => {
                    let value = pop(&mut stack, ScalarType::Bool)?;
                    writeln!(s, "  %v{i} = xor i1 {}, true", value.text).unwrap();
                    stack.push(Value::new(ScalarType::Bool, format!("%v{i}")));
                }
                Op::BranchFalse(j) => {
                    let cond = pop(&mut stack, ScalarType::Bool)?;
                    writeln!(
                        s,
                        "  br i1 {}, label %then{i}, label %else{j}\nthen{i}:",
                        cond.text
                    )
                    .unwrap();
                }
                Op::Ret => {
                    let value = pop(&mut stack, f.ret)?;
                    if f.ret == ScalarType::Bool {
                        writeln!(s, "  %retbyte{i} = zext i1 {} to i8\n  store i8 %retbyte{i}, ptr %out, align 1\n  ret i32 0", value.text).unwrap();
                    } else {
                        writeln!(
                            s,
                            "  store i64 {}, ptr %out, align 8\n  ret i32 0",
                            value.text
                        )
                        .unwrap();
                    }
                    explicit_ret = true;
                }
                Op::BitAnd | Op::BitOr | Op::BitXor | Op::BitNot => {
                    let right = pop(&mut stack, ScalarType::Int)?;
                    let (inst, left) = match op {
                        Op::BitNot => ("xor", "-1".into()),
                        Op::BitAnd => ("and", pop(&mut stack, ScalarType::Int)?.text),
                        Op::BitOr => ("or", pop(&mut stack, ScalarType::Int)?.text),
                        Op::BitXor => ("xor", pop(&mut stack, ScalarType::Int)?.text),
                        _ => unreachable!(),
                    };
                    writeln!(s, "  %v{i} = {inst} i64 {left}, {}", right.text).unwrap();
                    stack.push(Value::new(ScalarType::Int, format!("%v{i}")));
                }
                Op::Shl | Op::Shr => {
                    let right = pop(&mut stack, ScalarType::Int)?.text;
                    let left = pop(&mut stack, ScalarType::Int)?.text;
                    writeln!(s, "  %badshift{i} = icmp ugt i64 {right}, 63\n  br i1 %badshift{i}, label %overflow, label %shift{i}\nshift{i}:").unwrap();
                    if matches!(op, Op::Shl) {
                        writeln!(s, "  %v{i} = shl i64 {left}, {right}\n  %back{i} = ashr i64 %v{i}, {right}\n  %leftoverflow{i} = icmp ne i64 %back{i}, {left}\n  br i1 %leftoverflow{i}, label %overflow, label %ok{i}\nok{i}:").unwrap();
                    } else {
                        writeln!(s, "  %v{i} = ashr i64 {left}, {right}").unwrap();
                    }
                    stack.push(Value::new(ScalarType::Int, format!("%v{i}")));
                    checked = true;
                }
                Op::Div | Op::Rem => {
                    let right = pop(&mut stack, ScalarType::Int)?.text;
                    let left = pop(&mut stack, ScalarType::Int)?.text;
                    let inst = if matches!(op, Op::Div) {
                        "sdiv"
                    } else {
                        "srem"
                    };
                    writeln!(s, "  %zero{i} = icmp eq i64 {right}, 0\n  %min{i} = icmp eq i64 {left}, -9223372036854775808\n  %negone{i} = icmp eq i64 {right}, -1\n  %badpair{i} = and i1 %min{i}, %negone{i}\n  %baddiv{i} = or i1 %zero{i}, %badpair{i}\n  br i1 %baddiv{i}, label %overflow, label %ok{i}\nok{i}:\n  %v{i} = {inst} i64 {left}, {right}").unwrap();
                    stack.push(Value::new(ScalarType::Int, format!("%v{i}")));
                    checked = true;
                }
                Op::Add | Op::Sub | Op::Mul | Op::Neg => {
                    let right = pop(&mut stack, ScalarType::Int)?.text;
                    let (intr, left) = match op {
                        Op::Neg => ("ssub", "0".into()),
                        Op::Add => ("sadd", pop(&mut stack, ScalarType::Int)?.text),
                        Op::Sub => ("ssub", pop(&mut stack, ScalarType::Int)?.text),
                        Op::Mul => ("smul", pop(&mut stack, ScalarType::Int)?.text),
                        _ => unreachable!(),
                    };
                    writeln!(s, "  %p{i} = call {{ i64, i1 }} @llvm.{intr}.with.overflow.i64(i64 {left}, i64 {right})\n  %of{i} = extractvalue {{ i64, i1 }} %p{i}, 1\n  br i1 %of{i}, label %overflow, label %ok{i}\nok{i}:\n  %v{i} = extractvalue {{ i64, i1 }} %p{i}, 0").unwrap();
                    stack.push(Value::new(ScalarType::Int, format!("%v{i}")));
                    checked = true;
                }
            }
        }
        if !explicit_ret || !stack.is_empty() {
            return Err("Turbo IR8: missing explicit typed return".into());
        }
        if checked {
            s.push_str("overflow:\n  ret i32 1\n");
        }
        s.push_str("}\n");
    }
    Ok(s)
}
