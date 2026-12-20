//! Trait-local scalar type bindings. An associated name is identified by the
//! already-linked trait and a member, never by global string lookup.
use super::{ast::*, check::name_ok};
use std::collections::{BTreeMap, BTreeSet};

type Members<'a> = BTreeSet<&'a str>;
pub(super) type Declarations<'a> = BTreeMap<&'a str, Members<'a>>;

pub(super) fn declarations(program: &Program) -> Result<Declarations<'_>, String> {
    let traits: BTreeSet<_> = program.traits.iter().map(String::as_str).collect();
    let mut declared: Declarations<'_> = BTreeMap::new();
    for associated in &program.associated_types {
        let owner = associated.trait_name.as_str();
        let name = associated.name.as_str();
        if !traits.contains(owner) {
            return Err(format!(
                "associated type {owner}::{name} has no trait declaration"
            ));
        }
        item_name(name)?;
        if !declared.entry(owner).or_default().insert(name) {
            return Err(format!("duplicate associated type {owner}::{name}"));
        }
    }
    Ok(declared)
}

fn item_name(name: &str) -> Result<(), String> {
    if name == "Self" {
        return Err("associated type name cannot be Self".into());
    }
    name_ok(name, false)
}

pub(super) fn check_signature(
    signature: &StaticSignature,
    declared: Option<&Members<'_>>,
) -> Result<(), String> {
    if signature.pure
        && matches!(
            signature.params.first(),
            Some((StaticType::SelfRef(true), _))
        )
    {
        return Err(format!(
            "{}::{}: pure static method cannot have an exclusive receiver",
            signature.trait_name, signature.method
        ));
    }
    let kinds = std::iter::once(&signature.ret).chain(signature.params.iter().map(|(ty, _)| ty));
    for kind in kinds {
        if let StaticType::Associated(name) = kind {
            if !declared.is_some_and(|members| members.contains(name.as_str())) {
                return Err(format!(
                    "undeclared associated type {}::{name} in method {}",
                    signature.trait_name, signature.method
                ));
            }
        }
    }
    Ok(())
}

pub(super) fn check_impl(
    implementation: &TraitImpl,
    declared: Option<&Members<'_>>,
) -> Result<(), String> {
    let owner = implementation.trait_name.as_str();
    if declared.is_some() && scalar_tag(&implementation.ty).is_none() {
        return Err(format!(
            "associated type impl {owner} requires a scalar target"
        ));
    }
    let mut supplied = BTreeSet::new();
    for (name, ty) in &implementation.associated_types {
        item_name(name)?;
        if !declared.is_some_and(|members| members.contains(name.as_str())) {
            return Err(format!(
                "undeclared associated type binding {owner}::{name}"
            ));
        }
        if !supplied.insert(name.as_str()) {
            return Err(format!("duplicate associated type binding {owner}::{name}"));
        }
        if scalar_tag(ty).is_none() {
            return Err(format!(
                "associated type binding {owner}::{name} requires a scalar type"
            ));
        }
    }
    if let Some(declared) = declared {
        if let Some(name) = declared.difference(&supplied).next() {
            return Err(format!("missing associated type binding {owner}::{name}"));
        }
    }
    Ok(())
}

impl StaticSignature {
    /// This is used to specialize default functions before checking them and
    /// to verify every (including every overriding) concrete signature.
    pub(super) fn resolve(&self, implementation: &TraitImpl) -> Result<(Type, Vec<Type>), String> {
        let resolve = |ty: &StaticType| match ty {
            StaticType::Concrete(ty) => Ok(ty.clone()),
            StaticType::SelfType => Ok(implementation.ty.clone()),
            StaticType::SelfRef(exclusive) => ScalarPlace::trait_receiver(&implementation.ty)
                .map(|scalar| Type::ScalarRef(scalar, *exclusive))
                .ok_or_else(|| {
                    format!(
                        "{}::{} borrowed static receiver requires int or bool target",
                        self.trait_name, self.method
                    )
                }),
            StaticType::Associated(name) => implementation
                .associated_types
                .iter()
                .find(|(member, _)| member == name)
                .map(|(_, ty)| ty.clone())
                .ok_or_else(|| {
                    format!(
                        "missing associated type binding {}::{name}",
                        self.trait_name
                    )
                }),
        };
        let ret = resolve(&self.ret)?;
        let params = self
            .params
            .iter()
            .map(|(ty, _)| resolve(ty))
            .collect::<Result<_, _>>()?;
        Ok((ret, params))
    }
}

