use super::{ast::*, builtins};
use std::collections::{BTreeMap, BTreeSet};

const RESERVED: &str = "main Bytes Json import module pub private const mut auto static struct enum trait impl if else match for while loop break continue return true false void never own ref move async await spawn extern unsafe pure deterministic contract state type as in where self super int uint bool char string byte int8 int16 int32 int64 int128 uint8 uint16 uint32 uint64 uint128 uint256 float32 float64";

fn name_ok(name: &str, entry: bool) -> Result<(), String> {
    let mut bytes = name.bytes();
    let valid = bytes
        .next()
        .is_some_and(|b| b.is_ascii_alphabetic() || b == b'_')
        && bytes.all(|b| b.is_ascii_alphanumeric() || b == b'_');
    if !valid
        || (RESERVED.split_ascii_whitespace().any(|w| w == name) && !(entry && name == "main"))
    {
        return Err(format!("invalid or reserved name: {name}"));
    }
    Ok(())
}

#[derive(Clone)]
struct Binding {
    ty: Type,
    mutable: bool,
}

struct Checker<'a> {
    structs: BTreeMap<&'a str, &'a StructDef>,
    funcs: BTreeMap<&'a str, &'a Function>,
    scopes: Vec<BTreeMap<&'a str, Binding>>,
    loops: usize,
    frame_cells: usize,
}

fn scalar(t: &Type) -> bool {
    matches!(t, Type::Int | Type::Bool)
}

fn leaf_cells(ty: &Type) -> Option<usize> {
    match ty {
        Type::Int | Type::Bool | Type::Bytes | Type::Text | Type::Json => Some(1),
        Type::Array(inner, n) if scalar(inner) && (1..=64).contains(n) => Some(*n),
        _ => None,
    }
}

fn require(actual: &Type, expected: &Type, at: &str) -> Result<(), String> {
    if actual != expected {
        return Err(format!(
            "type mismatch in {at}: expected {expected:?}, found {actual:?}"
        ));
    }
    Ok(())
}

impl<'a> Checker<'a> {
    fn ty(&self, t: &Type) -> Result<(), String> {
        self.cells(t)?;
        Ok(())
    }

    fn cells(&self, t: &Type) -> Result<usize, String> {
        if let Some(size) = leaf_cells(t) {
            return Ok(size);
        }
        match t {
            Type::Named(name) => {
                let def = self
                    .structs
                    .get(name.as_str())
                    .ok_or_else(|| format!("unknown type: {name}"))?;
                Ok(def
                    .fields
                    .iter()
                    .map(|(field, _)| leaf_cells(field).unwrap_or_default())
                    .sum::<usize>()
                    .max(1))
            }
            _ => Err("arrays need 1..=64 int or bool elements".into()),
        }
    }

    fn lookup(&self, name: &str) -> Result<&Binding, String> {
        self.scopes
            .iter()
            .rev()
            .find_map(|s| s.get(name))
            .ok_or_else(|| format!("unknown variable: {name}"))
    }

    fn define(&mut self, n: &'a str, ty: &Type, mutable: bool) -> Result<(), String> {
        name_ok(n, false)?;
        self.frame_cells += self.cells(ty)?;
        if self.frame_cells > 512 {
            return Err("function binding capacity exceeded (512 scalar cells)".into());
        }
        let scope = self
            .scopes
            .last_mut()
            .expect("checker enters a scope before binding");
        if scope.contains_key(n) {
            return Err(format!("duplicate local or parameter: {n}"));
        }
        scope.insert(
            n,
            Binding {
                ty: ty.clone(),
                mutable,
            },
        );
        Ok(())
    }

