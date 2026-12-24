//! Bounded, opt-in DUR 3.0 interchange profile. See ADR 0231.
use super::ast::{Binary, Expr, Program, Stmt, Type, Unary};
use std::collections::BTreeSet;
use std::fmt::Write as _;
use std::rc::Rc;

const HEADER: &str = "DURIR 1 i64-checked";
const HEADER2: &str = "DURIR 2 i64-checked";
const HEADER3: &str = "DURIR 3 i64-checked";
const HEADER4: &str = "DURIR 4 i64-checked";
const HEADER5: &str = "DURIR 5 i64-checked";
const HEADER6: &str = "DURIR 6 i64-checked";
const HEADER7: &str = "DURIR 7 i64-checked";
const MAX_BRANCH_DEPTH: usize = 16;
const MAX_CALL_DEPTH: usize = 32;
const MAX_EXPANDED_OPS: usize = 65536;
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
    /// Half-open UTF-8 byte offsets of the return expression, or for IR3/IR4
    /// the condition start through the final else return expression.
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
    Div,
    Rem,
    BitAnd,
    BitOr,
    BitXor,
    BitNot,
    Shl,
    Shr,
    Neg,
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

impl Op {
    fn comparison(self) -> bool {
        matches!(
            self,
            Self::Eq | Self::Ne | Self::Lt | Self::Le | Self::Gt | Self::Ge
        )
    }
    fn ir3(self) -> bool {
        self.comparison() || matches!(self, Self::BranchFalse(_) | Self::Ret)
    }
}

fn name_ok(s: &str, function: bool) -> bool {
    s.len() <= 128
        && super::check::name_ok(s, function).is_ok()
        && (!function || super::builtins::resolve(s).is_none())
}