/// Resolve every declared-member contract before specializing a default for
/// particular implementations. This does not invent a scalar for Self.
pub(super) fn check_default_calls(
    signature: &StaticSignature,
    signatures: &BTreeMap<&str, BTreeMap<&str, &StaticSignature>>,
) -> Result<(), String> {
    let Some(body) = &signature.default_body else {
        return Ok(());
    };
    let context = || format!("{}::{} default", signature.trait_name, signature.method);
    visit_calls(body, &mut |name, count| {
        if let Some(owner_and_member) = name.strip_prefix('@') {
            let Some((owner, qualified)) = owner_and_member.split_once("::") else {
                return Err(format!("{}: invalid static member call", context()));
            };
            let Some((_, member)) = qualified.split_once("::") else {
                return Err(format!("{}: invalid static member call", context()));
            };
            let method = signatures
                .get(owner)
                .and_then(|members| members.get(member))
                .ok_or_else(|| {
                    format!("{}: undeclared static method {owner}::{member}", context())
                })?;
            let expected = method.params.len();
            if count != expected {
                return Err(format!(
                    "{}: wrong number of arguments for {owner}::{member}: expected {expected}, found {count}",
                    context()
                ));
            }
            // This effect belongs to the declared parameter boundary itself:
            // no Self instantiation or inspection of the selected body is needed.
            if signature.pure
                && matches!(method.params.first(), Some((StaticType::SelfRef(true), _)))
            {
                return Err(format!(
                    "pure {} has external effect: {owner}::{member} -> exclusive reference parameter",
                    context()
                ));
            }
        }
        if signature.pure {
            if let Some(effect) = super::builtins::resolve(name).and_then(|b| b.external_effect) {
                return Err(format!("pure {} has external effect: {effect}", context()));
            }
        }
        Ok(())
    })
}

fn visit_calls(
    body: &[Stmt],
    visit: &mut impl FnMut(&str, usize) -> Result<(), String>,
) -> Result<(), String> {
    for stmt in body {
        match stmt {
            Stmt::Let { value, .. }
            | Stmt::Assign { value, .. }
            | Stmt::AssignField { value, .. }
            | Stmt::AssignDeref { value, .. }
            | Stmt::Return(value, _)
            | Stmt::Drop(value)
            | Stmt::CallStatement(value) => visit_expr_calls(value, visit)?,
            Stmt::AssignIndex { index, value, .. } => {
                visit_expr_calls(index, visit)?;
                visit_expr_calls(value, visit)?;
            }
            Stmt::If { cond, yes, no, .. } => {
                visit_expr_calls(cond, visit)?;
                visit_calls(yes, visit)?;
                visit_calls(no, visit)?;
            }
            Stmt::Match { value, arms } => {
                visit_expr_calls(value, visit)?;
                for arm in arms {
                    visit_calls(&arm.body, visit)?;
                }
            }
            Stmt::While { cond, body, .. } => {
                visit_expr_calls(cond, visit)?;
                visit_calls(body, visit)?;
            }
            Stmt::Block(body) | Stmt::Loop(body) => visit_calls(body, visit)?,
            Stmt::UninitOwner { .. } | Stmt::Break | Stmt::Continue => {}
        }
    }
    Ok(())
}

fn visit_expr_calls(
    expr: &Expr,
    visit: &mut impl FnMut(&str, usize) -> Result<(), String>,
) -> Result<(), String> {
    match expr {
        Expr::Call(name, args, _) => {
            visit(name, args.len())?;
            for arg in args {
                visit_expr_calls(arg, visit)?;
            }
        }
        Expr::Unary(_, value)
        | Expr::CodePoint(value)
        | Expr::ArrayLen(value)
        | Expr::Cast(_, value)
        | Expr::Try(value)
        | Expr::TupleIndex(value, _)
        | Expr::Field(value, _, _) => {
            visit_expr_calls(value, visit)?;
        }
        Expr::Binary(_, left, right) | Expr::Index(left, right) | Expr::ArrayGet(left, right) => {
            visit_expr_calls(left, visit)?;
            visit_expr_calls(right, visit)?;
        }
        Expr::Record(_, fields) => {
            for (_, value) in fields {
                visit_expr_calls(value, visit)?;
            }
        }
        Expr::Variant(_, _, args) | Expr::StdVariant(_, _, args) | Expr::Array(args) | Expr::Tuple(args) | Expr::VectorOp(_, args) => {
            for arg in args {
                visit_expr_calls(arg, visit)?;
            }
        }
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
    }
    Ok(())
}