    fn expr(&self, exp: &Expr) -> Result<Type, String> {
        use Binary::*;
        Ok(match exp {
            Expr::Int(_) => Type::Int,
            Expr::Bool(_) => Type::Bool,
            Expr::Text(_) => Type::Text,
            Expr::Name(n) => self.lookup(n)?.ty.clone(),
            Expr::Array(values) => {
                if values.is_empty() || values.len() > 64 {
                    return Err("array literal needs 1..=64 elements".into());
                }
                let first = self.expr(&values[0])?;
                if !scalar(&first) {
                    return Err("array elements must be int or bool".into());
                }
                for v in &values[1..] {
                    require(&self.expr(v)?, &first, "array element")?;
                }
                Type::Array(Box::new(first), values.len())
            }
            Expr::Index(array, index) => {
                let Type::Array(item, _) = self.expr(array)? else {
                    return Err("indexing requires an array".into());
                };
                require(&self.expr(index)?, &Type::Int, "array index")?;
                *item
            }
            Expr::Unary(op, value) => {
                let t = match op {
                    Unary::Neg => Type::Int,
                    Unary::Not => Type::Bool,
                };
                require(&self.expr(value)?, &t, "unary operator")?;
                t
            }
            Expr::Binary(op, a, b) => {
                let left = self.expr(a)?;
                let right = self.expr(b)?;
                let (t, out) = match op {
                    Add | Sub | Mul | Div | Rem => (Type::Int, Type::Int),
                    Lt | Le | Gt | Ge => (Type::Int, Type::Bool),
                    And | Or => (Type::Bool, Type::Bool),
                    Eq | Ne if scalar(&left) => (left.clone(), Type::Bool),
                    Eq | Ne => return Err("equality is only supported for scalar values".into()),
                };
                require(&left, &t, "binary operator left operand")?;
                require(&right, &t, "binary operator right operand")?;
                out
            }
            Expr::Call(name, args) => {
                if name == "main" {
                    return Err("main is the entry point, not a callable function".into());
                }
                if self
                    .scopes
                    .iter()
                    .rev()
                    .any(|s| s.contains_key(name.as_str()))
                {
                    return Err(format!("local binding is not callable: {name}"));
                }
                if let Some(builtin) = builtins::resolve(name) {
                    if args.len() != builtin.args.len() {
                        return Err(format!(
                            "wrong number of arguments for {name}: expected {}, found {}",
                            builtin.args.len(),
                            args.len()
                        ));
                    }
                    for (i, (arg, t)) in args.iter().zip(builtin.args).enumerate() {
                        require(&self.expr(arg)?, t, &format!("{name} argument {}", i + 1))?;
                    }
                    return Ok(builtin.out);
                }
                let f = self
                    .funcs
                    .get(name.as_str())
                    .ok_or_else(|| format!("unknown function: {name}"))?;
                if args.len() != f.params.len() {
                    return Err(format!(
                        "wrong number of arguments for {name}: expected {}, found {}",
                        f.params.len(),
                        args.len()
                    ));
                }
                for (arg, (t, arg_name)) in args.iter().zip(&f.params) {
                    require(&self.expr(arg)?, t, &format!("{name} argument {arg_name}"))?;
                }
                f.ret.clone()
            }
            Expr::Record(name, entries) => {
                let def = self
                    .structs
                    .get(name.as_str())
                    .ok_or_else(|| format!("unknown structure: {name}"))?;
                let mut seen = BTreeSet::new();
                for (key, value) in entries {
                    if !seen.insert(key.as_str()) {
                        return Err(format!("duplicate field {name}.{key}"));
                    }
                    let (t, _) = def
                        .fields
                        .iter()
                        .find(|(_, n)| n == key)
                        .ok_or_else(|| format!("unknown field {name}.{key}"))?;
                    require(&self.expr(value)?, t, &format!("initializer {name}.{key}"))?;
                }
                for (_, key) in &def.fields {
                    if !seen.contains(key.as_str()) {
                        return Err(format!("missing field {name}.{key}"));
                    }
                }
                Type::Named(name.clone())
            }
            Expr::Field(object, field) => {
                let Type::Named(name) = self.expr(object)? else {
                    return Err(format!("field {field} requires a structure"));
                };
                let def = self
                    .structs
                    .get(name.as_str())
                    .ok_or_else(|| format!("unknown structure: {name}"))?;
                def.fields
                    .iter()
                    .find(|(_, n)| n == field)
                    .map(|(t, _)| t.clone())
                    .ok_or_else(|| format!("unknown field {name}.{field}"))?
            }
        })
    }

    fn block(&mut self, block: &'a [Stmt], returns: &Type) -> Result<bool, String> {
        self.scopes.push(BTreeMap::new());
        let res = self.body(block, returns);
        self.scopes.pop();
        res
    }