/// Every interval is exactly one terminal subtree: no joins, fallthrough or
/// abandoned instructions. Each scan stops at its terminal, so the two
/// recursive calls visit disjoint, strictly smaller intervals.
fn terminal_shape(ops: &[Op], start: usize, end: usize, depth: usize) -> Result<(), String> {
    for pc in start..end {
        match ops[pc] {
            Op::Ret if pc > start && pc + 1 == end => return Ok(()),
            Op::BranchFalse(target)
                if depth < MAX_BRANCH_DEPTH
                    && pc > start
                    && ops[pc - 1].comparison()
                    && pc + 1 < target
                    && target < end =>
            {
                terminal_shape(ops, pc + 1, target, depth + 1)?;
                return terminal_shape(ops, target, end, depth + 1);
            }
            Op::Ret | Op::BranchFalse(_) => break,
            _ => {}
        }
    }
    Err("IR4 malformed terminal tree or branch-depth limit exceeded".into())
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
            let branch = f.ops.iter().position(|op| matches!(op, Op::BranchFalse(_)));
            if branch.is_some() {
                terminal_shape(&f.ops, 0, f.ops.len(), 0)?;
            } else if f.ops.iter().any(|op| op.ir3()) {
                return Err("IR3 unexpected comparison or return without branch".into());
            }
            let mut depth = 0usize;
            let mut locals = 0;
            let mut boolean = false;
            for (pc, op) in f.ops.iter().enumerate() {
                if boolean && !matches!(op, Op::BranchFalse(_)) {
                    return Err("IR3 expected Boolean branch consumer".into());
                }
                match op {
                    Op::Arg(i) if *i >= f.params.len() => {
                        return Err("IR1 bad argument index".into())
                    }
                    Op::Const(_) | Op::Arg(_) => depth += 1,
                    Op::Bind(i)
                        if *i == locals && depth == 1 && branch.is_none_or(|b| pc + 1 < b) =>
                    {
                        locals += 1;
                        depth = 0;
                    }
                    Op::Local(i) if *i < locals => depth += 1,
                    Op::Call(i) => {
                        let callee = self.functions.get(*i).ok_or("IR2 unknown callee")?;
                        if callee.name == "main" {
                            return Err("IR2 cannot call main".into());
                        }
                        let n = callee.params.len();
                        if depth < n {
                            return Err("IR2 missing call operands".into());
                        }
                        depth = depth - n + 1;
                    }
                    cmp if cmp.comparison()
                        && depth == 2
                        && matches!(f.ops.get(pc + 1), Some(Op::BranchFalse(_))) =>
                    {
                        depth = 0;
                        boolean = true;
                    }
                    Op::BranchFalse(_) if boolean && depth == 0 => {
                        boolean = false;
                    }
                    Op::Ret if depth == 1 && branch.is_some() => {
                        depth = 0;
                    }
                    Op::Neg | Op::BitNot if depth >= 1 => (),
                    Op::Add
                    | Op::Sub
                    | Op::Mul
                    | Op::Div
                    | Op::Rem
                    | Op::BitAnd
                    | Op::BitOr
                    | Op::BitXor
                    | Op::Shl
                    | Op::Shr
                        if depth >= 2 =>
                    {
                        depth -= 1
                    }
                    _ => return Err("IR1 operand stack underflow".into()),
                }
            }
            if depth != usize::from(branch.is_none()) || boolean {
                return Err("IR1 expected one result".into());
            }
        }
        if !main {
            return Err("IR1 missing main".into());
        }
        let mut state = vec![None; self.functions.len()];
        let mut active = vec![false; self.functions.len()];
        for i in 0..self.functions.len() {
            self.call_cost(i, &mut state, &mut active)?;
        }
        if self.encode().len() > MAX_WIRE {
            return Err("IR1 size limit".into());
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
            return Err("IR2 recursive call graph".into());
        }
        active[i] = true;
        let mut cost = self.functions[i].ops.len();
        let mut depth = 1;
        for op in &self.functions[i].ops {
            if let Op::Call(callee) = *op {
                let (subcost, subdepth) = self.call_cost(callee, memo, active)?;
                cost = cost
                    .checked_add(subcost)
                    .ok_or("IR2 expanded cost overflow")?;
                depth = depth.max(subdepth + 1);
                if cost > MAX_EXPANDED_OPS || depth > MAX_CALL_DEPTH {
                    return Err("IR2 expanded call budget exceeded".into());
                }
            }
        }
        active[i] = false;
        memo[i] = Some((cost, depth));
        Ok((cost, depth))
    }

    /// Canonical serialization for an admitted module (lower/decode).
    pub fn encode(&self) -> String {
        let extended = self
            .functions
            .iter()
            .flat_map(|f| &f.ops)
            .any(|op| matches!(op, Op::Bind(_) | Op::Local(_) | Op::Call(_)));
        let ir3 = self
            .functions
            .iter()
            .flat_map(|f| &f.ops)
            .any(|op| op.ir3());
        let ir4 = self.functions.iter().any(|f| {
            f.ops
                .iter()
                .filter(|op| matches!(op, Op::BranchFalse(_)))
                .nth(1)
                .is_some()
        });
        let ir5 = self
            .functions
            .iter()
            .flat_map(|f| &f.ops)
            .any(|op| matches!(op, Op::Div | Op::Rem));
        let ir6 = self
            .functions
            .iter()
            .flat_map(|f| &f.ops)
            .any(|op| matches!(op, Op::BitAnd | Op::BitOr | Op::BitXor | Op::BitNot));
        let ir7 = self
            .functions
            .iter()
            .flat_map(|f| &f.ops)
            .any(|op| matches!(op, Op::Shl | Op::Shr));
        let mut out = String::from(if ir7 {
            HEADER7
        } else if ir6 {
            HEADER6
        } else if ir5 {
            HEADER5
        } else if ir4 {
            HEADER4
        } else if ir3 {
            HEADER3
        } else if extended {
            HEADER2
        } else {
            HEADER
        });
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
                    Op::Div => out.push_str("div\n"),
                    Op::Rem => out.push_str("rem\n"),
                    Op::BitAnd => out.push_str("bitand\n"),
                    Op::BitOr => out.push_str("bitor\n"),
                    Op::BitXor => out.push_str("bitxor\n"),
                    Op::BitNot => out.push_str("bitnot\n"),
                    Op::Shl => out.push_str("shl\n"),
                    Op::Shr => out.push_str("shr\n"),
                    Op::Neg => out.push_str("neg\n"),
                    Op::Bind(i) => writeln!(out, "bind {i}").unwrap(),
                    Op::Local(i) => writeln!(out, "local {i}").unwrap(),
                    Op::Call(i) => writeln!(out, "call {i}").unwrap(),
                    Op::Eq => out.push_str("eq\n"),
                    Op::Ne => out.push_str("ne\n"),
                    Op::Lt => out.push_str("lt\n"),
                    Op::Le => out.push_str("le\n"),
                    Op::Gt => out.push_str("gt\n"),
                    Op::Ge => out.push_str("ge\n"),
                    Op::BranchFalse(i) => writeln!(out, "brfalse {i}").unwrap(),
                    Op::Ret => out.push_str("ret\n"),
                }
            }
            out.push_str("end\n");
        }
        out
    }
}

