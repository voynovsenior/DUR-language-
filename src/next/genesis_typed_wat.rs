//! Editable WebAssembly text export of validated typed scalar IR8.
//! Raw i64/i32 ABI, no memory, imports, effects or VM fuel claim.
use super::genesis_morph::BranchLayout;
use super::genesis_typed::{Function, Module, Op, ScalarType};
use std::fmt::Write as _;
type R<T> = Result<T, String>;

const HELPERS: &str = r#";; DUR Genesis typed WebAssembly text: checked i64, canonical i32 Bool.
(module
  ;; 0 none; 1 overflow; 2 division_by_zero; 3 invalid_shift; 4 invalid_bool.
  (global $dur_trap_code (mut i32) (i32.const 0))
  (func (export "dur_last_trap") (result i32)
    global.get $dur_trap_code)
  (func $dur_fail (param $code i32)
    local.get $code
    global.set $dur_trap_code
    unreachable)
  (func $dur_add (param $a i64) (param $b i64) (result i64) (local $r i64)
    local.get $a local.get $b i64.add local.set $r
    local.get $b i64.const 0 i64.gt_s
    local.get $r local.get $a i64.lt_s i32.and
    local.get $b i64.const 0 i64.lt_s
    local.get $r local.get $a i64.gt_s i32.and
    i32.or
    if i32.const 1 call $dur_fail end
    local.get $r)
  (func $dur_sub (param $a i64) (param $b i64) (result i64) (local $r i64)
    local.get $a local.get $b i64.sub local.set $r
    local.get $b i64.const 0 i64.gt_s
    local.get $r local.get $a i64.gt_s i32.and
    local.get $b i64.const 0 i64.lt_s
    local.get $r local.get $a i64.lt_s i32.and
    i32.or
    if i32.const 1 call $dur_fail end
    local.get $r)
  (func $dur_mul (param $a i64) (param $b i64) (result i64) (local $r i64)
    local.get $a i64.eqz local.get $b i64.eqz i32.or
    if i64.const 0 return end
    ;; Before reversing a defined wrapping multiplication, rule out the
    ;; only signed division overflow case, MIN / -1.
    local.get $a i64.const -1 i64.eq
    local.get $b i64.const -9223372036854775808 i64.eq i32.and
    local.get $a i64.const -9223372036854775808 i64.eq
    local.get $b i64.const -1 i64.eq i32.and i32.or
    if i32.const 1 call $dur_fail end
    local.get $a local.get $b i64.mul local.tee $r
    local.get $a i64.div_s
    local.get $b i64.ne
    if i32.const 1 call $dur_fail end
    local.get $r)
  (func $dur_neg (param $a i64) (result i64)
    local.get $a i64.const -9223372036854775808 i64.eq
    if i32.const 1 call $dur_fail end
    i64.const 0 local.get $a i64.sub)
  (func $dur_divcheck (param $a i64) (param $b i64)
    local.get $b i64.eqz
    if i32.const 2 call $dur_fail end
    local.get $a i64.const -9223372036854775808 i64.eq
    local.get $b i64.const -1 i64.eq i32.and
    if i32.const 1 call $dur_fail end)
  (func $dur_div (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b call $dur_divcheck
    local.get $a local.get $b i64.div_s)
  (func $dur_rem (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b call $dur_divcheck
    local.get $a local.get $b i64.rem_s)
  (func $dur_shiftcheck (param $b i64)
    local.get $b i64.const 0 i64.lt_s
    local.get $b i64.const 63 i64.gt_s i32.or
    if i32.const 3 call $dur_fail end)
  (func $dur_shl (param $a i64) (param $b i64) (result i64) (local $r i64)
    local.get $b call $dur_shiftcheck
    local.get $a local.get $b i64.shl local.tee $r
    local.get $b i64.shr_s local.get $a i64.ne
    if i32.const 1 call $dur_fail end
    local.get $r)
  (func $dur_shr (param $a i64) (param $b i64) (result i64)
    local.get $b call $dur_shiftcheck
    local.get $a local.get $b i64.shr_s)
"#;

fn ty(t: ScalarType) -> &'static str {
    match t {
        ScalarType::Int => "i64",
        ScalarType::Bool => "i32",
    }
}
fn export_name(name: &str) -> String {
    let mut escaped = "dur_fn_".to_owned();
    for b in name.bytes() {
        if b.is_ascii_alphanumeric() {
            escaped.push(char::from(b));
        } else {
            write!(escaped, "_{b:02x}").unwrap();
        }
    }
    escaped
}
fn pop(stack: &mut Vec<ScalarType>) -> R<ScalarType> {
    stack
        .pop()
        .ok_or_else(|| "Typed WAT: operand stack underflow after validation".into())
}
fn params(out: &mut String, f: &Function) {
    for (i, (_, t)) in f.params.iter().enumerate() {
        write!(out, " (param $arg{i} {})", ty(*t)).unwrap();
    }
    write!(out, " (result {})", ty(f.ret)).unwrap();
}
fn render_body(m: &Module, f: &Function) -> R<(String, Vec<ScalarType>)> {
    use Op::*;
    use ScalarType::{Bool, Int};
    let mut body = String::new();
    let mut locals = Vec::new();
    let mut stack = Vec::new();
    let mut layout = BranchLayout::default();
    let boundary = |body: &mut String, depth: usize, is_else: bool| {
        writeln!(
            body,
            "{}{}",
            "  ".repeat(2 + depth),
            if is_else { "else" } else { "end" }
        )
        .unwrap();
    };
    for (pc, op) in f.ops.iter().enumerate() {
        layout.advance(pc, |d, e| boundary(&mut body, d, e));
        let pad = "  ".repeat(2 + layout.depth());
        let line = match op {
            Arg(i) => {
                stack.push(f.params.get(*i).ok_or("Typed WAT: argument index")?.1);
                format!("local.get $arg{i}")
            }
            Const(n) => {
                stack.push(Int);
                format!("i64.const {n}")
            }
            Op::Bool(b) => {
                stack.push(Bool);
                format!("i32.const {}", u8::from(*b))
            }
            Local(i) => {
                stack.push(*locals.get(*i).ok_or("Typed WAT: local index")?);
                format!("local.get $local{i}")
            }
            Bind(i) => {
                if *i != locals.len() {
                    return Err("Typed WAT: noncanonical local slot".into());
                }
                locals.push(pop(&mut stack)?);
                format!("local.set $local{i}")
            }
            Call(i) => {
                let g = m.functions.get(*i).ok_or("Typed WAT: function index")?;
                for _ in &g.params {
                    pop(&mut stack)?;
                }
                stack.push(g.ret);
                format!("call $f{i}")
            }
            BranchFalse(target) => {
                pop(&mut stack)?;
                layout.enter(*target, f.ops.len());
                "if".into()
            }
            Ret => {
                pop(&mut stack)?;
                "return".into()
            }
            Neg | BitNot | Not => {
                let t = pop(&mut stack)?;
                stack.push(t);
                match op {
                    Neg => "call $dur_neg",
                    BitNot => "i64.const -1 i64.xor",
                    Not => "i32.eqz",
                    _ => unreachable!(),
                }
                .into()
            }
            Add | Sub | Mul | Div | Rem | Shl | Shr | BitAnd | BitOr | BitXor => {
                pop(&mut stack)?;
                pop(&mut stack)?;
                stack.push(Int);
                match op {
                    Add => "call $dur_add",
                    Sub => "call $dur_sub",
                    Mul => "call $dur_mul",
                    Div => "call $dur_div",
                    Rem => "call $dur_rem",
                    Shl => "call $dur_shl",
                    Shr => "call $dur_shr",
                    BitAnd => "i64.and",
                    BitOr => "i64.or",
                    BitXor => "i64.xor",
                    _ => unreachable!(),
                }
                .into()
            }
            Eq | Ne | Lt | Le | Gt | Ge => {
                let t = pop(&mut stack)?;
                pop(&mut stack)?;
                stack.push(Bool);
                let suffix = match op {
                    Eq => "eq",
                    Ne => "ne",
                    Lt => "lt_s",
                    Le => "le_s",
                    Gt => "gt_s",
                    Ge => "ge_s",
                    _ => unreachable!(),
                };
                format!("{}.{suffix}", ty(t))
            }
        };
        writeln!(body, "{pad}{line}").unwrap();
    }
    layout.advance(f.ops.len(), |d, e| boundary(&mut body, d, e));
    if !stack.is_empty() || layout.depth() != 0 {
        return Err("Typed WAT: invalid final stack or branch layout".into());
    }
    // Both terminal arms always return; wasm's type checker does not infer a
    // result from an if with no result annotation. This dead fallback makes
    // the explicit return shape well-typed without synthesizing a value.
    body.push_str("    unreachable\n");
    Ok((body, locals))
}

pub(super) fn emit(m: &Module) -> R<String> {
    m.validate()?;
    let mut out = HELPERS.to_owned();
    for (i, f) in m.functions.iter().enumerate() {
        let (body, locals) = render_body(m, f)?;
        write!(out, "  (func $f{i}").unwrap();
        params(&mut out, f);
        out.push('\n');
        for (j, t) in locals.into_iter().enumerate() {
            writeln!(out, "    (local $local{j} {})", ty(t)).unwrap();
        }
        out.push_str(&body);
        out.push_str("  )\n");
    }
    // Only wrappers are public. Reset trap state once per top-level call, and
    // guard canonical i32 Bool after the host's raw Wasm ABI conversion.
    for (i, f) in m.functions.iter().enumerate() {
        write!(out, "  (func (export \"{}\")", export_name(&f.name)).unwrap();
        params(&mut out, f);
        out.push('\n');
        out.push_str("    i32.const 0 global.set $dur_trap_code\n");
        for (j, (_, t)) in f.params.iter().enumerate() {
            if *t == ScalarType::Bool {
                writeln!(out,"    local.get $arg{j} i32.const 1 i32.gt_u\n    if i32.const 4 call $dur_fail end").unwrap();
            }
        }
        for (j, _) in f.params.iter().enumerate() {
            writeln!(out, "    local.get $arg{j}").unwrap();
        }
        writeln!(out, "    call $f{i}\n  )").unwrap();
    }
    out.push_str(")\n");
    Ok(out)
}
