//! Explicit bounded compile-time calls in Genesis; legacy const unchanged.
use super::ast::{Expr, Function, Program, Stmt, TextRange, Type, Unary};
use super::genesis_typed_vm::{self as vm, Outcome, Value};
use std::collections::{BTreeMap, BTreeSet};
const MAX_BINDINGS: usize = 8;
const FUEL: u64 = 8192;

fn marker(stmt: &Stmt) -> bool {
    matches!(stmt,Stmt::Let{value:Expr::Call(name,..),..} if name=="@comptime")
}
fn contains(stmt: &Stmt) -> bool {
    if marker(stmt) {
        return true;
    }
    match stmt {
        Stmt::If { yes, no, .. } => yes.iter().chain(no).any(contains),
        Stmt::Block(body) | Stmt::While { body, .. } | Stmt::Loop(body) => {
            body.iter().any(contains)
        }
        Stmt::Match { arms, .. } => arms.iter().any(|arm| arm.body.iter().any(contains)),
        _ => false,
    }
}

// Only source literals, earlier explicit comptime bindings, and calls to
// ordinary source functions marked pure. Type checking and runtime execution
// use the *existing* frontend/IR8 validator and checked VM. No AST evaluator
// duplicates arithmetic semantics or invents a proof from a successful run.
fn rewrite(
    expr: &mut Expr,
    previous: &BTreeMap<String, String>,
    pure: &BTreeSet<String>,
) -> Result<(), String> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) => Ok(()),
        Expr::Name(name, range) => {
            let helper = previous.get(name).ok_or_else(|| {
                format!("Genesis comptime cannot depend on runtime or forward value '{name}'")
            })?;
            *expr = Expr::Call(helper.clone(), Vec::new(), *range);
            Ok(())
        }
        Expr::Unary(_, value) => rewrite(value, previous, pure),
        Expr::Binary(_, a, b) => {
            rewrite(a, previous, pure)?;
            rewrite(b, previous, pure)
        }
        Expr::Call(name, args, _) => {
            if !pure.contains(name) {
                return Err(format!(
                    "Genesis comptime requires explicit ordinary pure function, got '{name}'"
                ));
            }
            for arg in args {
                rewrite(arg, previous, pure)?;
            }
            Ok(())
        }
        _ => Err("Genesis comptime requires bounded Bool/i64 expression".into()),
    }
}
#[derive(Debug)]
struct Binding {
    function: usize,
    statement: usize,
    helper: String,
    range: TextRange,
}

pub(super) fn evaluate(program: &mut Program) -> Result<(), String> {
    if !program
        .functions
        .iter()
        .any(|f| f.body.iter().any(contains))
    {
        return Ok(());
    }
    let pure = program
        .functions
        .iter()
        .filter(|f| {
            f.pure && f.name != "main" && f.type_params.is_empty() && f.return_borrow.is_none()
        })
        .map(|f| f.name.clone())
        .collect::<BTreeSet<_>>();
    let mut occupied = program
        .functions
        .iter()
        .map(|f| f.name.clone())
        .collect::<BTreeSet<_>>();
    let mut provisional = program.clone();
    let mut helpers = Vec::new();
    let mut bindings = Vec::new();
    for (fi, f) in provisional.functions.iter_mut().enumerate() {
        let mut previous = BTreeMap::new();
        for (si, stmt) in f.body.iter_mut().enumerate() {
            if !contains(stmt) {
                continue;
            }
            if !marker(stmt) || !f.type_params.is_empty() {
                return Err(
                    "Genesis comptime only supports root declarations in non-generic functions"
                        .into(),
                );
            }
            if bindings.len() >= MAX_BINDINGS {
                return Err("Genesis comptime binding limit exceeds 8".into());
            }
            let Stmt::Let {
                mutable: false,
                ty,
                name,
                value,
                initializer_range,
                ..
            } = stmt
            else {
                return Err("Genesis comptime malformed declaration".into());
            };
            if !matches!(ty, Type::Int | Type::Bool) {
                return Err("Genesis comptime requires Bool/i64 result".into());
            }
            let Expr::Call(_, args, _) = value else {
                return Err("Genesis comptime malformed initializer".into());
            };
            let [mut initializer]: [Expr; 1] = std::mem::take(args)
                .try_into()
                .map_err(|_| "Genesis comptime malformed initializer arity")?;
            rewrite(&mut initializer, &previous, &pure)?;
            let helper = format!("dur_genesis_comptime_{}_{}", fi, si);
            if !occupied.insert(helper.clone()) {
                return Err("Genesis comptime helper name collision".into());
            }
            let range = *initializer_range;
            previous.insert(name.clone(), helper.clone());
            *value = Expr::Call(helper.clone(), Vec::new(), range);
            helpers.push(Function {
                pure: true,
                name: helper.clone(),
                type_params: Vec::new(),
                type_bounds: Vec::new(),
                bound_equalities: Vec::new(),
                has_concrete_projections: false,
                params: Vec::new(),
                ret: ty.clone(),
                return_borrow: None,
                source_file: f.source_file.clone(),
                body: vec![Stmt::Return(initializer, range)],
            });
            bindings.push(Binding {
                function: fi,
                statement: si,
                helper,
                range,
            });
        }
    }
    provisional.functions.extend(helpers);
    // Validate *all* source functions and synthetic computations before any
    // execution. Existing call graph validation rejects cycles/unsupported
    // effects. Provisional code cannot be returned as a build artifact.
    let checked = super::genesis_typed::lower_ast(provisional)?;
    for b in bindings {
        let r = vm::execute(&checked, &b.helper, &[], FUEL, 0)?;
        let result = match r.outcome {
            Outcome::Value(v) => v,
            Outcome::Trap(t) => {
                return Err(format!(
                    "Genesis comptime source byte {}..{}: {:?} in {} pc {}",
                    b.range.start, b.range.end, t.kind, t.function, t.pc
                ))
            }
        };
        let Stmt::Let { value, .. } = &mut program.functions[b.function].body[b.statement] else {
            return Err("Genesis comptime malformed original binding".into());
        };
        *value = match result {
            Value::Int(n) if n < 0 && n != i64::MIN => {
                Expr::Unary(Unary::Neg, Box::new(Expr::Int(-n)))
            }
            Value::Int(n) => Expr::Int(n),
            Value::Bool(b) => Expr::Bool(b),
        };
    }
    Ok(())
}