fn lower_expr(
    expr: &Expr,
    params: &[String],
    locals: &[String],
    functions: &[&str],
    ops: &mut Vec<Op>,
) -> Result<(), String> {
    let op = match expr {
        Expr::Int(i) => Op::Const(*i),
        Expr::Name(name, _) => {
            if let Some(slot) = locals.iter().rposition(|p| p == name) {
                Op::Local(slot)
            } else {
                Op::Arg(
                    params
                        .iter()
                        .position(|p| p == name)
                        .ok_or("IR2 unknown binding")?,
                )
            }
        }
        Expr::Call(name, args, _) => {
            let callee = functions
                .binary_search(&name.as_str())
                .map_err(|_| "IR2 call is not a local function")?;
            for arg in args {
                lower_expr(arg, params, locals, functions, ops)?;
            }
            Op::Call(callee)
        }
        Expr::Unary(Unary::BitNot, inner) => {
            lower_expr(inner, params, locals, functions, ops)?;
            Op::BitNot
        }
        Expr::Unary(Unary::Neg, inner) => {
            lower_expr(inner, params, locals, functions, ops)?;
            Op::Neg
        }
        Expr::Binary(bin, left, right) => {
            let op = match bin {
                Binary::Add => Op::Add,
                Binary::Sub => Op::Sub,
                Binary::Mul => Op::Mul,
                Binary::Div => Op::Div,
                Binary::Rem => Op::Rem,
                Binary::BitAnd => Op::BitAnd,
                Binary::BitOr => Op::BitOr,
                Binary::BitXor => Op::BitXor,
                Binary::Shl => Op::Shl,
                Binary::Shr => Op::Shr,
                _ => return Err("IR1 unsupported binary operation".into()),
            };
            lower_expr(left, params, locals, functions, ops)?;
            lower_expr(right, params, locals, functions, ops)?;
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

// A continuation shares existing source subtrees, not an already expanded IR
// tree. Re-emission may duplicate code, but each push enforces MAX_OPS.
// Only comparisons consume actual branch depth. Logical syntax recursion is
// separately bounded by the frontend expression limit (and explicitly here).
enum Terminal<'a> {
    Statement(&'a Stmt),
    Condition {
        expr: &'a Expr,
        yes: Rc<Terminal<'a>>,
        no: Rc<Terminal<'a>>,
    },
}

fn terminal_span(terminal: &Stmt, depth: usize) -> Result<(u32, u32), String> {
    match terminal {
        Stmt::Return(_, range) => Ok((range.start, range.end)),
        Stmt::If {
            cond_range,
            yes,
            no,
            ..
        } if depth < MAX_BRANCH_DEPTH => {
            let ([_], [b]) = (yes.as_slice(), no.as_slice()) else {
                return Err("IR3 expected one terminal in each arm".into());
            };
            // Source location must not change when a logical NOT swaps the
            // actual emitted arm order. Keep the original source else end.
            let (_, end) = terminal_span(b, depth + 1)?;
            Ok((cond_range.start, end))
        }
        Stmt::If { .. } => Err("IR4 branch-depth limit exceeded".into()),
        _ => Err("IR3 expected terminal return or if/else".into()),
    }
}

struct TerminalLowerer<'a> {
    name: &'a str,
    params: &'a [String],
    locals: &'a [String],
    functions: &'a [&'a str],
    ops: &'a mut Vec<Op>,
}
impl TerminalLowerer<'_> {
    fn push(&mut self, op: Op) -> Result<(), String> {
        if self.ops.len() >= MAX_OPS {
            return Err("IR1 function instruction limit (expanded terminal tree)".into());
        }
        self.ops.push(op);
        Ok(())
    }

    fn emit(&mut self, plan: &Terminal<'_>, depth: usize) -> Result<(), String> {
        match plan {
            Terminal::Statement(Stmt::Return(expr, range)) => {
                lower_expr(expr, self.params, self.locals, self.functions, self.ops).map_err(
                    |why| {
                        format!(
                            "{} at bytes {}..{}: {why}",
                            self.name, range.start, range.end
                        )
                    },
                )?;
                if depth > 0 {
                    self.push(Op::Ret)?;
                }
                Ok(())
            }
            Terminal::Statement(Stmt::If { cond, yes, no, .. }) => {
                let ([a], [b]) = (yes.as_slice(), no.as_slice()) else {
                    return Err("IR3 expected one terminal in each arm".into());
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
            _ => Err("IR3 expected terminal return or if/else".into()),
        }
    }

    fn branch(
        &mut self,
        cmp: Op,
        yes: &Terminal<'_>,
        no: &Terminal<'_>,
        depth: usize,
    ) -> Result<(), String> {
        self.push(cmp)?;
        let branch_pc = self.ops.len();
        self.push(Op::BranchFalse(0))?;
        self.emit(yes, depth + 1)?;
        self.ops[branch_pc] = Op::BranchFalse(self.ops.len());
        self.emit(no, depth + 1)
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
            return Err("IR4 branch-depth limit exceeded".into());
        }
        if syntax_depth > 64 {
            return Err("Genesis logical-condition syntax depth limit exceeded".into());
        }
        match expr {
            Expr::Bool(value)=>{
                // Boolean literals exist only as terminal-condition leaves.
                // A fixed comparison makes the branch (including both arms)
                // subject to normal IR admission, depth and fuel; no dead
                // source is discarded or arbitrary Boolean value admitted.
                self.push(Op::Const(0))?;
                self.push(Op::Const(if *value {0} else {1}))?;
                self.branch(Op::Eq,yes,no,depth)
            }
            Expr::Unary(Unary::Not, inner) => {
                self.condition(inner, no, yes, depth, syntax_depth + 1)
            }
            Expr::Binary(Binary::And, left, right) => {
                // Evaluate RHS only when LHS is true; false goes straight to
                // the shared false continuation.
                let rhs = Rc::new(Terminal::Condition {
                    expr: right,
                    yes: Rc::clone(yes),
                    no: Rc::clone(no),
                });
                self.condition(left, &rhs, no, depth, syntax_depth + 1)
            }
            Expr::Binary(Binary::Or, left, right) => {
                // Evaluate RHS only when LHS is false.
                let rhs = Rc::new(Terminal::Condition {
                    expr: right,
                    yes: Rc::clone(yes),
                    no: Rc::clone(no),
                });
                self.condition(left, yes, &rhs, depth, syntax_depth + 1)
            }
            Expr::Binary(bin, left, right) => {
                let cmp = match bin {
                    Binary::Eq => Op::Eq,
                    Binary::Ne => Op::Ne,
                    Binary::Lt => Op::Lt,
                    Binary::Le => Op::Le,
                    Binary::Gt => Op::Gt,
                    Binary::Ge => Op::Ge,
                    _ => {
                        return Err(
                            "Genesis expected signed comparison or Boolean literal leaves in terminal condition"
                                .into(),
                        )
                    }
                };
                lower_expr(left, self.params, self.locals, self.functions, self.ops)?;
                lower_expr(right, self.params, self.locals, self.functions, self.ops)?;
                self.branch(cmp,yes,no,depth)
            }
            _ => Err("Genesis expected signed comparison or Boolean literal leaves in terminal condition".into()),
        }
    }
}

fn lower_terminal(
    terminal: &Stmt,
    name: &str,
    params: &[String],
    locals: &[String],
    functions: &[&str],
    ops: &mut Vec<Op>,
    depth: usize,
) -> Result<(u32, u32), String> {
    let span = terminal_span(terminal, depth)?;
    TerminalLowerer {
        name,
        params,
        locals,
        functions,
        ops,
    }
    .emit(&Terminal::Statement(terminal), depth)?;
    Ok(span)
}

// A deliberately narrow Genesis specialization, not general generics.
// The real ordinary frontend must first accept the original template
// program unchanged. Only direct scalar annotations are then rewritten,
// and the entire concrete result is checked again by the normal deterministic
// frontend. Restricting every formal position to Int or the single T and
// requiring at least one direct T input makes every surviving call an i64
// instantiation, even when its type argument was originally inferred.
fn specialize_i64(ty: &mut Type, parameter: Option<&str>) -> Result<(), String> {
    if *ty == Type::Int {
        return Ok(());
    }
    if matches!(ty,Type::Param(name)|Type::Named(name) if parameter==Some(name.as_str())) {
        *ty = Type::Int;
        Ok(())
    } else {
        Err("Genesis generic profile requires direct int or its one scalar type parameter".into())
    }
}

fn specialize_expr(expr: &mut Expr, templates: &BTreeSet<String>) -> Result<(), String> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) | Expr::Name(..) => Ok(()),
        Expr::Unary(_, value) => specialize_expr(value, templates),
        Expr::Binary(_, left, right) => {
            specialize_expr(left, templates)?;
            specialize_expr(right, templates)
        }
        Expr::Call(name, args, _) => {
            if let Some((callee, signature)) = super::associated::explicit_call_parts(name) {
                if !templates.contains(callee)
                    || super::associated::explicit_scalar(signature) != Some(Type::Int)
                {
                    return Err(
                        "Genesis explicit generic calls require the single int argument".into(),
                    );
                }
                *name = callee.to_owned();
            }
            for arg in args {
                specialize_expr(arg, templates)?;
            }
            Ok(())
        }
        _ => Err("Genesis generic profile does not admit this expression".into()),
    }
}

