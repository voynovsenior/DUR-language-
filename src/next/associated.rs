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
            StaticType::SelfRef(exclusive) => ScalarPlace::from_type(&implementation.ty)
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
            | Stmt::AssignOwnerField { value, .. }
            | Stmt::AssignDeref { value, .. }
            | Stmt::Return(value) => visit_expr_calls(value, visit)?,
            Stmt::AssignIndex { index, value, .. } => {
                visit_expr_calls(index, visit)?;
                visit_expr_calls(value, visit)?;
            }
            Stmt::If { cond, yes, no } => {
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
            Stmt::While { cond, body } => {
                visit_expr_calls(cond, visit)?;
                visit_calls(body, visit)?;
            }
            Stmt::Block(body) => visit_calls(body, visit)?,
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
        Expr::Call(name, args) => {
            visit(name, args.len())?;
            for arg in args {
                visit_expr_calls(arg, visit)?;
            }
        }
        Expr::Unary(_, value) | Expr::Try(value) | Expr::Field(value, _, _) => {
            visit_expr_calls(value, visit)?;
        }
        Expr::Binary(_, left, right) | Expr::Index(left, right) => {
            visit_expr_calls(left, visit)?;
            visit_expr_calls(right, visit)?;
        }
        Expr::Record(_, fields) => {
            for (_, value) in fields {
                visit_expr_calls(value, visit)?;
            }
        }
        Expr::Variant(_, _, args) | Expr::StdVariant(_, _, args) | Expr::Array(args) => {
            for arg in args {
                visit_expr_calls(arg, visit)?;
            }
        }
        Expr::Int(_)
        | Expr::Float(_)
        | Expr::Bool(_)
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
