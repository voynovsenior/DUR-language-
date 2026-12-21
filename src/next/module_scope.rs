//! Scoped project symbol resolution before lowering into the existing AST.
use super::diagnostics::PrimaryLocation;
use super::project::{display_source_name, LoadError};
use super::{ast::*, builtins, check, generic_records, parse};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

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

#[derive(Clone, Copy, PartialEq, Eq)]
enum Kind {
    Function,
    Enum,
    Struct,
    Trait,
}

impl Kind {
    fn is_type(self) -> bool {
        matches!(self, Self::Enum | Self::Struct)
    }
}

struct Symbol {
    lowered: String,
    public: bool,
    kind: Kind,
}
type Symbols = BTreeMap<String, Symbol>;
type SymbolTable = BTreeMap<String, Symbols>;

/// The separator cannot occur inside either hexadecimal component.
pub(super) fn symbol(module: &str, name: &str) -> String {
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

fn insert_symbol(unit: &Unit, table: &mut Symbols, name: &str, kind: Kind) -> Result<(), String> {
    let file = unit.file.display();
    let public = unit.exports.contains(name);
    let is_function = kind == Kind::Function;
    if name == "main" && (!unit.entry || public || !is_function) {
        return Err(format!(
            "{file}: only the entry module may define main, without pub"
        ));
    }
    check::name_ok(name, is_function).map_err(|why| format!("{file}: {why}"))?;
    if !parse::scoped_identifier(name) || name.starts_with(INTERNAL_PREFIX) {
        return Err(format!("{file}: invalid scoped declaration name '{name}'"));
    }
    if (is_function || kind == Kind::Trait) && builtins::resolve(name).is_some() {
        let label = if is_function { "function" } else { "trait" };
        return Err(format!("{file}: {label} name reserved by runtime: {name}"));
    }
    let lowered = if name == "main" {
        "main".into()
    } else {
        symbol(&unit.name, name)
    };
    if let Some(previous) = table.insert(
        name.to_string(),
        Symbol {
            lowered,
            public,
            kind,
        },
    ) {
        let label = if is_function && previous.kind == Kind::Function {
            "function"
        } else {
            "declaration"
        };
        return Err(format!(
            "{file}: duplicate {label} '{name}' in module '{}'",
            unit.name
        ));
    }
    Ok(())
}

pub(super) fn link(units: Vec<Unit>, program: Program) -> Result<Program, LoadError> {
    let point = RefCell::new(None);
    link_scoped(units, program, &point)
        .map_err(|message| LoadError::from(message).with_primary(point.into_inner()))
}

fn link_scoped(
    mut units: Vec<Unit>,
    mut program: Program,
    point: &RefCell<Option<PrimaryLocation>>,
) -> Result<Program, String> {
    let mut symbols = SymbolTable::new();
    for unit in &units {
        let file = unit.file.display();
        let p = &unit.program;
        let mut names = BTreeMap::new();
        for function in &p.functions {
            // The parser emits a method symbol for each impl body. Unlike
            // ordinary functions it is registered by the trait checker.
            if !function.name.starts_with('@') {
                insert_symbol(unit, &mut names, &function.name, Kind::Function)?;
            }
        }
        for name in &p.traits {
            insert_symbol(unit, &mut names, name, Kind::Trait)?;
        }
        for declaration in &p.enums {
            insert_symbol(unit, &mut names, &declaration.name, Kind::Enum)?;
        }
        for declaration in &p.structs {
            insert_symbol(unit, &mut names, &declaration.name, Kind::Struct)?;
        }
        if symbols.insert(unit.name.clone(), names).is_some() {
            return Err(format!("{file}: duplicate module '{}'", unit.name));
        }
    }

    for unit in &mut units {
        let file = unit.file.display();
        let mut resolver = Resolver {
            name: &unit.name,
            file: &unit.file,
            point,
            imports: &unit.imports,
            symbols: &symbols,
            scopes: Vec::new(),
            type_params: BTreeSet::new(),
            in_default: false,
        };
        for name in unit.program.traits.drain(..) {
            program
                .traits
                .push(resolver.locals()[&name].lowered.clone());
        }
        for (child, parent) in unit.program.trait_parents.drain(..) {
            let item = &resolver.locals()[&child];
            let resolved = resolver
                .trait_name(&parent, item.public)
                .map_err(|why| format!("{file}: trait {child} supertrait: {why}"))?;
            program.trait_parents.push((item.lowered.clone(), resolved));
        }
        for mut associated in unit.program.associated_types.drain(..) {
            associated.trait_name = resolver.locals()[&associated.trait_name].lowered.clone();
            program.associated_types.push(associated);
        }
        for mut signature in unit.program.static_methods.drain(..) {
            // Validate parameter bindings even for declarations without a default.
            // When present, a default resolves in the declaring module.
            let has_default = signature.default_body.is_some();
            resolver.in_default = has_default;
            let params = signature.params.iter().map(|(_, name)| name.as_str());
            let result = resolver.scope(
                params,
                signature.default_body.as_deref_mut().unwrap_or(&mut []),
            );
            resolver.in_default = false;
            result.map_err(|why| {
                let site = if has_default { "default" } else { "declaration" };
                format!("{file}: {}::{} {site}: {why}", signature.trait_name, signature.method)
            })?;
            signature.trait_name = resolver.locals()[&signature.trait_name].lowered.clone();
            program.static_methods.push(signature);
        }
        for mut implementation in unit.program.impls.drain(..) {
            resolver.ty(&mut implementation.ty, false).map_err(|why| {
                format!("{file}: impl {} target: {why}", implementation.trait_name)
            })?;
            implementation.trait_name = resolver
                .trait_name(&implementation.trait_name, false)
                .map_err(|why| format!("{file}: impl {}: {why}", implementation.trait_name))?;
            program.impls.push(implementation);
        }
        for mut declaration in unit.program.enums.drain(..) {
            let item = &resolver.locals()[&declaration.name];
            let template = !declaration.type_params.is_empty();
            if !template || declaration.has_concrete_projections {
                for (tag, types) in &mut declaration.variants {
                    for ty in types {
                        resolver
                            .ty_with_mode(ty, item.public, template)
                            .map_err(|why| {
                                format!("{file}: {}::{tag} payload: {why}", declaration.name)
                            })?;
                    }
                }
            }
            declaration.name = item.lowered.clone();
            program.enums.push(declaration);
        }
        for mut declaration in unit.program.structs.drain(..) {
            let item = &resolver.locals()[&declaration.name];
            let template = !declaration.type_params.is_empty();
            if !template || declaration.has_concrete_projections {
                for (ty, field) in &mut declaration.fields {
                    resolver
                        .ty_with_mode(ty, item.public, template)
                        .map_err(|why| {
                            format!("{file}: {}.{field} field: {why}", declaration.name)
                        })?;
                }
            }
            // Generic template field shapes are checked after concrete
            // projections normalize. Ordinary lexical parameters stay as-is.
            declaration.name = item.lowered.clone();
            program.structs.push(declaration);
        }
        for mut function in unit.program.functions.drain(..) {
            resolver
                .function(&mut function)
                .map_err(|why| format!("{file}: {}: {why}", function.name))?;
            function.name = if function.name.starts_with('@') {
                resolver
                    .static_method(&function.name)
                    .map_err(|why| format!("{file}: {}: {why}", function.name))?
            } else {
                resolver.locals()[&function.name].lowered.clone()
            };
            program.functions.push(function);
        }
    }
    // Defaults have stable lowered trait and function identities now.
    parse::materialize_defaults(&mut program);
    Ok(program)
}

struct Resolver<'a> {
    name: &'a str,
    file: &'a Path,
    point: &'a RefCell<Option<PrimaryLocation>>,
    imports: &'a BTreeSet<String>,
    symbols: &'a SymbolTable,
    scopes: Vec<BTreeSet<String>>,
    type_params: BTreeSet<String>,
    in_default: bool,
}