fn specialize_terminal(stmt: &mut Stmt, templates: &BTreeSet<String>) -> Result<(), String> {
    match stmt {
        Stmt::Return(expr, _) => specialize_expr(expr, templates),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("Genesis generic profile expects one terminal in each arm".into());
            };
            specialize_expr(cond, templates)?;
            specialize_terminal(a, templates)?;
            specialize_terminal(b, templates)
        }
        _ => Err("Genesis generic profile requires terminal return or if/else".into()),
    }
}

fn specialize_genesis(program: &mut Program) -> Result<(), String> {
    // Includes type checking, auto-local materialization, ordinary ownership
    // and generic instance/cycle audits. Never accept a template merely
    // because substituting int would make an otherwise illegal source pass.
    super::check_program(program).map_err(|why| why.message)?;
    if !program.record_templates.is_empty()
        || !program.enum_templates.is_empty()
        || !program.traits.is_empty()
        || !program.trait_parents.is_empty()
        || !program.static_methods.is_empty()
        || !program.associated_types.is_empty()
        || !program.impls.is_empty()
        || !program.structs.is_empty()
        || !program.enums.is_empty()
    {
        return Err("Genesis generic profile admits only ordinary functions".into());
    }
    let templates: BTreeSet<_> = program
        .functions
        .iter()
        .filter(|f| !f.type_params.is_empty())
        .map(|f| f.name.clone())
        .collect();
    for f in &mut program.functions {
        let parameter =
            match f.type_params.as_slice() {
                [] => None,
                [name]
                    if f.type_bounds.is_empty()
                        && f.bound_equalities.is_empty()
                        && f.return_borrow.is_none()
                        && !f.has_concrete_projections
                        && f.params.iter().any(
                            |(ty, _)| matches!(ty,Type::Param(t)|Type::Named(t) if t==name),
                        ) =>
                {
                    Some(name.clone())
                }
                _ => return Err(format!(
                    "Genesis {}: expected one unbounded directly inferred scalar type parameter",
                    f.name
                )),
            };
        let parameter = parameter.as_deref();
        if parameter.is_some() {
            specialize_i64(&mut f.ret, parameter)?;
            for (ty, _) in &mut f.params {
                specialize_i64(ty, parameter)?;
            }
        }
        // Every declaration, including unused functions and dead arms,
        // stays subject to the same immutable prefix and terminal grammar.
        let Some((terminal, prefix)) = f.body.split_last_mut() else {
            return Err("Genesis generic profile requires a terminal body".into());
        };
        for stmt in prefix {
            match stmt {
                Stmt::Let {
                    mutable: false,
                    ty,
                    value,
                    ..
                } => {
                    specialize_i64(ty, parameter)?;
                    specialize_expr(value, &templates)?;
                }
                _ => {
                    return Err(
                        "Genesis generic profile permits only immutable root bindings".into(),
                    )
                }
            }
        }
        specialize_terminal(terminal, &templates)?;
        f.type_params.clear();
    }
    Ok(())
}