    fn body(&mut self, block: &'a [Stmt], returns: &Type) -> Result<bool, String> {
        let mut guaranteed_return = false;
        for stmt in block {
            let yes = match stmt {
                Stmt::Let {
                    mutable,
                    ty,
                    name,
                    value,
                } => {
                    self.ty(ty)?;
                    require(&self.expr(value)?, ty, &format!("initializer {name}"))?;
                    self.define(name, ty, *mutable)?;
                    false
                }
                Stmt::Assign { name, op, value } => {
                    let var = self.lookup(name)?;
                    if !var.mutable {
                        return Err(format!("assignment to immutable binding: {name}"));
                    }
                    if *op != AssignOp::Set {
                        require(&var.ty, &Type::Int, "compound assignment")?;
                    }
                    require(
                        &self.expr(value)?,
                        &var.ty,
                        &format!("assignment to {name}"),
                    )?;
                    false
                }
                Stmt::AssignIndex {
                    name,
                    index,
                    op,
                    value,
                } => {
                    let var = self.lookup(name)?;
                    if !var.mutable {
                        return Err(format!("assignment to immutable binding: {name}"));
                    }
                    let Type::Array(item, _) = &var.ty else {
                        return Err("indexed assignment requires an array".into());
                    };
                    require(&self.expr(index)?, &Type::Int, "array index")?;
                    if *op != AssignOp::Set {
                        require(item, &Type::Int, "compound assignment")?;
                    }
                    require(&self.expr(value)?, item, "array assignment")?;
                    false
                }
                Stmt::Return(exp) => {
                    require(&self.expr(exp)?, returns, "return")?;
                    true
                }
                Stmt::If { cond, yes, no } => {
                    require(&self.expr(cond)?, &Type::Bool, "if condition")?;
                    let a = self.block(yes, returns)?;
                    let b = self.block(no, returns)?;
                    a && b
                }
                Stmt::While { cond, body } => {
                    require(&self.expr(cond)?, &Type::Bool, "while condition")?;
                    self.loops += 1;
                    let result = self.block(body, returns);
                    self.loops -= 1;
                    result?;
                    false // Conservative: the condition might be false before the first iteration.
                }
                Stmt::Block(body) => self.block(body, returns)?,
                Stmt::Break | Stmt::Continue => {
                    if self.loops == 0 {
                        return Err("break or continue outside a loop".into());
                    }
                    false
                }
            };
            guaranteed_return |= yes;
        }
        Ok(guaranteed_return)
    }
}

pub fn check(p: &Program) -> Result<(), String> {
    let mut c = Checker {
        structs: BTreeMap::new(),
        funcs: BTreeMap::new(),
        scopes: Vec::new(),
        loops: 0,
        frame_cells: 0,
    };
    for s in &p.structs {
        name_ok(&s.name, false)?;
        if c.structs.insert(&s.name, s).is_some() {
            return Err(format!("duplicate structure: {}", s.name));
        }
        let mut seen = BTreeSet::new();
        let mut cells = 0;
        for (t, f) in &s.fields {
            name_ok(f, false)?;
            cells += leaf_cells(t).ok_or_else(|| {
                format!(
                    "structure field {}.{f} must be scalar or a scalar array",
                    s.name
                )
            })?;
            if s.fields.len() > 32 || cells > 256 {
                return Err(format!(
                    "structure {} exceeds 32 fields or 256 scalar cells",
                    s.name
                ));
            }
            if !seen.insert(f) {
                return Err(format!("duplicate field declaration {}.{f}", s.name));
            }
        }
    }
    for f in &p.functions {
        name_ok(&f.name, true)?;
        if builtins::resolve(&f.name).is_some() {
            return Err(format!("function name reserved by runtime: {}", f.name));
        }
        if c.structs.contains_key(f.name.as_str()) || c.funcs.insert(&f.name, f).is_some() {
            return Err(format!("duplicate top-level name: {}", f.name));
        }
    }
    let entry = c.funcs.get("main").ok_or("missing int main()")?;
    if entry.ret != Type::Int || !entry.params.is_empty() {
        return Err("entry point must be int main() or int64 main()".into());
    }
    for f in &p.functions {
        (|| {
            c.ty(&f.ret)?;
            c.frame_cells = 0;
            c.scopes.push(BTreeMap::new());
            for (ty, name) in &f.params {
                c.ty(ty)?;
                c.define(name, ty, false)?;
            }
            let definite = c.body(&f.body, &f.ret)?;
            c.scopes.pop();
            if !definite {
                return Err(
                    "not all paths provably return (a while loop alone does not count)".into(),
                );
            }
            Ok(())
        })()
        .map_err(|msg: String| format!("{}: {msg}", f.name))?;
    }
    Ok(())
}