impl Resolver<'_> {
    fn locals(&self) -> &Symbols {
        &self.symbols[self.name]
    }

    fn item(
        &self,
        name: &str,
        label: &str,
        matches: impl Fn(Kind) -> bool,
        exposed: bool,
    ) -> Result<&Symbol, String> {
        if let Some((module, member)) = name.rsplit_once('.') {
            if !self.imports.contains(module) {
                return Err(format!("module '{module}' is not directly imported"));
            }
            let entry = self
                .symbols
                .get(module)
                .and_then(|items| items.get(member))
                .filter(|item| matches(item.kind))
                .ok_or_else(|| format!("module '{module}' has no {label} '{member}'"))?;
            if !entry.public {
                return Err(format!("{label} '{name}' is private"));
            }
            return Ok(entry);
        }
        let entry = self
            .locals()
            .get(name)
            .filter(|item| matches(item.kind))
            .ok_or_else(|| {
                format!("unknown local {label} '{name}'; use a qualified name for an import")
            })?;
        if exposed && !entry.public {
            return Err(format!(
                "public declaration exposes private {label} '{name}'"
            ));
        }
        Ok(entry)
    }

    fn trait_name(&self, name: &str, exposed: bool) -> Result<String, String> {
        self.item(name, "trait", |kind| kind == Kind::Trait, exposed)
            .map(|symbol| symbol.lowered.clone())
    }

    fn static_method(&self, name: &str) -> Result<String, String> {
        let Some((trait_name, rest)) = name.strip_prefix('@').and_then(|s| s.split_once("::"))
        else {
            return Err("invalid static method symbol".into());
        };
        let lowered = self.trait_name(trait_name, false)?;
        Ok(format!("@{lowered}::{rest}"))
    }

    fn call(&self, name: &str) -> Result<String, String> {
        if let Some((callee, signature)) = super::associated::explicit_call_parts(name) {
            let callee = self.call(callee)?;
            let signature =
                super::associated::map_call_type_args(signature, |tag, owner, member| {
                    let owner = self.trait_name(owner, false)?;
                    Ok(super::associated::projection_name(tag, &owner, member))
                })?;
            return Ok(super::associated::explicit_call_name(&callee, &signature));
        }
        if name.starts_with('@') {
            return self.static_method(name);
        }
        if !name.contains('.') {
            if self.scopes.iter().rev().any(|scope| scope.contains(name)) {
                return Err(format!("local binding is not callable: {name}"));
            }
            if builtins::resolve(name).is_some() {
                return Ok(name.into());
            }
        }
        // No fallback to flat linking, even for guessed mangled names.
        self.item(name, "function", |kind| kind == Kind::Function, false)
            .map(|symbol| symbol.lowered.clone())
    }

    fn nominal_name(
        &self,
        name: &str,
        label: &str,
        kind: impl Fn(Kind) -> bool,
        exposed: bool,
    ) -> Result<String, String> {
        if let Some((base, signature)) = super::associated::pending_nominal_parts(name) {
            let lowered = &self.item(base, label, kind, exposed)?.lowered;
            let signature =
                super::associated::map_pending_args(signature, |tag, owner, member| {
                    let resolved = self.trait_name(owner, exposed)?;
                    Ok(super::associated::projection_name(tag, &resolved, member))
                })?;
            Ok(super::associated::pending_nominal(lowered, &signature))
        } else if let Some((base, signature)) = generic_records::split_application(name) {
            let lowered = &self.item(base, label, kind, exposed)?.lowered;
            Ok(generic_records::application(lowered, signature))
        } else {
            Ok(self.item(name, label, kind, exposed)?.lowered.clone())
        }
    }

    fn ty(&self, ty: &mut Type, exposed: bool) -> Result<(), String> {
        self.ty_with_mode(ty, exposed, false)
    }

    // Only the projection sites need linking inside a generic declaration.
    // Remaining names are interpreted by the bounded template validator.
    fn ty_with_mode(
        &self,
        ty: &mut Type,
        exposed: bool,
        projections_only: bool,
    ) -> Result<(), String> {
        match ty {
            Type::Named(name) if super::associated::projection_parts(name).is_some() => {
                let (tag, owner, member) = super::associated::projection_parts(name)
                    .expect("matched an internal projection");
                let resolved = self.trait_name(owner, exposed)?;
                *name = super::associated::projection_name(tag, &resolved, member);
            }
            Type::Named(name)
                if (projections_only
                    && super::associated::pending_nominal_parts(name).is_none())
                    || self.type_params.contains(name)
                    || (self.in_default && name == "Self") => {}
            Type::Named(name) => {
                let label = if generic_records::split_application(name).is_some()
                    || super::associated::pending_nominal_parts(name).is_some()
                {
                    "struct/enum"
                } else {
                    "type"
                };
                *name = self.nominal_name(name, label, Kind::is_type, exposed)?;
            }
            Type::RecordRef(name, _) => {
                if !projections_only || super::associated::pending_nominal_parts(name).is_some() {
                    *name =
                        self.nominal_name(name, "record", |kind| kind == Kind::Struct, exposed)?;
                }
            }
            Type::Param(name) if !projections_only && !self.type_params.contains(name) => {
                return Err(format!("unknown type parameter '{name}'"));
            }
            Type::Tuple(items) => {
                for item in items { self.ty_with_mode(item, exposed, projections_only)?; }
            }
            Type::Array(item, _) | Type::Option(item) => {
                self.ty_with_mode(item, exposed, projections_only)?
            }
            Type::Result(ok, err) => {
                self.ty_with_mode(ok, exposed, projections_only)?;
                self.ty_with_mode(err, exposed, projections_only)?;
            }
            Type::Auto(_) if exposed => {
                return Err("auto is only available for local bindings".into())
            }
            Type::Auto(_) | Type::Void | Type::Never | Type::CastError
                | Type::StorageReadCap | Type::LoopbackTcpCap => {}
            Type::Param(_)
            | Type::Int
            | Type::Float
            | Type::Float32
            | Type::IntVec
            | Type::IntMap
            | Type::Vector(_)
            | Type::IntResult
            | Type::BytesResult
            | Type::OwnBytes
            | Type::RefBytes
            | Type::MutRefBytes
            | Type::ScalarRef(..)
            | Type::Bool
            | Type::Char
            | Type::UInt
            | Type::Narrow(_)
            | Type::Wide(_)
            | Type::Uint256
            | Type::Bytes
            | Type::Text
            | Type::Json => {}
        }
        Ok(())
    }

    fn function(&mut self, function: &mut Function) -> Result<(), String> {
        for name in &function.type_params {
            if name.starts_with(INTERNAL_PREFIX)
                || self
                    .locals()
                    .get(name)
                    .is_some_and(|item| item.kind != Kind::Function)
            {
                return Err(format!(
                    "type parameter {name} shadows a type or reserved symbol"
                ));
            }
        }
        self.type_params.clear();
        self.type_params
            .extend(function.type_params.iter().cloned());
        let exposed = self
            .locals()
            .get(&function.name)
            .is_some_and(|item| item.public);
        for (parameter, bound) in &mut function.type_bounds {
            *bound = self
                .trait_name(bound, exposed)
                .map_err(|why| format!("bound on {parameter}: {why}"))?;
        }
        for equality in &mut function.bound_equalities {
            equality.trait_name = self
                .trait_name(&equality.trait_name, exposed)
                .map_err(|why| format!("bound on {}: {why}", equality.parameter))?;
        }
        self.ty(&mut function.ret, exposed)
            .map_err(|why| format!("return type: {why}"))?;
        for (ty, name) in &mut function.params {
            self.ty(ty, exposed)
                .map_err(|why| format!("parameter {name}: {why}"))?;
        }
        let parameters = function.params.iter().map(|(_, name)| name.as_str());
        self.scope(parameters, &mut function.body)
    }

    fn define(&mut self, name: &str) -> Result<(), String> {
        if name.starts_with(INTERNAL_PREFIX) {
            return Err(format!(
                "binding name reserved for scoped module lowering: {name}"
            ));
        }
        if self
            .locals()
            .get(name)
            .is_some_and(|item| item.kind != Kind::Function)
        {
            return Err(format!("binding shadows type name: {name}"));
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
                Stmt::Let {
                    ty, name, value, ..
                } => {
                    // Initializers see the preceding scope, not this new binding.
                    self.ty(ty, false)?;
                    self.expression(value)?;
                    self.define(name)?;
                }
                Stmt::Assign { value, .. }
                | Stmt::AssignDeref { value, .. }
                | Stmt::AssignField { value, .. }
                | Stmt::Return(value, _)
                | Stmt::Drop(value)
                | Stmt::CallStatement(value) => {
                    self.expression(value)?;
                }

                Stmt::AssignIndex { index, value, .. } => {
                    self.expression(index)?;
                    self.expression(value)?;
                }
                Stmt::If { cond, yes, no, .. } => {
                    self.expression(cond)?;
                    self.scope(std::iter::empty(), yes)?;
                    self.scope(std::iter::empty(), no)?;
                }
                Stmt::While { cond, body, .. } => {
                    self.expression(cond)?;
                    self.scope(std::iter::empty(), body)?;
                }
                Stmt::Match { value, arms } => {
                    self.expression(value)?;
                    for arm in arms {
                        if !arm.wildcard() && !matches!(arm.enum_name.as_str(), "Option" | "Result") {
                            arm.enum_name = self.nominal_name(
                                &arm.enum_name,
                                "enum",
                                |kind| kind == Kind::Enum,
                                false,
                            )?;
                        }
                        self.scope(arm.bindings.iter().map(String::as_str).filter(|&name| name != "_"), &mut arm.body)?;
                    }
                }
                Stmt::Block(statements) | Stmt::Loop(statements) => {
                    self.scope(std::iter::empty(), statements)?
                }
                Stmt::UninitOwner { name, .. } => self.define(name)?,
                Stmt::Break | Stmt::Continue => {}
            }
        }
        Ok(())
    }

    fn expression(&self, expression: &mut Expr) -> Result<(), String> {
        match expression {
            Expr::Unit
            | Expr::Int(_)
            | Expr::Float(_)
            | Expr::Bool(_)
            | Expr::Char(_)
            | Expr::Float32(_)
            | Expr::VectorNew(_)
            | Expr::UInt(_)
            | Expr::Narrow(..)
            | Expr::Wide(..)
            | Expr::Uint256(..)
            | Expr::CastError
            | Expr::Text(_)
            | Expr::Name(..)
            | Expr::Move(..)
            | Expr::MoveField { .. }
            | Expr::Borrow(..)
            | Expr::BorrowMut(..)
            | Expr::BorrowField { .. }
            | Expr::Deref(..) => {}
            Expr::Unary(_, operand)
            | Expr::CodePoint(operand)
            | Expr::ArrayLen(operand)
            | Expr::Cast(_, operand)
            | Expr::Try(operand)
            | Expr::TupleIndex(operand, _)
            | Expr::Field(operand, _, _) => self.expression(operand)?,
            Expr::Binary(_, lhs, rhs) | Expr::Index(lhs, rhs) | Expr::ArrayGet(lhs, rhs) => {
                self.expression(lhs)?;
                self.expression(rhs)?;
            }
            Expr::Record(name, fields) => {
                *name = self.nominal_name(name, "struct", |kind| kind == Kind::Struct, false)?;
                for (_, value) in fields {
                    self.expression(value)?;
                }
            }
            Expr::Call(name, args, range) => {
                *name = self.call(name).inspect_err(|_| {
                    if range.is_known() && range.end <= 65_536 {
                        // A named callee starts with an ASCII identifier byte.
                        *self.point.borrow_mut() = Some(PrimaryLocation {
                            file: display_source_name(self.file),
                            range: TextRange {
                                start: range.start,
                                end: range.start + 1,
                            },
                        });
                    }
                })?;
                for arg in args {
                    self.expression(arg)?;
                }
            }
            Expr::Variant(name, _, args) => {
                *name = self.nominal_name(name, "enum", |kind| kind == Kind::Enum, false)?;
                for arg in args {
                    self.expression(arg)?;
                }
            }
            Expr::StdVariant(ty, _, args) => {
                self.ty(ty, false)?;
                for arg in args {
                    self.expression(arg)?;
                }
            }
            Expr::Array(args) | Expr::Tuple(args) | Expr::VectorOp(_, args) => {
                for arg in args {
                    self.expression(arg)?;
                }
            }
        }
        Ok(())
    }
}
