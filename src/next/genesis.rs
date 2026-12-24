//! Bounded, opt-in DUR 3.0 interchange profile. See ADR 0231.
use super::ast::{Binary, Expr, Stmt, Type, Unary};
use std::collections::BTreeSet;
use std::fmt::Write as _;

const HEADER: &str = "DURIR 1 i64-checked";
const MAX_WIRE: usize = 262_144;
const MAX_FUNCS: usize = 128;
const MAX_OPS: usize = 4096;
const MAX_PARAMS: usize = 16;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Module {
    pub functions: Vec<Function>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Function {
    pub name: String,
    pub params: Vec<String>,
    /// Half-open UTF-8 byte offsets of the single return expression.
    pub span: (u32, u32),
    pub ops: Vec<Op>,
}
#[derive(Copy, Clone, Debug, Eq, PartialEq)]
pub enum Op {
    Arg(usize),
    Const(i64),
    Add,
    Sub,
    Mul,
    Neg,
}

fn name_ok(s: &str, function: bool) -> bool {
    s.len() <= 128
        && super::check::name_ok(s, function).is_ok()
        && (!function || super::builtins::resolve(s).is_none())
}

impl Module {
    pub fn validate(&self) -> Result<(), String> {
        if self.functions.is_empty() || self.functions.len() > MAX_FUNCS {
            return Err("IR1 function count out of range".into());
        }
        let mut previous: Option<&str> = None;
        let mut main = false;
        for f in &self.functions {
            if !name_ok(&f.name, true) || previous.is_some_and(|p| p >= f.name.as_str()) {
                return Err("IR1 invalid, duplicate or unordered function name".into());
            }
            previous = Some(&f.name);
            if f.span.0 >= f.span.1 || f.span.1 > 65_536 {
                return Err("IR1 invalid source range".into());
            }
            let mut seen = BTreeSet::new();
            if f.params.len() > MAX_PARAMS
                || f.params
                    .iter()
                    .any(|p| !name_ok(p, false) || !seen.insert(p))
            {
                return Err("IR1 invalid or duplicate parameter".into());
            }
            if f.name == "main" {
                main = true;
                if !f.params.is_empty() {
                    return Err("IR1 main must be nullary".into());
                }
            }
            if f.ops.len() > MAX_OPS {
                return Err("IR1 function instruction limit".into());
            }
            let mut depth = 0usize;
            for op in &f.ops {
                match op {
                    Op::Arg(i) if *i >= f.params.len() => {
                        return Err("IR1 bad argument index".into())
                    }
                    Op::Const(_) | Op::Arg(_) => depth += 1,
                    Op::Neg if depth >= 1 => (),
                    Op::Add | Op::Sub | Op::Mul if depth >= 2 => depth -= 1,
                    _ => return Err("IR1 operand stack underflow".into()),
                }
            }
            if depth != 1 {
                return Err("IR1 expected one result".into());
            }
        }
        if !main {
            return Err("IR1 missing main".into());
        }
        if self.encode().len() > MAX_WIRE {
            return Err("IR1 size limit".into());
        }
        Ok(())
    }

    /// Canonical serialization for an admitted module (lower/decode).
    pub fn encode(&self) -> String {
        let mut out = String::from(HEADER);
        out.push('\n');
        for f in &self.functions {
            write!(out, "fn {} {} {}", f.name, f.span.0, f.span.1).unwrap();
            for p in &f.params {
                out.push(' ');
                out.push_str(p);
            }
            out.push('\n');
            for op in &f.ops {
                match op {
                    Op::Arg(i) => writeln!(out, "arg {i}").unwrap(),
                    Op::Const(i) => writeln!(out, "const {i}").unwrap(),
                    Op::Add => out.push_str("add\n"),
                    Op::Sub => out.push_str("sub\n"),
                    Op::Mul => out.push_str("mul\n"),
                    Op::Neg => out.push_str("neg\n"),
                }
            }
            out.push_str("end\n");
        }
        out
    }
}

fn lower_expr(expr: &Expr, params: &[String], ops: &mut Vec<Op>) -> Result<(), String> {
    let op = match expr {
        Expr::Int(i) => Op::Const(*i),
        Expr::Name(name, _) => Op::Arg(
            params
                .iter()
                .position(|p| p == name)
                .ok_or("IR1 unknown parameter")?,
        ),
        Expr::Unary(Unary::Neg, inner) => {
            lower_expr(inner, params, ops)?;
            Op::Neg
        }
        Expr::Binary(bin, left, right) => {
            let op = match bin {
                Binary::Add => Op::Add,
                Binary::Sub => Op::Sub,
                Binary::Mul => Op::Mul,
                _ => return Err("IR1 unsupported binary operation".into()),
            };
            lower_expr(left, params, ops)?;
            lower_expr(right, params, ops)?;
            op
        }
        _ => return Err("IR1 unsupported return expression".into()),
    };
    if ops.len() >= MAX_OPS {
        return Err("IR1 function instruction limit".into());
    }
    ops.push(op);
    Ok(())
}

pub fn lower(source: &str) -> Result<Module, String> {
    let mut ast = super::parse::parse(source)?;
    super::check_deterministic_program(&mut ast)?;
    if !ast.record_templates.is_empty()
        || !ast.enum_templates.is_empty()
        || !ast.traits.is_empty()
        || !ast.trait_parents.is_empty()
        || !ast.static_methods.is_empty()
        || !ast.associated_types.is_empty()
        || !ast.impls.is_empty()
        || !ast.structs.is_empty()
        || !ast.enums.is_empty()
    {
        return Err("IR1 does not represent non-function declarations".into());
    }
    let mut fs = Vec::new();
    for f in &ast.functions {
        if f.ret != Type::Int
            || !f.type_params.is_empty()
            || !f.type_bounds.is_empty()
            || !f.bound_equalities.is_empty()
            || f.params.iter().any(|(t, _)| t != &Type::Int)
        {
            return Err(format!(
                "IR1 {}: expected a non-generic signed int signature",
                f.name
            ));
        }
        let [Stmt::Return(expr, range)] = f.body.as_slice() else {
            return Err(format!(
                "IR1 {}: expected exactly one return statement",
                f.name
            ));
        };
        let params: Vec<_> = f.params.iter().map(|(_, n)| n.clone()).collect();
        let mut ops = Vec::new();
        lower_expr(expr, &params, &mut ops)
            .map_err(|why| format!("{} at bytes {}..{}: {why}", f.name, range.start, range.end))?;
        fs.push(Function {
            name: f.name.clone(),
            params,
            span: (range.start, range.end),
            ops,
        });
    }
    fs.sort_by(|a, b| a.name.cmp(&b.name));
    let module = Module { functions: fs };
    module.validate()?;
    Ok(module)
}

pub fn decode(text: &str) -> Result<Module, String> {
    if text.len() > MAX_WIRE || !text.is_ascii() {
        return Err("IR1 invalid size or encoding".into());
    }
    let mut rows = text
        .strip_suffix('\n')
        .ok_or("IR1 missing final LF")?
        .split('\n');
    if rows.next() != Some(HEADER) {
        return Err("IR1 unknown header/version".into());
    }
    let mut fs = Vec::new();
    while let Some(header) = rows.next() {
        if fs.len() >= MAX_FUNCS {
            return Err("IR1 function count limit".into());
        }
        let mut words = header.split(' ');
        if words.next() != Some("fn") {
            return Err("IR1 expected function".into());
        }
        let name = words.next().ok_or("IR1 missing name")?.to_owned();
        let mut off = || {
            words
                .next()
                .ok_or("IR1 missing span")?
                .parse::<u32>()
                .map_err(|_| "IR1 invalid span")
        };
        let span = (off()?, off()?);
        let params: Vec<_> = words.take(MAX_PARAMS + 1).map(str::to_owned).collect();
        if params.len() > MAX_PARAMS {
            return Err("IR1 parameter limit".into());
        }
        let mut ops = Vec::new();
        loop {
            let row = rows.next().ok_or("IR1 unterminated function")?;
            if row == "end" {
                break;
            }
            if ops.len() >= MAX_OPS {
                return Err("IR1 function instruction limit".into());
            }
            let op = match row {
                "add" => Op::Add,
                "sub" => Op::Sub,
                "mul" => Op::Mul,
                "neg" => Op::Neg,
                _ if row.starts_with("arg ") => {
                    Op::Arg(row[4..].parse().map_err(|_| "IR1 bad arg")?)
                }
                _ if row.starts_with("const ") => {
                    Op::Const(row[6..].parse().map_err(|_| "IR1 bad constant")?)
                }
                _ => return Err("IR1 unknown instruction".into()),
            };
            ops.push(op);
        }
        fs.push(Function {
            name,
            params,
            span,
            ops,
        });
    }
    let m = Module { functions: fs };
    m.validate()?;
    if m.encode() != text {
        return Err("IR1 noncanonical encoding".into());
    }
    Ok(m)
}