pub fn lower(source: &str) -> Result<Module, String> {
    let mut ast = super::parse::parse(source)?;
    if ast.functions.iter().any(|f| !f.type_params.is_empty()) {
        specialize_genesis(&mut ast)?;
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
        return Err("IR1 does not represent non-function declarations".into());
    }
    let mut fs = Vec::new();
    let mut functions: Vec<_> = ast.functions.iter().map(|f| f.name.as_str()).collect();
    functions.sort_unstable();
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
        let Some((terminal, prefix)) = f.body.split_last() else {
            return Err(format!("IR1 {}: expected final return statement", f.name));
        };
        let params: Vec<_> = f.params.iter().map(|(_, n)| n.clone()).collect();
        let mut ops = Vec::new();
        let mut locals = Vec::new();
        for stmt in prefix {
            match stmt {
                Stmt::Let {
                    mutable: false,
                    ty: Type::Int,
                    name,
                    value,
                    ..
                } => {
                    lower_expr(value, &params, &locals, &functions, &mut ops)?;
                    if ops.len() >= MAX_OPS {
                        return Err("IR2 function instruction limit".into());
                    }
                    ops.push(Op::Bind(locals.len()));
                    locals.push(name.clone());
                }
                _ => {
                    return Err(format!(
                        "IR2 {}: only immutable int bindings before return",
                        f.name
                    ))
                }
            }
        }
        let span = lower_terminal(terminal, &f.name, &params, &locals, &functions, &mut ops, 0)?;
        fs.push(Function {
            name: f.name.clone(),
            params,
            span,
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
    if !matches!(
        rows.next(),
        Some(HEADER | HEADER2 | HEADER3 | HEADER4 | HEADER5 | HEADER6 | HEADER7)
    ) {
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
                "div" => Op::Div,
                "rem" => Op::Rem,
                "bitand" => Op::BitAnd,
                "bitor" => Op::BitOr,
                "bitxor" => Op::BitXor,
                "bitnot" => Op::BitNot,
                "shl" => Op::Shl,
                "shr" => Op::Shr,
                "neg" => Op::Neg,
                "eq" => Op::Eq,
                "ne" => Op::Ne,
                "lt" => Op::Lt,
                "le" => Op::Le,
                "gt" => Op::Gt,
                "ge" => Op::Ge,
                "ret" => Op::Ret,
                _ if row.starts_with("brfalse ") => {
                    Op::BranchFalse(row[8..].parse().map_err(|_| "IR3 bad branch target")?)
                }
                _ if row.starts_with("arg ") => {
                    Op::Arg(row[4..].parse().map_err(|_| "IR1 bad arg")?)
                }
                _ if row.starts_with("const ") => {
                    Op::Const(row[6..].parse().map_err(|_| "IR1 bad constant")?)
                }
                _ if row.starts_with("bind ") => {
                    Op::Bind(row[5..].parse().map_err(|_| "IR2 bad bind")?)
                }
                _ if row.starts_with("local ") => {
                    Op::Local(row[6..].parse().map_err(|_| "IR2 bad local")?)
                }
                _ if row.starts_with("call ") => {
                    Op::Call(row[5..].parse().map_err(|_| "IR2 bad call")?)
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
