//! Scoped project symbol resolution before lowering into the existing AST.
use super::{ast::*, builtins, check, parse};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;
use std::path::PathBuf;

pub(super) const MAX_PATH_PARTS: usize = 16;
pub(super) const MAX_PATH_COMPONENT: usize = 64;
const INTERNAL_PREFIX: &str = "__dur_module_";

pub(super) struct Unit {
    pub(super) name: String,
    pub(super) file: PathBuf,
    pub(super) entry: bool,
    pub(super) imports: BTreeSet<String>,
    pub(super) exports: BTreeSet<String>,
    pub(super) program: Program,
}

struct Symbol {
    lowered: String,
    public: bool,
}
type SymbolTable = BTreeMap<String, BTreeMap<String, Symbol>>;

/// The separator cannot occur inside either hexadecimal component.
fn symbol(module: &str, name: &str) -> String {
    let mut result = String::from(INTERNAL_PREFIX);
    for byte in module.bytes() {
        write!(result, "{byte:02x}").unwrap();
    }
    result.push('_');
    for byte in name.bytes() {
        write!(result, "{byte:02x}").unwrap();
    }
    result
}

pub(super) fn link(mut units: Vec<Unit>, mut program: Program) -> Result<Program, String> {
    let mut symbols = SymbolTable::new();
    for unit in &units {
        let file = unit.file.display();
        let p = &unit.program;
        if !p.structs.is_empty()
            || !p.enums.is_empty()
            || !p.traits.is_empty()
            || !p.static_methods.is_empty()
            || !p.impls.is_empty()
        {
            return Err(format!(
                "{file}: scoped modules currently support only function declarations"
            ));
        }
        let mut names = BTreeMap::new();
        for function in &p.functions {
            let name = function.name.as_str();
            let public = unit.exports.contains(name);
            if name == "main" && (!unit.entry || public) {
                return Err(format!(
                    "{file}: only the entry module may define main, without pub"
                ));
            }
            check::name_ok(name, true).map_err(|why| format!("{file}: {why}"))?;
            if !parse::scoped_identifier(name) || name.starts_with(INTERNAL_PREFIX) {
                return Err(format!("{file}: invalid scoped function name '{name}'"));
            }
            if builtins::resolve(name).is_some() {
                return Err(format!("{file}: function name reserved by runtime: {name}"));
            }
            let lowered = if name == "main" {
                "main".into()
            } else {
                symbol(&unit.name, name)
            };
            if names
                .insert(name.to_string(), Symbol { lowered, public })
                .is_some()
            {
                return Err(format!(
                    "{file}: duplicate function '{name}' in module '{}'",
                    unit.name
                ));
            }
        }
        if symbols.insert(unit.name.clone(), names).is_some() {
            return Err(format!("{file}: duplicate module '{}'", unit.name));
        }
    }

    for unit in &mut units {
        let mut resolver = Resolver {
            name: &unit.name,
            imports: &unit.imports,
            symbols: &symbols,
            scopes: Vec::new(),
        };
        for mut function in unit.program.functions.drain(..) {
            let parameters = function.params.iter().map(|(_, name)| name.as_str());
            resolver
                .scope(parameters, &mut function.body)
                .map_err(|why| format!("{}: {}: {why}", unit.file.display(), function.name))?;
            function.name = resolver.symbols[resolver.name][function.name.as_str()]
                .lowered
                .clone();
            program.functions.push(function);
        }
    }
    Ok(program)
}

struct Resolver<'a> {
    name: &'a str,
    imports: &'a BTreeSet<String>,
    symbols: &'a SymbolTable,
    scopes: Vec<BTreeSet<String>>,
}