// Source names cannot contain '@', '$', ':', or ','.
const PROJECTION: &str = "@associated-projection$";
const PENDING_NOMINAL: &str = "@pending-projected-nominal:";
const EXPLICIT_CALL: &str = "@explicit-generic-call:";
pub(super) const MAX_EXPLICIT_TYPE_ARGS: usize = 8;

pub(super) fn explicit_call_name(callee: &str, signature: &str) -> String {
    format!("{EXPLICIT_CALL}{signature}:{callee}")
}

pub(super) fn explicit_call_parts(name: &str) -> Option<(&str, &str)> {
    let (signature, callee) = name.strip_prefix(EXPLICIT_CALL)?.split_once(':')?;
    if callee.is_empty() || callee.contains([':', '@', '$']) {
        return None;
    }
    Some((callee, signature))
}

pub(super) fn explicit_scalar(tag: &str) -> Option<Type> {
    ScalarPlace::from_canonical_source(tag).map(ScalarPlace::value_type)
}

pub(super) fn projection_name(tag: &str, owner: &str, member: &str) -> String {
    format!("{PROJECTION}{tag}${owner}${member}")
}

pub(super) fn projection_parts(name: &str) -> Option<(&str, &str, &str)> {
    let (tag, rest) = name.strip_prefix(PROJECTION)?.split_once('$')?;
    let (owner, member) = rest.split_once('$')?;
    if explicit_scalar(tag).is_none()
        || owner.is_empty()
        || member.is_empty()
        || member.contains(['$', ':', ','])
        || owner.contains([':', ','])
    {
        return None;
    }
    Some((tag, owner, member))
}

pub(super) fn pending_nominal(base: &str, signature: &str) -> String {
    format!("{PENDING_NOMINAL}{signature}:{base}")
}

pub(super) fn pending_nominal_parts(name: &str) -> Option<(&str, &str)> {
    let (signature, base) = name.strip_prefix(PENDING_NOMINAL)?.split_once(':')?;
    if base.is_empty() || base.contains(':') {
        return None;
    }
    Some((base, signature))
}

pub(super) fn map_pending_args(
    signature: &str,
    on_projection: impl FnMut(&str, &str, &str) -> Result<String, String>,
) -> Result<String, String> {
    map_projection_args(
        signature,
        super::generic_records::MAX_PARAMS,
        true,
        on_projection,
    )
}

pub(super) fn map_call_type_args(
    signature: &str,
    on_projection: impl FnMut(&str, &str, &str) -> Result<String, String>,
) -> Result<String, String> {
    map_projection_args(signature, MAX_EXPLICIT_TYPE_ARGS, false, on_projection)
}

fn map_projection_args(
    signature: &str,
    maximum: usize,
    require_projection: bool,
    mut on_projection: impl FnMut(&str, &str, &str) -> Result<String, String>,
) -> Result<String, String> {
    let mut args = Vec::new();
    let mut projected = false;
    for arg in signature.split(',') {
        if args.len() == maximum {
            return Err("too many concrete type arguments".into());
        }
        let mapped = if let Some((tag, owner, member)) = projection_parts(arg) {
            projected = true;
            on_projection(tag, owner, member)?
        } else if explicit_scalar(arg).is_some() {
            arg.to_owned()
        } else {
            return Err("invalid concrete type argument".into());
        };
        args.push(mapped);
    }
    if require_projection && !projected {
        return Err("pending nominal application has no associated projection".into());
    }
    Ok(args.join(","))
}

// None marks an ambiguous trait/target pair, never a missing pair.
type ScalarImpls<'a> = BTreeMap<&'static str, Option<&'a TraitImpl>>;

struct Projections<'a> {
    members: Declarations<'a>,
    implementations: BTreeMap<&'a str, ScalarImpls<'a>>,
}

