//! Portable C11 lowering of the verified deterministic int/bool subset.
//! Unsigned word slots avoid C signed-overflow and signed-shift behavior.
use super::{
    Binary, Exit, Id, LinkedFunction, Op, R, Signature, Ty, Unary, VerifiedFunction,
    VerifiedProgram, WrappingOp,
};
use std::fmt::Write as _;

const MAX_LOCALS: usize = 256;
const MAX_TEMPS: usize = 128;
const MAX_PARAMETERS: usize = 8;
const MAX_C_BYTES: usize = 16 * 1024 * 1024;

const PRELUDE: &str = r#"
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define DUR_SIGN (UINT64_C(1) << 63)
static uint64_t dur_fuel = UINT64_C(1000000);
static unsigned dur_depth = 0;
static void dur_limit(const char *msg) {
    fprintf(stderr, "DUR: execution limit: %s\n", msg);
    exit(1);
}
static void dur_trap(const char *msg) {
    fprintf(stderr, "DUR: arithmetic trap: %s\n", msg);
    exit(1);
}
static void dur_tick(void) {
    if (dur_fuel == 0) dur_limit("statement and loop budget exhausted");
    --dur_fuel;
}
static void dur_enter(void) {
    dur_tick();
    if (dur_depth >= 128) dur_limit("call depth exceeded");
    ++dur_depth;
}
static int64_t dur_signed(uint64_t a) {
    if (a < DUR_SIGN) return (int64_t)a;
    return -(int64_t)(UINT64_MAX - a) - INT64_C(1);
}
static uint64_t dur_neg(uint64_t a) {
    if (a == DUR_SIGN) dur_trap("negation overflow");
    return UINT64_C(0) - a;
}
static uint64_t dur_add(uint64_t a, uint64_t b) {
    uint64_t result = a + b;
    if ((a ^ result) & (b ^ result) & DUR_SIGN) dur_trap("addition overflow");
    return result;
}
static uint64_t dur_sub(uint64_t a, uint64_t b) {
    uint64_t result = a - b;
    if ((a ^ b) & (a ^ result) & DUR_SIGN) dur_trap("subtraction overflow");
    return result;
}
static uint64_t dur_mul(uint64_t a, uint64_t b) {
    int negative = ((a ^ b) & DUR_SIGN) != 0;
    uint64_t limit = negative ? DUR_SIGN : DUR_SIGN - 1;
    uint64_t left = (a & DUR_SIGN) ? UINT64_C(0) - a : a;
    uint64_t right = (b & DUR_SIGN) ? UINT64_C(0) - b : b;
    if (right != 0 && left > limit / right) dur_trap("multiplication overflow");
    return negative ? UINT64_C(0) - left * right : left * right;
}
static uint64_t dur_div(uint64_t a, uint64_t b) {
    if (b == 0) dur_trap("division by zero");
    if (a == DUR_SIGN && b == UINT64_MAX) dur_trap("division overflow");
    return (uint64_t)(dur_signed(a) / dur_signed(b));
}
static uint64_t dur_rem(uint64_t a, uint64_t b) {
    if (b == 0) dur_trap("remainder by zero");
    if (a == DUR_SIGN && b == UINT64_MAX) dur_trap("remainder overflow");
    return (uint64_t)(dur_signed(a) % dur_signed(b));
}
static uint64_t dur_shr(uint64_t a, uint64_t b) {
    if (b >= 64) dur_trap("shift count out of range");
    if (b == 0) return a;
    return (a >> b) | ((a & DUR_SIGN) ? UINT64_MAX << (64 - b) : 0);
}
static uint64_t dur_shl(uint64_t a, uint64_t b) {
    if (b >= 64) dur_trap("shift count out of range");
    uint64_t result = a << b;
    if (dur_shr(result, b) != a) dur_trap("left shift overflow");
    return result;
}
"#;

fn rejected(why: &str) -> String {
    format!("direct C11 backend: {why}")
}

fn declaration(out: &mut String, sig: &Signature, id: Id) {
    write!(out, "static uint64_t dur_fn_{id}(").unwrap();
    if sig.params.is_empty() {
        out.push_str("void");
    }
    for i in 0..sig.params.len() {
        if i != 0 {
            out.push_str(", ");
        }
        write!(out, "uint64_t dur_a{i}").unwrap();
    }
    out.push(')');
}

fn pop(depth: &mut usize) -> R<usize> {
    *depth = depth
        .checked_sub(1)
        .ok_or_else(|| rejected("invalid operand stack"))?;
    Ok(*depth)
}

fn push(out: &mut String, depth: &mut usize, value: std::fmt::Arguments<'_>) -> R<()> {
    if *depth >= MAX_TEMPS {
        return Err(rejected("operand stack limit (128)"));
    }
    writeln!(out, "    s[{}] = {value};", *depth).unwrap();
    *depth += 1;
    Ok(())
}

fn binary(out: &mut String, depth: &mut usize, op: Binary) -> R<()> {
    let right = pop(depth)?;
    let left = pop(depth)?;
    use Binary::*;
    match op {
        Add | Sub | Mul | Div | Rem | Shl | Shr => {
            let helper = match op {
                Add => "add",
                Sub => "sub",
                Mul => "mul",
                Div => "div",
                Rem => "rem",
                Shl => "shl",
                Shr => "shr",
                _ => unreachable!(),
            };
            push(
                out,
                depth,
                format_args!("dur_{helper}(s[{left}], s[{right}])"),
            )?;
        }
        BitAnd | BitXor | BitOr | Eq | Ne => {
            let sym = match op {
                BitAnd => "&",
                BitXor => "^",
                BitOr => "|",
                Eq => "==",
                Ne => "!=",
                _ => unreachable!(),
            };
            push(out, depth, format_args!("s[{left}] {sym} s[{right}]"))?;
        }
        Lt | Le | Gt | Ge => {
            let sym = match op {
                Lt => "<",
                Le => "<=",
                Gt => ">",
                Ge => ">=",
                _ => unreachable!(),
            };
            push(
                out,
                depth,
                format_args!("dur_signed(s[{left}]) {sym} dur_signed(s[{right}])"),
            )?;
        }
        And | Or => return Err(rejected("expected lowered short circuit")),
    }
    Ok(())
}