impl Resolver<'_> {
    fn call(&self, name: &str) -> Result<String, String> {
        if let Some((module, function)) = name.rsplit_once('.') {
            if !self.imports.contains(module) {
                return Err(format!("module '{module}' is not directly imported"));
            }
            let entry = self
                .symbols
                .get(module)
                .and_then(|functions| functions.get(function))
                .ok_or_else(|| format!("module '{module}' has no function '{function}'"))?;
            if !entry.public {
                return Err(format!("function '{name}' is private"));
            }
            return Ok(entry.lowered.clone());
        }
        if self.scopes.iter().rev().any(|scope| scope.contains(name)) {
            return Err(format!("local binding is not callable: {name}"));
        }
        if let Some(entry) = self.symbols[self.name].get(name) {
            return Ok(entry.lowered.clone());
        }
        if builtins::resolve(name).is_some() {
            return Ok(name.into());
        }
        // No fallback to flat linking, even for guessed mangled names.
        Err(format!(
            "unknown local function '{name}'; use a qualified call for an import"
        ))
    }

    fn define(&mut self, name: &str) -> Result<(), String> {
        if name.starts_with(INTERNAL_PREFIX) {
            return Err(format!(
                "binding name reserved for scoped module lowering: {name}"
            ));
        }
        self.scopes
            .last_mut()
            .expect("scope for a local binding")
            .insert(name.into());
        Ok(())
    }

    fn scope<'a>(
        &mut self,
        bindings: impl IntoIterator<Item = &'a str>,
        body: &mut [Stmt],
    ) -> Result<(), String> {
        self.scopes.push(BTreeSet::new());
        let result = (|| {
            for binding in bindings {
                self.define(binding)?;
            }
            self.body(body)
        })();
        self.scopes.pop();
        result
    }

    fn body(&mut self, body: &mut [Stmt]) -> Result<(), String> {
        for statement in body {
            match statement {
                Stmt::Let { name, value, .. } => {
                    // Initializers see the preceding scope, not this new binding.
                    self.expression(value)?;
                    self.define(name)?;
                }
                Stmt::Assign { value, .. } | Stmt::Return(value) => self.expression(value)?,
                Stmt::AssignIndex { index, value, .. } => {
                    self.expression(index)?;
                    self.expression(value)?;
                }
                Stmt::If { cond, yes, no } => {
                    self.expression(cond)?;
                    self.scope(std::iter::empty(), yes)?;
                    self.scope(std::iter::empty(), no)?;
                }
                Stmt::While { cond, body } => {
                    self.expression(cond)?;
                    self.scope(std::iter::empty(), body)?;
                }
                Stmt::Match { value, arms } => {
                    self.expression(value)?;
                    for arm in arms {
                        self.scope(arm.bindings.iter().map(String::as_str), &mut arm.body)?;
                    }
                }
                Stmt::Block(statements) => self.scope(std::iter::empty(), statements)?,
                Stmt::Break | Stmt::Continue => {}
            }
        }
        Ok(())
    }

    fn expression(&self, expression: &mut Expr) -> Result<(), String> {
        match expression {
            Expr::Int(_)
            | Expr::Float(_)
            | Expr::Bool(_)
            | Expr::Text(_)
            | Expr::Name(_)
            | Expr::Move(_)
            | Expr::Borrow(_)
            | Expr::BorrowMut(_) => {}
            Expr::Unary(_, operand) | Expr::Field(operand, _) => self.expression(operand)?,
            Expr::Binary(_, lhs, rhs) | Expr::Index(lhs, rhs) => {
                self.expression(lhs)?;
                self.expression(rhs)?;
            }
            Expr::Record(_, fields) => {
                for (_, value) in fields {
                    self.expression(value)?;
                }
            }
            Expr::Call(name, args) => {
                *name = self.call(name)?;
                for arg in args {
                    self.expression(arg)?;
                }
            }
            Expr::Variant(_, _, args) | Expr::StdVariant(_, _, args) | Expr::Array(args) => {
                for arg in args {
                    self.expression(arg)?;
                }
            }
        }
        Ok(())
    }
}
