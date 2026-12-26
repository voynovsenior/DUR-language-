//! Explicit typed Genesis IR8 profile. Legacy IR1–7 are not modified.
//! Pure signed i64 and Bool values; no truthiness, mutable locals, joins,
//! loops or generic/native ABI claims. All functions return explicitly.
use super::ast::{Binary, Expr, Stmt, Type, Unary};
use std::collections::BTreeSet;
use std::fmt::Write as _;
use std::rc::Rc;

const HEADER: &str = "DURIR 8 i64-bool-checked";
const MAX_BRANCH_DEPTH: usize = 16;
const MAX_CALL_DEPTH: usize = 32;
const MAX_EXPANDED_OPS: usize = 65536;
const MAX_WIRE: usize = 262_144;
const MAX_FUNCS: usize = 128;
const MAX_OPS: usize = 4096;
const MAX_PARAMS: usize = 16;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ScalarType {
    Int,
    Bool,
}
impl ScalarType {
    pub fn tag(self) -> &'static str {
        match self {
            Self::Int => "i64",
            Self::Bool => "bool",
        }
    }
    fn parse(tag: &str) -> Result<Self, String> {
        match tag {
            "i64" => Ok(Self::Int),
            "bool" => Ok(Self::Bool),
            _ => Err("IR8 unsupported type tag".into()),
        }
    }
    fn source(ty: &Type) -> Result<Self, String> {
        match ty {
            Type::Int => Ok(Self::Int),
            Type::Bool => Ok(Self::Bool),
            _ => Err("IR8 expected int or bool".into()),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Module {
    pub functions: Vec<Function>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Function {
    pub name: String,
    pub params: Vec<(String, ScalarType)>,
    pub ret: ScalarType,
    pub span: (u32, u32),
    pub ops: Vec<Op>,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Op {
    Arg(usize),
    Const(i64),
    Bool(bool),
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    BitAnd,
    BitOr,
    BitXor,
    BitNot,
    Shl,
    Shr,
    Neg,
    Not,
    Bind(usize),
    Local(usize),
    Call(usize),
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    BranchFalse(usize),
    Ret,
}

fn name_ok(s: &str, function: bool) -> bool {
    s.len() <= 128
        && super::check::name_ok(s, function).is_ok()
        && (!function || super::builtins::resolve(s).is_none())
}

// Canonical preorder tree, every leaf explicit Ret. Branch conditions may
// be any typed Bool-producing expression, not just comparisons.
fn terminal_shape(ops: &[Op], start: usize, end: usize, depth: usize) -> Result<(), String> {
    for pc in start..end {
        match ops[pc] {
            Op::Ret if pc > start && pc + 1 == end => return Ok(()),
            Op::BranchFalse(target)
                if depth < MAX_BRANCH_DEPTH && pc > start && pc + 1 < target && target < end =>
            {
                terminal_shape(ops, pc + 1, target, depth + 1)?;
                return terminal_shape(ops, target, end, depth + 1);
            }
            Op::Ret | Op::BranchFalse(_) => break,
            _ => {}
        }
    }
    Err("IR8 malformed terminal tree or branch-depth limit exceeded".into())
}
fn pop(stack: &mut Vec<ScalarType>, expected: ScalarType) -> Result<(), String> {
    if stack.pop() == Some(expected) {
        Ok(())
    } else {
        Err("IR8 typed operand mismatch or underflow".into())
    }
}

impl Module {
    pub fn validate(&self) -> Result<(), String> {
        use ScalarType::{Bool, Int};
        if self.functions.is_empty() || self.functions.len() > MAX_FUNCS {
            return Err("IR8 function count out of range".into());
        }
        let mut previous: Option<&str> = None;
        let mut main = false;
        for f in &self.functions {
            if !name_ok(&f.name, true) || previous.is_some_and(|p| p >= f.name.as_str()) {
                return Err("IR8 invalid, duplicate or unordered function name".into());
            }
            previous = Some(&f.name);
            if f.span.0 >= f.span.1 || f.span.1 > 65_536 {
                return Err("IR8 invalid source range".into());
            }
            let mut seen = BTreeSet::new();
            if f.params.len() > MAX_PARAMS
                || f.params
                    .iter()
                    .any(|(n, _)| !name_ok(n, false) || !seen.insert(n))
            {
                return Err("IR8 invalid or duplicate parameter".into());
            }
            if f.name == "main" {
                main = true;
                if !f.params.is_empty() || f.ret != Int {
                    return Err("IR8 main must be nullary int".into());
                }
            }
            if f.ops.len() > MAX_OPS {
                return Err("IR8 function instruction limit".into());
            }
            terminal_shape(&f.ops, 0, f.ops.len(), 0)?;
            let first_branch = f.ops.iter().position(|op| matches!(op, Op::BranchFalse(_)));
            let mut stack = Vec::new();
            let mut locals = Vec::new();
            for (pc, op) in f.ops.iter().enumerate() {
                match *op {
                    Op::Arg(i) => stack.push(f.params.get(i).ok_or("IR8 bad argument index")?.1),
                    Op::Const(_) => stack.push(Int),
                    Op::Bool(_) => stack.push(Bool),
                    Op::Bind(i)
                        if i == locals.len()
                            && stack.len() == 1
                            && first_branch.is_none_or(|b| pc < b) =>
                    {
                        locals.push(stack.pop().expect("single stack value"));
                    }
                    Op::Bind(_) => return Err("IR8 invalid root immutable binding".into()),
                    Op::Local(i) => stack.push(*locals.get(i).ok_or("IR8 unknown local slot")?),
                    Op::Call(i) => {
                        let callee = self.functions.get(i).ok_or("IR8 unknown callee")?;
                        if callee.name == "main" {
                            return Err("IR8 cannot call main".into());
                        }
                        for &(_, ty) in callee.params.iter().rev() {
                            pop(&mut stack, ty)?;
                        }
                        stack.push(callee.ret);
                    }
                    Op::Add
                    | Op::Sub
                    | Op::Mul
                    | Op::Div
                    | Op::Rem
                    | Op::BitAnd
                    | Op::BitOr
                    | Op::BitXor
                    | Op::Shl
                    | Op::Shr => {
                        pop(&mut stack, Int)?;
                        pop(&mut stack, Int)?;
                        stack.push(Int);
                    }
                    Op::Neg | Op::BitNot => {
                        pop(&mut stack, Int)?;
                        stack.push(Int);
                    }
                    Op::Not => {
                        pop(&mut stack, Bool)?;
                        stack.push(Bool);
                    }
                    Op::Eq | Op::Ne => {
                        let right = stack.pop().ok_or("IR8 equality operand underflow")?;
                        pop(&mut stack, right)?;
                        stack.push(Bool);
                    }
                    Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                        pop(&mut stack, Int)?;
                        pop(&mut stack, Int)?;
                        stack.push(Bool);
                    }
                    Op::BranchFalse(_) => {
                        if stack.as_slice() != [Bool] {
                            return Err("IR8 branch requires exactly one Bool".into());
                        }
                        stack.clear();
                    }
                    Op::Ret => {
                        if stack.as_slice() != [f.ret] {
                            return Err("IR8 return requires exactly declared type".into());
                        }
                        stack.clear();
                    }
                }
            }
            if !stack.is_empty() {
                return Err("IR8 residual operand stack".into());
            }
        }
        if !main {
            return Err("IR8 missing main".into());
        }
        let mut state = vec![None; self.functions.len()];
        let mut active = vec![false; self.functions.len()];
        for i in 0..self.functions.len() {
            self.call_cost(i, &mut state, &mut active)?;
        }
        if self.encode().len() > MAX_WIRE {
            return Err("IR8 size limit".into());
        }
        Ok(())
    }

    fn call_cost(
        &self,
        i: usize,
        memo: &mut [Option<(usize, usize)>],
        active: &mut [bool],
    ) -> Result<(usize, usize), String> {
        if let Some(value) = memo[i] {
            return Ok(value);
        }
        if active[i] {
            return Err("IR8 recursive call graph".into());
        }
        active[i] = true;
        let mut cost = self.functions[i].ops.len();
        let mut depth = 1;
        for op in &self.functions[i].ops {
            if let Op::Call(callee) = *op {
                let (subcost, subdepth) = self.call_cost(callee, memo, active)?;
                cost = cost
                    .checked_add(subcost)
                    .ok_or("IR8 expanded cost overflow")?;
                depth = depth.max(subdepth + 1);
                if cost > MAX_EXPANDED_OPS || depth > MAX_CALL_DEPTH {
                    return Err("IR8 expanded call budget exceeded".into());
                }
            }
        }
        active[i] = false;
        memo[i] = Some((cost, depth));
        Ok((cost, depth))
    }

    /// Canonical serialization of an admitted typed module.
    pub fn encode(&self) -> String {
        let mut out = String::from(HEADER);
        out.push('\n');
        for f in &self.functions {
            write!(
                out,
                "fn {} {} {} {}",
                f.name,
                f.span.0,
                f.span.1,
                f.ret.tag()
            )
            .unwrap();
            for (name, ty) in &f.params {
                write!(out, " {name}:{}", ty.tag()).unwrap();
            }
            out.push('\n');
            for op in &f.ops {
                match *op {
                    Op::Arg(i) => writeln!(out, "arg {i}").unwrap(),
                    Op::Const(i) => writeln!(out, "const {i}").unwrap(),
                    Op::Bool(b) => writeln!(out, "bool {b}").unwrap(),
                    Op::Bind(i) => writeln!(out, "bind {i}").unwrap(),
                    Op::Local(i) => writeln!(out, "local {i}").unwrap(),
                    Op::Call(i) => writeln!(out, "call {i}").unwrap(),
                    Op::BranchFalse(i) => writeln!(out, "brfalse {i}").unwrap(),
                    fixed => {
                        let tag = match fixed {
                            Op::Add => "add",
                            Op::Sub => "sub",
                            Op::Mul => "mul",
                            Op::Div => "div",
                            Op::Rem => "rem",
                            Op::BitAnd => "bitand",
                            Op::BitOr => "bitor",
                            Op::BitXor => "bitxor",
                            Op::BitNot => "bitnot",
                            Op::Shl => "shl",
                            Op::Shr => "shr",
                            Op::Neg => "neg",
                            Op::Not => "not",
                            Op::Eq => "eq",
                            Op::Ne => "ne",
                            Op::Lt => "lt",
                            Op::Le => "le",
                            Op::Gt => "gt",
                            Op::Ge => "ge",
                            Op::Ret => "ret",
                            _ => unreachable!(),
                        };
                        writeln!(out, "{tag}").unwrap();
                    }
                }
            }
            out.push_str("end\n");
        }
        out
    }
}

pub fn decode(text: &str) -> Result<Module, String> {
    if text.len() > MAX_WIRE || !text.is_ascii() {
        return Err("IR8 size or encoding limit".into());
    }
    let mut rows = text
        .strip_suffix('\n')
        .ok_or("IR8 missing final LF")?
        .split('\n');
    if rows.next() != Some(HEADER) {
        return Err("IR8 unknown header/version".into());
    }
    let mut functions = Vec::new();
    while let Some(header) = rows.next() {
        if functions.len() >= MAX_FUNCS {
            return Err("IR8 function count limit".into());
        }
        let mut words = header.split(' ');
        if words.next() != Some("fn") {
            return Err("IR8 expected function".into());
        }
        let name = words.next().ok_or("IR8 missing name")?.to_owned();
        let mut offset = || {
            words
                .next()
                .ok_or("IR8 missing span")?
                .parse::<u32>()
                .map_err(|_| "IR8 invalid span")
        };
        let span = (offset()?, offset()?);
        let ret = ScalarType::parse(words.next().ok_or("IR8 missing return type")?)?;
        let mut params = Vec::new();
        for word in words {
            if params.len() >= MAX_PARAMS {
                return Err("IR8 parameter limit".into());
            }
            let (n, t) = word.split_once(':').ok_or("IR8 expected typed parameter")?;
            params.push((n.to_owned(), ScalarType::parse(t)?));
        }
        let mut ops = Vec::new();
        loop {
            let row = rows.next().ok_or("IR8 unterminated function")?;
            if row == "end" {
                break;
            }
            if ops.len() >= MAX_OPS {
                return Err("IR8 function instruction limit".into());
            }
            let index = |prefix: &str| {
                row.strip_prefix(prefix)
                    .ok_or("IR8 bad opcode")?
                    .parse::<usize>()
                    .map_err(|_| "IR8 bad index")
            };
            let op = match row {
                "add" => Op::Add,
                "sub" => Op::Sub,
                "mul" => Op::Mul,
                "div" => Op::Div,
                "rem" => Op::Rem,
                "bitand" => Op::BitAnd,
                "bitor" => Op::BitOr,
                "bitxor" => Op::BitXor,
                "bitnot" => Op::BitNot,
                "shl" => Op::Shl,
                "shr" => Op::Shr,
                "neg" => Op::Neg,
                "not" => Op::Not,
                "eq" => Op::Eq,
                "ne" => Op::Ne,
                "lt" => Op::Lt,
                "le" => Op::Le,
                "gt" => Op::Gt,
                "ge" => Op::Ge,
                "ret" => Op::Ret,
                "bool true" => Op::Bool(true),
                "bool false" => Op::Bool(false),
                _ if row.starts_with("arg ") => Op::Arg(index("arg ")?),
                _ if row.starts_with("const ") => {
                    Op::Const(row[6..].parse().map_err(|_| "IR8 bad constant")?)
                }
                _ if row.starts_with("bind ") => Op::Bind(index("bind ")?),
                _ if row.starts_with("local ") => Op::Local(index("local ")?),
                _ if row.starts_with("call ") => Op::Call(index("call ")?),
                _ if row.starts_with("brfalse ") => Op::BranchFalse(index("brfalse ")?),
                _ => return Err("IR8 unknown instruction".into()),
            };
            ops.push(op);
        }
        functions.push(Function {
            name,
            params,
            ret,
            span,
            ops,
        });
    }
    let module = Module { functions };
    module.validate()?;
    if module.encode() != text {
        return Err("IR8 noncanonical encoding".into());
    }
    Ok(module)
}

// Share source continuations, with incremental expanded op and depth limits.
enum Terminal<'a> {
    Statement(&'a Stmt),
    BoolReturn(bool),
    Condition {
        expr: &'a Expr,
        yes: Rc<Terminal<'a>>,
        no: Rc<Terminal<'a>>,
    },
}
// A plain Boolean NOT is a real typed value operation, including when
// feeding a branch. Only a NOT of a lazy logical-condition tree needs a
// continuation swap because that tree has no materialized Boolean join.
fn lazy_tree(expr: &Expr) -> bool {
    match expr {
        Expr::Binary(Binary::And | Binary::Or, ..) => true,
        Expr::Unary(Unary::Not, inner) => lazy_tree(inner),
        _ => false,
    }
}
struct Lowerer<'a> {
    params: &'a [(String, ScalarType)],
    locals: Vec<String>,
    functions: &'a [&'a str],
    ops: Vec<Op>,
}
impl Lowerer<'_> {
    fn push(&mut self, op: Op) -> Result<(), String> {
        if self.ops.len() >= MAX_OPS {
            return Err("IR8 function instruction limit (expanded terminal tree)".into());
        }
        self.ops.push(op);
        Ok(())
    }
    fn expr(&mut self, expr: &Expr) -> Result<(), String> {
        let op = match expr {
            Expr::Int(i) => Op::Const(*i),
            Expr::Bool(b) => Op::Bool(*b),
            Expr::Name(name, _) => {
                if let Some(i) = self.locals.iter().rposition(|n| n == name) {
                    Op::Local(i)
                } else {
                    Op::Arg(
                        self.params
                            .iter()
                            .position(|(n, _)| n == name)
                            .ok_or("IR8 unknown binding")?,
                    )
                }
            }
            Expr::Call(name, args, _) => {
                let callee = self
                    .functions
                    .binary_search(&name.as_str())
                    .map_err(|_| "IR8 call must be a local function")?;
                for arg in args {
                    self.expr(arg)?;
                }
                Op::Call(callee)
            }
            Expr::Unary(op, value) => {
                self.expr(value)?;
                match op {
                    Unary::Neg => Op::Neg,
                    Unary::BitNot => Op::BitNot,
                    Unary::Not => Op::Not,
                }
            }
            Expr::Binary(bin, left, right) => {
                let op=match bin {
                    Binary::Add=>Op::Add,Binary::Sub=>Op::Sub,Binary::Mul=>Op::Mul,Binary::Div=>Op::Div,Binary::Rem=>Op::Rem,
                    Binary::BitAnd=>Op::BitAnd,Binary::BitOr=>Op::BitOr,Binary::BitXor=>Op::BitXor,Binary::Shl=>Op::Shl,Binary::Shr=>Op::Shr,
                    Binary::Eq=>Op::Eq,Binary::Ne=>Op::Ne,Binary::Lt=>Op::Lt,Binary::Le=>Op::Le,Binary::Gt=>Op::Gt,Binary::Ge=>Op::Ge,
                    Binary::And|Binary::Or=>return Err("IR8 lazy logical operators are admitted only directly in terminal conditions or Bool returns".into()),
                };
                self.expr(left)?;
                self.expr(right)?;
                op
            }
            _ => return Err("IR8 unsupported scalar expression".into()),
        };
        self.push(op)
    }

    fn terminal(&mut self, plan: &Terminal<'_>, depth: usize) -> Result<(), String> {
        match plan {
            Terminal::Statement(Stmt::Return(expr, _)) => {
                if lazy_tree(expr) {
                    // Materialize the final Bool only at terminal leaves; there
                    // is no join, eager evaluation or hidden temporary local.
                    return self.condition(
                        expr,
                        &Rc::new(Terminal::BoolReturn(true)),
                        &Rc::new(Terminal::BoolReturn(false)),
                        depth,
                        0,
                    );
                }
                self.expr(expr)?;
                self.push(Op::Ret)
            }
            Terminal::BoolReturn(value) => {
                self.push(Op::Bool(*value))?;
                self.push(Op::Ret)
            }
            Terminal::Statement(Stmt::If { cond, yes, no, .. }) => {
                let ([a], [b]) = (yes.as_slice(), no.as_slice()) else {
                    return Err("IR8 expected one terminal in each arm".into());
                };
                self.condition(
                    cond,
                    &Rc::new(Terminal::Statement(a)),
                    &Rc::new(Terminal::Statement(b)),
                    depth,
                    0,
                )
            }
            Terminal::Condition { expr, yes, no } => self.condition(expr, yes, no, depth, 0),
            _ => Err("IR8 expected terminal return or if/else".into()),
        }
    }
    fn condition<'src>(
        &mut self,
        expr: &'src Expr,
        yes: &Rc<Terminal<'src>>,
        no: &Rc<Terminal<'src>>,
        depth: usize,
        syntax_depth: usize,
    ) -> Result<(), String> {
        if depth >= MAX_BRANCH_DEPTH {
            return Err("IR8 branch-depth limit exceeded".into());
        }
        if syntax_depth > 64 {
            return Err("IR8 condition syntax depth limit exceeded".into());
        }
        match expr {
            Expr::Unary(Unary::Not, inner) if lazy_tree(inner) => {
                self.condition(inner, no, yes, depth, syntax_depth + 1)
            }
            Expr::Binary(Binary::And, left, right) => {
                let rhs = Rc::new(Terminal::Condition {
                    expr: right,
                    yes: Rc::clone(yes),
                    no: Rc::clone(no),
                });
                self.condition(left, &rhs, no, depth, syntax_depth + 1)
            }
            Expr::Binary(Binary::Or, left, right) => {
                let rhs = Rc::new(Terminal::Condition {
                    expr: right,
                    yes: Rc::clone(yes),
                    no: Rc::clone(no),
                });
                self.condition(left, yes, &rhs, depth, syntax_depth + 1)
            }
            _ => {
                self.expr(expr)?;
                let pc = self.ops.len();
                self.push(Op::BranchFalse(0))?;
                self.terminal(yes, depth + 1)?;
                self.ops[pc] = Op::BranchFalse(self.ops.len());
                self.terminal(no, depth + 1)
            }
        }
    }
}
fn terminal_span(stmt: &Stmt, depth: usize) -> Result<(u32, u32), String> {
    match stmt {
        Stmt::Return(_, r) => Ok((r.start, r.end)),
        Stmt::If {
            cond_range,
            yes,
            no,
            ..
        } if depth < MAX_BRANCH_DEPTH => {
            let ([_], [b]) = (yes.as_slice(), no.as_slice()) else {
                return Err("IR8 expected one terminal in each arm".into());
            };
            let (_, end) = terminal_span(b, depth + 1)?;
            Ok((cond_range.start, end))
        }
        Stmt::If { .. } => Err("IR8 branch-depth limit exceeded".into()),
        _ => Err("IR8 expected terminal return or if/else".into()),
    }
}