fn emitted_op(
    out: &mut String,
    depth: &mut usize,
    op: &Op,
    locals: usize,
    sigs: &[Signature],
) -> R<()> {
    match *op {
        Op::Tick => out.push_str("    dur_tick();\n"),
        Op::Int(n) => push(out, depth, format_args!("UINT64_C({})", n as u64))?,
        Op::Bool(b) => push(out, depth, format_args!("{}", u8::from(b)))?,
        Op::Read(index) if index < locals => push(out, depth, format_args!("l[{index}]"))?,
        Op::Write(index) if index < locals => {
            let value = pop(depth)?;
            writeln!(out, "    l[{index}] = s[{value}];").unwrap();
        }
        Op::Unary(unary) => {
            let value = pop(depth)?;
            match unary {
                Unary::Neg => push(out, depth, format_args!("dur_neg(s[{value}])"))?,
                Unary::Not => push(out, depth, format_args!("!s[{value}]"))?,
                Unary::BitNot => push(out, depth, format_args!("~s[{value}]"))?,
            }
        }
        Op::Binary(b) => binary(out, depth, b)?,
        Op::Wrapping(op) => {
            let right = pop(depth)?;
            let left = pop(depth)?;
            let sym = match op.op {
                WrappingOp::Add => "+",
                WrappingOp::Sub => "-",
                WrappingOp::Mul => "*",
            };
            push(out, depth, format_args!("s[{left}] {sym} s[{right}]"))?;
        }
        Op::Call(id) => {
            let count = sigs
                .get(id)
                .ok_or_else(|| rejected("invalid call target"))?
                .params
                .len();
            *depth = depth
                .checked_sub(count)
                .ok_or_else(|| rejected("invalid call operands"))?;
            let args = (*depth..*depth + count)
                .map(|i| format!("s[{i}]"))
                .collect::<Vec<_>>()
                .join(", ");
            push(out, depth, format_args!("dur_fn_{id}({args})"))?;
        }
        _ => {
            return Err(rejected(
                "operation is outside the verified int/bool profile",
            ));
        }
    }
    Ok(())
}

fn function(out: &mut String, data: &VerifiedFunction, id: Id, sigs: &[Signature]) -> R<()> {
    let sig = &sigs[id];
    let graph = &data.graph;
    let locals = graph.locals.len();
    if locals > MAX_LOCALS
        || graph
            .locals
            .iter()
            .any(|ty| !matches!(ty, Ty::Int | Ty::Bool))
    {
        return Err(rejected("at most 256 int/bool locals are supported"));
    }
    declaration(out, sig, id);
    writeln!(
        out,
        " {{\n    uint64_t l[{}] = {{0}};\n    uint64_t s[{MAX_TEMPS}] = {{0}};\n    dur_enter();",
        locals.max(1)
    )
    .unwrap();
    for index in 0..sig.params.len() {
        writeln!(out, "    l[{index}] = dur_a{index};").unwrap();
    }
    out.push_str("    goto b0;\n");
    for (bid, (block, initial)) in graph.blocks.iter().zip(&data.block_stacks).enumerate() {
        if initial.len() > MAX_TEMPS || initial.iter().any(|ty| !matches!(ty, Ty::Int | Ty::Bool)) {
            return Err(rejected("unsupported operand at a control-flow join"));
        }
        let mut depth = initial.len();
        writeln!(out, "b{bid}:").unwrap();
        for op in &block.ops {
            emitted_op(out, &mut depth, op, locals, sigs)?;
        }
        match block.exit {
            Exit::Jump(to) => writeln!(out, "    goto b{to};").unwrap(),
            Exit::If(yes, no) => {
                let test = pop(&mut depth)?;
                writeln!(out, "    if (s[{test}]) goto b{yes}; else goto b{no};").unwrap();
            }
            Exit::Return => {
                let value = pop(&mut depth)?;
                writeln!(out, "    --dur_depth;\n    return s[{value}];").unwrap();
            }
            _ => return Err(rejected("unsupported control-flow edge")),
        }
        if out.len() > MAX_C_BYTES {
            return Err(rejected("C source byte limit (16 MiB)"));
        }
    }
    out.push_str("}\n");
    Ok(())
}

pub(super) fn emit(program: &VerifiedProgram) -> R<String> {
    let mut out = PRELUDE.to_owned();
    for (index, sig) in program.signatures.iter().enumerate() {
        if sig.params.len() > MAX_PARAMETERS
            || sig
                .params
                .iter()
                .any(|ty| !matches!(ty, Ty::Int | Ty::Bool))
            || !matches!(sig.ret, Ty::Int | Ty::Bool)
        {
            return Err(rejected(
                "functions require int/bool and at most eight arguments",
            ));
        }
        declaration(&mut out, sig, index);
        out.push_str(";\n");
    }
    for (id, item) in program.functions.iter().enumerate() {
        let LinkedFunction::Local(body) = item else {
            return Err(rejected("linked providers are not supported"));
        };
        function(&mut out, body, id, &program.signatures)?;
    }
    writeln!(out,"int main(void) {{\n    printf(\"%\" PRId64 \"\\n\", dur_signed(dur_fn_{}()));\n    return 0;\n}}",program.entry).unwrap();
    Ok(out)
}