impl<'a> Projections<'a> {
    fn resolve_projection(&self, tag: &str, owner: &str, member: &str) -> Result<&Type, String> {
        let members = self
            .members
            .get(owner)
            .filter(|members| members.contains(member))
            .ok_or_else(|| {
                format!("undeclared associated type {owner}::{member} in concrete projection")
            })?;
        let implementation = self
            .implementations
            .get(owner)
            .and_then(|by_scalar| by_scalar.get(tag))
            .ok_or_else(|| format!("concrete projection has no linked impl of {owner} for {tag}"))?
            .ok_or_else(|| {
                format!("concrete projection has conflicting impls of {owner} for {tag}")
            })?;
        check_impl(implementation, Some(members))?;
        implementation
            .associated_types
            .iter()
            .find(|(name, _)| name == member)
            .map(|(_, ty)| ty)
            .ok_or_else(|| format!("missing associated type binding {owner}::{member}"))
    }

    fn resolve_nominal(&self, name: &mut String) -> Result<(), String> {
        if let Some((base, signature)) = pending_nominal_parts(name) {
            let signature = map_pending_args(signature, |tag, owner, member| {
                scalar_tag(self.resolve_projection(tag, owner, member)?)
                    .map(str::to_owned)
                    .ok_or_else(|| {
                        format!("projected nominal argument {owner}::{member} is not scalar")
                    })
            })?;
            *name = super::generic_records::application(base, &signature);
        }
        Ok(())
    }

    fn resolve_type(&self, ty: &mut Type) -> Result<(), String> {
        match ty {
            Type::Named(name) => {
                if let Some((tag, owner, member)) = projection_parts(name) {
                    *ty = self.resolve_projection(tag, owner, member)?.clone();
                } else {
                    self.resolve_nominal(name)?;
                }
            }
            Type::RecordRef(name, _) => self.resolve_nominal(name)?,
            Type::Tuple(items) => {
                for item in items {
                    self.resolve_type(item)?;
                }
            }
            Type::Array(inner, _) | Type::Option(inner) => self.resolve_type(inner)?,
            Type::Result(ok, err) => {
                self.resolve_type(ok)?;
                self.resolve_type(err)?;
            }
            _ => {}
        }
        Ok(())
    }

    fn body(&self, body: &mut [Stmt]) -> Result<(), String> {
        for statement in body {
            match statement {
                Stmt::Let { ty, value, .. } => {
                    self.resolve_type(ty)?;
                    self.expr(value)?;
                }
                Stmt::Assign { value, .. }
                | Stmt::AssignField { value, .. }
                | Stmt::AssignDeref { value, .. }
                | Stmt::Return(value, _)
                | Stmt::Drop(value)
                | Stmt::CallStatement(value) => self.expr(value)?,
                Stmt::AssignIndex { index, value, .. } => {
                    self.expr(index)?;
                    self.expr(value)?;
                }
                Stmt::If { cond, yes, no, .. } => {
                    self.expr(cond)?;
                    self.body(yes)?;
                    self.body(no)?;
                }
                Stmt::Match { value, arms } => {
                    self.expr(value)?;
                    for arm in arms {
                        if !arm.wildcard() { self.resolve_nominal(&mut arm.enum_name)?; }
                        self.body(&mut arm.body)?;
                    }
                }
                Stmt::While { cond, body, .. } => {
                    self.expr(cond)?;
                    self.body(body)?;
                }
                Stmt::Block(body) | Stmt::Loop(body) => self.body(body)?,
                Stmt::UninitOwner { .. } | Stmt::Break | Stmt::Continue => {}
            }
        }
        Ok(())
    }

