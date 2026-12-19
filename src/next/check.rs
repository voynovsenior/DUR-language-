use super::{ast::*, builtins};
use std::collections::{BTreeMap, BTreeSet};

const RESERVED: &str = "main Bytes Json IntVec import module pub private const mut auto static struct enum trait impl if else match for while loop break continue return true false void never own ref move async await spawn extern unsafe pure deterministic contract state type as in where self super int uint bool char string byte int8 int16 int32 int64 int128 uint8 uint16 uint32 uint64 uint128 uint256 float32 float64";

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

fn numeric(t: &Type) -> bool {
    matches!(t, Type::Int | Type::Float)
}

fn scalar(t: &Type) -> bool {
    numeric(t) || *t == Type::Bool
}

fn require_numeric(t: &Type, at: &str) -> Result<(), String> {
    if !numeric(t) {
        return Err(format!(
            "type mismatch in {at}: expected int or float64, found {t:?}"
        ));
    }
    Ok(())
}

fn leaf_cells(ty: &Type) -> Option<usize> {
    match ty {
        Type::Int
        | Type::Float
        | Type::Bool
        | Type::Bytes
        | Type::Text
        | Type::Json
        | Type::IntVec => Some(1),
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
            _ => Err("arrays need 1..=64 int, float64 or bool elements".into()),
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
            Expr::Float(value) if value.is_finite() => Type::Float,
            Expr::Float(_) => return Err("float64 literal must be finite".into()),
            Expr::Bool(_) => Type::Bool,
            Expr::Text(_) => Type::Text,
            Expr::Name(n) => self.lookup(n)?.ty.clone(),
            Expr::Array(values) => {
                if values.is_empty() || values.len() > 64 {
                    return Err("array literal needs 1..=64 elements".into());
                }
                let first = self.expr(&values[0])?;
                if !scalar(&first) {
                    return Err("array elements must be int, float64 or bool".into());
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
                let t = self.expr(value)?;
                match op {
                    Unary::Neg => require_numeric(&t, "unary minus")?,
                    Unary::Not => require(&t, &Type::Bool, "logical negation")?,
                }
                t
            }
            Expr::Binary(op, a, b) => {
                let left = self.expr(a)?;
                let right = self.expr(b)?;
                require(&right, &left, "binary operator right operand")?;
                match op {
                    Add | Sub | Mul | Div | Rem => {
                        require_numeric(&left, "arithmetic")?;
                        left
                    }
                    Lt | Le | Gt | Ge => {
                        require_numeric(&left, "comparison")?;
                        Type::Bool
                    }
                    And | Or => {
                        require(&left, &Type::Bool, "logical operator")?;
                        Type::Bool
                    }
                    Eq | Ne if scalar(&left) => Type::Bool,
                    Eq | Ne => return Err("equality is only supported for scalar values".into()),
                }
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
                        require_numeric(&var.ty, "compound assignment")?;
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
                        require_numeric(item, "compound assignment")?;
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
                    "structure field {}.{f} must be scalar, a runtime handle or a scalar array",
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

#[cfg(test)]
mod tests {
    use super::*;

    fn checker() -> Checker<'static> {
        Checker {
            structs: BTreeMap::new(),
            funcs: BTreeMap::new(),
            scopes: vec![BTreeMap::new()],
            loops: 0,
            frame_cells: 0,
        }
    }

    fn name(n: &str) -> Expr {
        Expr::Name(n.into())
    }

    #[test]
    fn arithmetic_and_comparisons_require_identical_numeric_operands() {
        use Binary::*;
        let mut c = checker();
        let types = [
            ("i", Type::Int),
            ("f", Type::Float),
            ("b", Type::Bool),
            ("v", Type::IntVec),
            ("s", Type::Text),
            ("a", Type::Array(Box::new(Type::Float), 2)),
        ];
        for (n, t) in &types {
            c.define(n, t, false).unwrap();
        }
        for (x, xt) in &types {
            for (y, yt) in &types {
                for op in [Add, Sub, Mul, Div, Rem, Lt, Le, Gt, Ge, Eq, Ne, And, Or] {
                    let result = c.expr(&Expr::Binary(op, Box::new(name(x)), Box::new(name(y))));
                    let expected = match op {
                        _ if xt != yt => None,
                        Add | Sub | Mul | Div | Rem if matches!(xt, Type::Int | Type::Float) => {
                            Some(xt.clone())
                        }
                        Lt | Le | Gt | Ge if matches!(xt, Type::Int | Type::Float) => {
                            Some(Type::Bool)
                        }
                        Eq | Ne if matches!(xt, Type::Bool | Type::Int | Type::Float) => {
                            Some(Type::Bool)
                        }
                        And | Or if *xt == Type::Bool => Some(Type::Bool),
                        _ => None,
                    };
                    assert_eq!(result.ok(), expected, "{xt:?} {op:?} {yt:?}");
                }
            }
        }
        for (n, t) in &types {
            assert_eq!(
                c.expr(&Expr::Unary(Unary::Not, Box::new(name(n)))).ok(),
                (*t == Type::Bool).then_some(Type::Bool)
            );
            assert_eq!(
                c.expr(&Expr::Unary(Unary::Neg, Box::new(name(n)))).ok(),
                matches!(t, Type::Float | Type::Int).then(|| t.clone())
            );
        }
    }

    #[test]
    fn nonfinite_literals_are_rejected_even_for_ast_callers() {
        let c = checker();
        for n in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            assert!(c.expr(&Expr::Float(n)).is_err());
        }
        for n in [0.0, -0.0, f64::MAX, f64::MIN_POSITIVE] {
            assert_eq!(c.expr(&Expr::Float(n)).unwrap(), Type::Float);
        }
    }

    #[test]
    fn float_arrays_keep_size_index_and_element_type_checks() {
        let mut c = checker();
        let array = Type::Array(Box::new(Type::Float), 2);
        assert_eq!(c.cells(&array).unwrap(), 2);
        assert_eq!(
            c.expr(&Expr::Array(vec![Expr::Float(0.0), Expr::Float(-1.0)]))
                .unwrap(),
            array
        );
        assert!(c
            .expr(&Expr::Array(vec![Expr::Float(1.0), Expr::Int(1)]))
            .is_err());
        assert!(c.cells(&Type::Array(Box::new(Type::Float), 65)).is_err());
        assert_eq!(c.cells(&Type::IntVec).unwrap(), 1);
        assert!(c.cells(&Type::Array(Box::new(Type::IntVec), 2)).is_err());
        assert!(c.define("IntVec", &Type::Int, false).is_err());
        c.define("a", &array, true).unwrap();
        assert_eq!(
            c.expr(&Expr::Index(Box::new(name("a")), Box::new(Expr::Int(0))))
                .unwrap(),
            Type::Float
        );
        assert!(c
            .expr(&Expr::Index(
                Box::new(name("a")),
                Box::new(Expr::Float(0.0))
            ))
            .is_err());
    }

    #[test]
    fn compound_assignments_preserve_float_type_and_mutability() {
        fn assignments(op: AssignOp, value: fn() -> Expr) -> Vec<Stmt> {
            vec![
                Stmt::Assign {
                    name: "x".into(),
                    op,
                    value: value(),
                },
                Stmt::AssignIndex {
                    name: "a".into(),
                    op,
                    index: Expr::Int(0),
                    value: value(),
                },
            ]
        }
        for op in [
            AssignOp::Add,
            AssignOp::Sub,
            AssignOp::Mul,
            AssignOp::Div,
            AssignOp::Rem,
        ] {
            for (mutable, make, accept) in [
                (true, (|| Expr::Float(1.0)) as fn() -> Expr, true),
                (true, || Expr::Int(1), false),
                (false, || Expr::Float(1.0), false),
            ] {
                for stmt in assignments(op, make) {
                    let stmts = [stmt];
                    let mut c = Checker {
                        structs: BTreeMap::new(),
                        funcs: BTreeMap::new(),
                        scopes: vec![BTreeMap::new()],
                        loops: 0,
                        frame_cells: 0,
                    };
                    c.define("x", &Type::Float, mutable).unwrap();
                    c.define("a", &Type::Array(Box::new(Type::Float), 1), mutable)
                        .unwrap();
                    assert_eq!(
                        c.body(&stmts, &Type::Int).is_ok(),
                        accept,
                        "{op:?} {mutable} {stmts:?}"
                    );
                }
            }
        }
    }
}
