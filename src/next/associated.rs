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