    fn expr(&self, expr: &mut Expr) -> Result<(), String> {
        match expr {
            Expr::Unary(_, child)
            | Expr::CodePoint(child)
            | Expr::ArrayLen(child)
            | Expr::Cast(_, child)
            | Expr::Try(child)
            | Expr::TupleIndex(child, _)
            | Expr::Field(child, _, _) => self.expr(child)?,
            Expr::Index(left, right)
            | Expr::ArrayGet(left, right)
            | Expr::Binary(_, left, right) => {
                self.expr(left)?;
                self.expr(right)?;
            }
            Expr::Record(name, fields) => {
                self.resolve_nominal(name)?;
                for (_, value) in fields {
                    self.expr(value)?;
                }
            }
            Expr::StdVariant(ty, _, args) => {
                self.resolve_type(ty)?;
                for arg in args {
                    self.expr(arg)?;
                }
            }
            Expr::Variant(name, _, args) => {
                self.resolve_nominal(name)?;
                for arg in args {
                    self.expr(arg)?;
                }
            }
            Expr::Call(name, args, _) => {
                if let Some((callee, signature)) = explicit_call_parts(name) {
                    let signature = map_call_type_args(signature, |tag, owner, member| {
                        scalar_tag(self.resolve_projection(tag, owner, member)?)
                            .map(str::to_owned)
                            .ok_or_else(|| {
                                format!("explicit argument {owner}::{member} is not scalar")
                            })
                    })?;
                    *name = explicit_call_name(callee, &signature);
                }
                for arg in args {
                    self.expr(arg)?;
                }
            }
            Expr::Array(args) | Expr::Tuple(args) | Expr::VectorOp(_, args) => {
                for arg in args {
                    self.expr(arg)?;
                }
            }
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
        }
        Ok(())
    }
}

/// Normalize only after loading (and, if scoped, resolving) all declarations.
/// The subsequent checker still validates the full implementation, including
/// required methods and coherence; neither this pass nor scope resolution
/// admits execution or code generation.
pub(super) fn normalize_projections(program: &mut Program) -> Result<(), String> {
    if !program.functions.iter().any(|f| f.has_concrete_projections)
        && !program.structs.iter().any(|s| s.has_concrete_projections)
        && !program.enums.iter().any(|e| e.has_concrete_projections)
    {
        return Ok(());
    }
    let mut index = Projections {
        members: BTreeMap::new(),
        implementations: BTreeMap::new(),
    };
    for member in &program.associated_types {
        index
            .members
            .entry(&member.trait_name)
            .or_default()
            .insert(&member.name);
    }
    for implementation in &program.impls {
        if let Some(tag) = scalar_tag(&implementation.ty) {
            index
                .implementations
                .entry(&implementation.trait_name)
                .or_default()
                .entry(tag)
                .and_modify(|previous| *previous = None)
                .or_insert(Some(implementation));
        }
    }
    for record in program
        .structs
        .iter_mut()
        .filter(|s| s.has_concrete_projections)
    {
        for (ty, field) in &mut record.fields {
            index
                .resolve_type(ty)
                .map_err(|why| format!("{}.{field} field: {why}", record.name))?;
        }
    }
    for enumeration in program
        .enums
        .iter_mut()
        .filter(|e| e.has_concrete_projections)
    {
        for (tag, types) in &mut enumeration.variants {
            for ty in types {
                index
                    .resolve_type(ty)
                    .map_err(|why| format!("{}::{tag} payload: {why}", enumeration.name))?;
            }
        }
    }
    for function in program
        .functions
        .iter_mut()
        .filter(|f| f.has_concrete_projections)
    {
        (|| {
            index.resolve_type(&mut function.ret)?;
            for (ty, _) in &mut function.params {
                index.resolve_type(ty)?;
            }
            index.body(&mut function.body)
        })()
        .map_err(|why| format!("{}: {why}", function.name))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::next::generic_records;

    #[test]
    fn pending_nominal_never_decodes_as_a_canonical_application() {
        let marker = projection_name("int", "pkg.Trait", "Out");
        let signature = format!("{marker},float64");
        let key = pending_nominal("Box", &signature);
        assert!(generic_records::split_application(&key).is_none());
        let (base, args) = pending_nominal_parts(&key).unwrap();
        let proved = map_pending_args(args, |tag, owner, member| {
            assert_eq!((tag, owner, member), ("int", "pkg.Trait", "Out"));
            Ok("bool".into())
        })
        .unwrap();
        let normalized = generic_records::application(base, &proved);
        assert_eq!(
            generic_records::split_application(&normalized),
            Some(("Box", "bool,float64"))
        );
        for malformed in [
            "int",
            "@associated-projection$bogus$tag$Member",
            "@associated-projection$int$pkg.Trait$",
            "@associated-projection$int$pkg.Trait$Out$Tail",
            "@associated-projection$int$pkg.Trait$Out,bool,int",
            "@associated-projection$int$pkg.Trait$Out,",
        ] {
            assert!(map_pending_args(malformed, |_, _, _| Ok("int".into())).is_err());
        }
    }
}