pub fn lower(source: &str) -> Result<Module, String> {
    let mut ast = super::parse::parse_genesis(source)?;
    super::genesis_typed_comptime::evaluate(&mut ast)?;
    lower_ast(ast)
}

pub(super) fn lower_ast(mut ast: super::ast::Program) -> Result<Module, String> {
    super::genesis_typed_match::flatten(&mut ast)?;
    super::genesis_typed_local_loans::flatten(&mut ast)?;
    super::genesis_typed_scope::flatten(&mut ast)?;
    super::genesis_typed_dynamic_range::flatten(&mut ast)?;
    if !ast.static_methods.is_empty() {
        // Resolve bounded generic receiver dispatch before static trait erasure.
        if ast.functions.iter().any(|f| !f.type_params.is_empty()) {
            super::genesis_typed_specialize::specialize(&mut ast)?;
        }
        super::genesis_typed_trait::lower(&mut ast)?;
    }
    super::genesis_typed_enum::flatten_standard(&mut ast)?;
    if !ast.enums.is_empty() {
        super::genesis_typed_enum::flatten(&mut ast)?;
    }
    if super::genesis_typed_loop::has_root(&ast) {
        if !ast.structs.is_empty() || super::genesis_typed_tuple::has_explicit_root(&ast) || super::genesis_typed_array::has_explicit_root(&ast) {
            return Err("IR8 literal range cannot combine with aggregate roots".into());
        }
        super::genesis_typed_loop::flatten(&mut ast)?;
    }
    if super::genesis_typed_join::has_join(&ast) {
        if !ast.structs.is_empty() || super::genesis_typed_tuple::has_explicit_root(&ast) || super::genesis_typed_array::has_explicit_root(&ast) {
            return Err("IR8 scalar join cannot combine with aggregate roots".into());
        }
        super::genesis_typed_join::flatten(&mut ast)?;
    }
    if super::genesis_typed_mutation::has_root(&ast) {
        if !ast.structs.is_empty() || super::genesis_typed_tuple::has_explicit_root(&ast) || super::genesis_typed_array::has_explicit_root(&ast) {
            return Err("IR8 linear scalar mutation cannot be combined with aggregate roots".into());
        }
        super::genesis_typed_mutation::flatten(&mut ast)?;
    }
    if super::genesis_typed_array::has_explicit_root(&ast) {
        if !ast.structs.is_empty() || super::genesis_typed_tuple::has_explicit_root(&ast) {
            return Err("IR8 array root bindings cannot be combined with record or tuple roots".into());
        }
        super::genesis_typed_array::flatten(&mut ast)?;
    }
    if !ast.structs.is_empty() {
        if super::genesis_typed_tuple::has_explicit_root(&ast) {
            return Err("IR8 record and tuple root bindings cannot be combined".into());
        }
        super::genesis_typed_record::flatten(&mut ast)?;
    }
    if super::genesis_typed_tuple::has_explicit_root(&ast) {
        super::genesis_typed_tuple::flatten(&mut ast)?;
    }
    // Explicit, bounded concrete scalar specialization has a separate original
    // generic admission gate. All resulting programs use the ordinary frontend.
    if ast.functions.iter().any(|f| !f.type_params.is_empty()) {
        super::genesis_typed_specialize::specialize(&mut ast)?;
    }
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
        return Err("IR8 does not represent non-function declarations".into());
    }
    if ast.functions.len() > MAX_FUNCS {
        return Err("IR8 function count limit".into());
    }
    let mut functions: Vec<_> = ast.functions.iter().map(|f| f.name.as_str()).collect();
    functions.sort_unstable();
    let mut fs = Vec::new();
    for f in &ast.functions {
        if !f.type_params.is_empty()
            || !f.type_bounds.is_empty()
            || !f.bound_equalities.is_empty()
            || f.return_borrow.is_some()
        {
            return Err("IR8 expected ordinary scalar function".into());
        }
        let ret = ScalarType::source(&f.ret)?;
        if f.params.len() > MAX_PARAMS {
            return Err("IR8 parameter limit".into());
        }
        let params = f
            .params
            .iter()
            .map(|(ty, name)| Ok((name.clone(), ScalarType::source(ty)?)))
            .collect::<Result<Vec<_>, String>>()?;
        let Some((terminal, prefix)) = f.body.split_last() else {
            return Err("IR8 expected final terminal".into());
        };
        let span = terminal_span(terminal, 0)?;
        let mut lowerer = Lowerer {
            params: &params,
            locals: Vec::new(),
            functions: &functions,
            ops: Vec::new(),
        };
        for stmt in prefix {
            match stmt {
                Stmt::Let {
                    mutable: false,
                    ty,
                    name,
                    value,
                    ..
                } => {
                    ScalarType::source(ty)?;
                    lowerer.expr(value)?;
                    lowerer.push(Op::Bind(lowerer.locals.len()))?;
                    lowerer.locals.push(name.clone());
                }
                _ => {
                    return Err(
                        "IR8 permits only immutable scalar bindings before a terminal".into(),
                    )
                }
            }
        }
        lowerer.terminal(&Terminal::Statement(terminal), 0)?;
        let ops = lowerer.ops;
        fs.push(Function {
            name: f.name.clone(),
            params,
            ret,
            span,
            ops,
        });
    }
    fs.sort_by(|a, b| a.name.cmp(&b.name));
    let module = Module { functions: fs };
    module.validate()?;
    Ok(module)
}
