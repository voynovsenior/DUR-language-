use super::diagnostics::PrimaryLocation;
use super::{ast::*, builtins};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn name_ok(name: &str, entry: bool) -> Result<(), String> {
    use super::parse::{continue_name, reserved, start_name};

    let mut bytes = name.bytes();
    let valid = bytes.next().is_some_and(start_name) && bytes.all(continue_name);
    let protected =
        reserved(name) || matches!(name, "Option" | "Result") || (name == "main" && !entry);
    if !valid || protected {
        return Err(format!("invalid or reserved name: {name}"));
    }
    Ok(())
}

#[derive(Clone)]
struct Binding {
    ty: Type,
    mutable: bool,
}

pub(super) type CallEdges<'a> = BTreeMap<&'a str, BTreeSet<&'a str>>;
type DirectEffects<'a> = BTreeMap<&'a str, &'static str>;

struct Checker<'a> {
    structs: BTreeMap<&'a str, &'a StructDef>,
    record_layouts: BTreeMap<&'a str, RecordLayout>,
    record_templates: BTreeSet<&'a str>,
    enum_templates: BTreeSet<&'a str>,
    enums: BTreeMap<&'a str, &'a EnumDef>,
    enum_cells: BTreeMap<&'a str, usize>,
    traits: BTreeSet<&'a str>,
    trait_ancestors: BTreeMap<&'a str, BTreeSet<&'a str>>,
    methods: BTreeMap<&'a str, BTreeMap<&'a str, &'a StaticSignature>>,
    trait_impls: BTreeSet<(&'a str, Argument)>,
    associated_impl_types: BTreeMap<(&'a str, Argument, &'a str), &'a Type>,
    funcs: BTreeMap<&'a str, &'a Function>,
    scopes: Vec<BTreeMap<&'a str, Binding>>,
    current: Option<&'a Function>,
    located_type_failure: RefCell<Option<(String, PrimaryLocation)>>,
    calls: Option<RefCell<BTreeSet<&'a str>>>,
    external_effects: Option<RefCell<DirectEffects<'a>>>,
    instance_calls: RefCell<InstanceCalls<'a>>,
    inferred_locals: super::inference::Types,
    loops: usize,
    frame_cells: usize,
}

fn numeric(t: &Type) -> bool {
    t.integer() || matches!(t, Type::Float | Type::Float32)
}

fn scalar(t: &Type) -> bool {
    numeric(t) || matches!(t, Type::Bool | Type::Char)
}

fn require_numeric(t: &Type, at: &str) -> Result<(), String> {
    if !numeric(t) {
        return Err(format!(
            "type mismatch in {at}: expected int or float64 or uint64, found {t:?}"
        ));
    }
    Ok(())
}

fn require_integer(ty: &Type, context: &str) -> Result<(), String> {
    if ty.integer() {
        Ok(())
    } else {
        Err(format!("type mismatch in {context}: expected Int or UInt, found {ty:?}"))
    }
}

fn require_compound(op: AssignOp, ty: &Type, context: &str) -> Result<(), String> {
    if op.integer_only() {
        require_integer(ty, context)
    } else {
        require_numeric(ty, context)
    }
}

fn variant<'a>(def: &'a EnumDef, name: &str) -> Result<&'a [Type], String> {
    def.variants
        .iter()
        .find(|(n, _)| n == name)
        .map(|(_, p)| p.as_slice())
        .ok_or_else(|| format!("unknown variant {}::{name}", def.name))
}

fn scalar_array_cells(ty: &Type) -> Option<usize> {
    match ty {
        Type::Array(inner, n) if scalar(inner) && (1..=64).contains(n) => Some(*n),
        _ => None,
    }
}

#[derive(Clone, Copy)]
struct RecordLayout {
    depth: usize,
    cells: usize,
    owns_bytes: bool,
    scalar_loan: bool,
}

fn record_layout<'a>(
    records: &BTreeMap<&'a str, &'a StructDef>,
    memo: &mut BTreeMap<&'a str, RecordLayout>,
    active: &mut BTreeSet<&'a str>,
    name: &'a str,
) -> Result<RecordLayout, String> {
    if let Some(layout) = memo.get(name) {
        return Ok(*layout);
    }
    if active.contains(name) {
        return Err(format!("cyclic record containment through {name}"));
    }
    let depth_error = || format!("structure {name} exceeds {MAX_RECORD_DEPTH} record levels");
    // Bound the walk before recursing, even along a chain of unused declarations.
    if active.len() >= MAX_RECORD_DEPTH {
        return Err(depth_error());
    }
    let def = records
        .get(name)
        .ok_or_else(|| format!("unknown structure: {name}"))?;
    active.insert(name);
    let mut result = RecordLayout {
        depth: 1,
        cells: 0,
        owns_bytes: false,
        scalar_loan: true,
    };
    for (ty, field) in &def.fields {
        let cells = if let Type::Named(child) = ty {
            if !records.contains_key(child.as_str()) {
                return Err(format!(
                    "structure field {name}.{field} requires a declared record type: {child}"
                ));
            }
            let child = record_layout(records, memo, active, child)?;
            result.owns_bytes |= child.owns_bytes;
            result.scalar_loan &= child.scalar_loan;
            result.depth = result.depth.max(1 + child.depth);
            if result.depth > MAX_RECORD_DEPTH {
                return Err(depth_error());
            }
            child.cells
        } else if let Some(layout) = ty.closed_value_layout(0) {
            result.owns_bytes |= layout.owns_bytes;
            result.scalar_loan &= ScalarPlace::from_type(ty).is_some();
            layout.cells
        } else {
            result.scalar_loan = false;
            scalar_array_cells(ty).ok_or_else(|| format!(
                "structure field {name}.{field} must be scalar, a supported runtime handle or wrapper, a scalar array or a named record"
            ))?
        };
        result.cells += cells;
        if result.cells > MAX_RECORD_CELLS {
            return Err(format!(
                "structure {name} exceeds {MAX_RECORD_CELLS} transitive scalar cells"
            ));
        }
    }
    result.cells = result.cells.max(1);
    active.remove(name);
    memo.insert(name, result);
    Ok(result)
}

/// A symbolic generic call argument. Concrete variants are distinct; a
/// parameter refers to its position in the *caller*, not the callee.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Argument {
    Scalar(ScalarPlace),
    Text,
    Bytes,
    Json,
    IntVec,
    IntMap,
    IntResult,
    BytesResult,
    Caller(usize),
}

impl Argument {
    fn from_type(ty: &Type, owner: Option<&Function>) -> Option<Self> {
        Some(match ty {
            Type::Int | Type::UInt | Type::Char | Type::Float | Type::Bool
            | Type::Narrow(_) | Type::Wide(_) | Type::Uint256 | Type::Float32 => {
                Self::Scalar(ScalarPlace::from_type(ty).expect("ordinary scalar"))
            }
            Type::Text => Self::Text,
            Type::Bytes => Self::Bytes,
            Type::Json => Self::Json,
            Type::IntVec => Self::IntVec,
            Type::IntMap => Self::IntMap,
            Type::IntResult => Self::IntResult,
            Type::BytesResult => Self::BytesResult,
            Type::Param(t) => Self::Caller(owner?.type_params.iter().position(|p| p == t)?),
            Type::Auto(_)
            | Type::Void
            | Type::Never
            | Type::CastError
            | Type::StorageReadCap
            | Type::LoopbackTcpCap
            | Type::Vector(_)
            | Type::Array(..)
            | Type::Tuple(_)
            | Type::Option(_)
            | Type::Result(..)
            | Type::Named(_)
            | Type::OwnBytes
            | Type::RefBytes
            | Type::MutRefBytes
            | Type::ScalarRef(..)
            | Type::RecordRef(..) => return None,
        })
    }
}

/// Identical call shapes within one template count once.
type InstanceCalls<'a> = BTreeMap<&'a str, BTreeSet<(&'a str, Vec<Argument>)>>;
const MAX_INSTANCES: usize = 1024;
const MAX_INSTANCE_EDGES: usize = 65_536;

fn parameter_name<'a>(ty: &'a Type, owner: &Function) -> Option<&'a str> {
    match ty {
        Type::Named(n) | Type::Param(n) if owner.type_params.contains(n) => Some(n),
        _ => None,
    }
}

/// Standard wrappers and bounded tuples introduce structural inference positions.
fn inferred_from_input(ty: &Type, name: &str, owner: &Function) -> bool {
    if parameter_name(ty, owner) == Some(name) {
        return true;
    }
    match ty {
        Type::Option(item) => inferred_from_input(item, name, owner),
        Type::Tuple(items) => items.iter().any(|item| inferred_from_input(item, name, owner)),
        Type::Result(ok, err) => {
            inferred_from_input(ok, name, owner) || inferred_from_input(err, name, owner)
        }
        _ => false,
    }
}

/// Resolve source annotations in one function's lexical type-parameter scope.
fn scoped_type(ty: &Type, owner: &Function) -> Type {
    if let Some(name) = parameter_name(ty, owner) {
        return Type::Param(name.to_owned());
    }
    match ty {
        Type::Option(item) => Type::Option(Box::new(scoped_type(item, owner))),
        Type::Tuple(items) => Type::Tuple(items.iter().map(|item| scoped_type(item, owner)).collect()),
        Type::Result(ok, err) => Type::Result(
            Box::new(scoped_type(ok, owner)),
            Box::new(scoped_type(err, owner)),
        ),
        _ => ty.clone(),
    }
}

fn infer_argument<'f>(
    formal: &'f Type,
    actual: &Type,
    callee: &'f Function,
    caller: Option<&Function>,
    inferred: &mut BTreeMap<&'f str, Type>,
    at: &str,
) -> Result<(), String> {
    if let Some(name) = parameter_name(formal, callee) {
        if Argument::from_type(actual, caller).is_none() {
            return Err(format!(
                "{at}: generic argument {name} must be a scalar or runtime value, not {actual:?}"
            ));
        }
        if let Some(previous) = inferred.get(name) {
            require(actual, previous, at)?;
        } else {
            inferred.insert(name, actual.clone());
        }
        return Ok(());
    }
    match (formal, actual) {
        (Type::Option(f), Type::Option(a)) => infer_argument(f, a, callee, caller, inferred, at),
        (Type::Tuple(f), Type::Tuple(a)) if f.len() == a.len() => {
            for (formal, actual) in f.iter().zip(a) {
                infer_argument(formal, actual, callee, caller, inferred, at)?;
            }
            Ok(())
        }
        (Type::Result(f_ok, f_err), Type::Result(a_ok, a_err)) => {
            infer_argument(f_ok, a_ok, callee, caller, inferred, at)?;
            infer_argument(f_err, a_err, callee, caller, inferred, at)
        }
        _ => require(actual, formal, at),
    }
}

/// Substitute the callee's template once. In particular a returned caller
/// placeholder is not looked up in the callee's argument map.
fn instantiate_result(
    ty: &Type,
    callee: &Function,
    inferred: &BTreeMap<&str, Type>,
) -> Result<Type, String> {
    if let Some(name) = parameter_name(ty, callee) {
        return inferred
            .get(name)
            .cloned()
            .ok_or_else(|| format!("{}: cannot infer type parameter {name}", callee.name));
    }
    Ok(match ty {
        Type::Option(item) => Type::Option(Box::new(instantiate_result(item, callee, inferred)?)),
        Type::Tuple(items) => Type::Tuple(items.iter().map(|item| instantiate_result(item, callee, inferred)).collect::<Result<_, _>>()?),
        Type::Result(ok, err) => Type::Result(
            Box::new(instantiate_result(ok, callee, inferred)?),
            Box::new(instantiate_result(err, callee, inferred)?),
        ),
        _ => ty.clone(),
    })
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
    /// The parser keeps source type names intact. Resolve only in the declaring
    /// function's scope; caller and callee variables with the same spelling
    /// must never cause recursive substitution into an already inferred type.
    fn local_type(&self, ty: &Type) -> Result<Type, String> {
        let resolved = self
            .current
            .map_or_else(|| ty.clone(), |f| scoped_type(ty, f));
        self.cells(&resolved)?;
        Ok(resolved)
    }

    fn return_type(&self, ty: &Type) -> Result<Type, String> {
        if matches!(ty, Type::Void | Type::Never) {
            Ok(ty.clone())
        } else {
            self.local_type(ty)
        }
    }

    fn generic_copy_cells(&self, ty: &Type, depth: usize) -> Option<usize> {
        if let Some(layout) = ty.closed_value_layout(depth) {
            return (!layout.owns_bytes).then_some(layout.cells);
        }
        match ty {
            Type::Param(name) if self.current.is_some_and(|f| f.type_params.contains(name)) => Some(1),
            Type::Option(item) if depth < MAX_STANDARD_TYPE_DEPTH => {
                Some(1 + self.generic_copy_cells(item, depth + 1)?)
            }
            Type::Result(ok, err) if depth < MAX_STANDARD_TYPE_DEPTH => {
                Some(1 + self.generic_copy_cells(ok, depth + 1)?.max(self.generic_copy_cells(err, depth + 1)?))
            }
            Type::Tuple(items) if depth < MAX_STANDARD_TYPE_DEPTH
                && (1..=MAX_TUPLE_ITEMS).contains(&items.len()) =>
            {
                let mut cells = 0;
                for item in items {
                    cells += self.generic_copy_cells(item, depth + 1)?;
                    if cells > MAX_TUPLE_CELLS {
                        return None;
                    }
                }
                Some(cells)
            }
            _ => None,
        }
    }

    fn standard_payload_layout(
        &self,
        ty: &Type,
        depth: usize,
    ) -> Result<ClosedValueLayout, String> {
        if let Some(layout) = ty.closed_value_layout(depth) {
            return Ok(layout);
        }
        let (cells, owns_bytes) = match ty {
            Type::Option(item) if depth < MAX_STANDARD_TYPE_DEPTH => {
                let item = self.standard_payload_layout(item, depth + 1)?;
                (1 + item.cells, item.owns_bytes)
            }
            Type::Result(ok, err) if depth < MAX_STANDARD_TYPE_DEPTH => {
                let ok = self.standard_payload_layout(ok, depth + 1)?;
                let err = self.standard_payload_layout(err, depth + 1)?;
                (1 + ok.cells.max(err.cells), ok.owns_bytes || err.owns_bytes)
            }
            Type::Tuple(_) => (self.generic_copy_cells(ty, depth).ok_or("tuple requires a bounded Copy value in each position")?, false),
            Type::Named(name) if self.enums.contains_key(name.as_str()) => (self.cells(ty)?, false),
            Type::Named(name) if self.record_layouts.contains_key(name.as_str()) => {
                let record = self.record_layouts[name.as_str()];
                (record.cells, record.owns_bytes)
            }
            Type::Param(name) if self.current.is_some_and(|f| f.type_params.contains(name)) => (1, false),
            _ => return Err(format!(
                "invalid Option/Result payload: {ty:?} is not a supported payload type or in-scope type parameter"
            )),
        };
        Ok(ClosedValueLayout { cells, owns_bytes })
    }

    fn affine_wrapper(&self, ty: &Type) -> bool {
        matches!(ty, Type::Option(_) | Type::Result(..))
            && self
                .standard_payload_layout(ty, 0)
                .is_ok_and(|layout| layout.owns_bytes)
    }

    fn cells(&self, t: &Type) -> Result<usize, String> {
        if let Some(layout) = t.closed_value_layout(0) {
            return Ok(layout.cells);
        }
        if let Some(size) = scalar_array_cells(t) {
            return Ok(size);
        }
        // The extra nominal leaves below are only admitted in standalone
        // sums, not in the closed shape used for record fields or enums.
        match t {
            Type::Option(_) | Type::Result(..) => Ok(self.standard_payload_layout(t, 0)?.cells),
            Type::Tuple(_) => self.generic_copy_cells(t, 0)
                .ok_or_else(|| "tuple requires a bounded Copy value in each position".into()),

            Type::RefBytes | Type::MutRefBytes | Type::ScalarRef(..) => Ok(1),
            Type::RecordRef(name, _) => {
                self.check_record_loan_type(name)?;
                Ok(1)
            }
            Type::Param(n) if self.current.is_some_and(|f| f.type_params.contains(n)) => Ok(1),
            Type::Param(n) => Err(format!("unbound type parameter: {n}")),
            Type::Void => Err("void cannot occupy a local binding or parameter".into()),
            Type::Never => Err("never cannot occupy a local binding or parameter".into()),
            Type::Named(name) => {
                if let Some(&cells) = self.enum_cells.get(name.as_str()) {
                    return Ok(cells);
                }
                self.record_layouts
                    .get(name.as_str())
                    .map(|layout| layout.cells)
                    .ok_or_else(|| format!("unknown type: {name}"))
            }
            _ => Err("arrays need 1..=64 elements of one integer, float32, float64, bool or char type".into()),
        }
    }

    fn lookup(&self, name: &str) -> Result<&Binding, String> {
        self.scopes
            .iter()
            .rev()
            .find_map(|s| s.get(name))
            .ok_or_else(|| format!("unknown variable: {name}"))
    }

    fn note_type_range(&self, message: &str, range: TextRange) {
        let Some(file) = self.current.and_then(|function| function.source_file.as_ref()) else {
            return;
        };
        if range.is_known()
            && range.end <= 65_536
            && file.ends_with(".dur")
            && !file.contains(['\\', ':'])
            && !file.chars().any(char::is_control)
            && file.split('/').all(|segment| !matches!(segment, "" | "." | ".."))
        {
            *self.located_type_failure.borrow_mut() = Some((
                message.to_owned(),
                PrimaryLocation {
                    file: file.clone(),
                    range,
                },
            ));
        }
    }

    fn lookup_value(&self, name: &str, range: TextRange) -> Result<&Binding, String> {
        self.lookup(name).inspect_err(|message| {
            if !name.starts_with('@') {
                self.note_type_range(message, range);
            }
        })
    }

    fn record_name(&self, n: &str) -> bool {
        self.structs.contains_key(n) || self.record_templates.contains(n)
    }

    fn enum_name(&self, n: &str) -> bool {
        self.enums.contains_key(n) || self.enum_templates.contains(n)
    }

    fn define(&mut self, n: &'a str, ty: &Type, mutable: bool) -> Result<(), String> {
        if super::parse::range_slot_role(n).is_none() {
            name_ok(n, false)?;
        }
        if self.record_name(n)
            || self.enum_name(n)
            || self.traits.contains(n)
            || self
                .current
                .is_some_and(|f| f.type_params.iter().any(|t| t == n))
        {
            return Err(format!("binding shadows type name: {n}"));
        }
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

    fn prove_bound(&self, actual: &Type, marker: &str, at: &str) -> Result<(), String> {
        let satisfied = if let Type::Param(p) = actual {
            self.current.is_some_and(|f| {
                f.type_bounds.iter().any(|(t, given)| {
                    t == p
                        && (given == marker
                            || self
                                .trait_ancestors
                                .get(given.as_str())
                                .is_some_and(|parents| parents.contains(marker)))
                })
            })
        } else {
            Argument::from_type(actual, None)
                .is_some_and(|arg| self.trait_impls.contains(&(marker, arg)))
        };
        if !satisfied {
            return Err(format!(
                "{at}: {actual:?} does not satisfy marker trait {marker}"
            ));
        }
        Ok(())
    }

    fn abstract_equality(&self, parameter: &str, owner: &str, member: &str) -> Option<&Type> {
        self.current?
            .bound_equalities
            .iter()
            .find(|eq| eq.parameter == parameter && eq.trait_name == owner && eq.member == member)
            .map(|eq| &eq.ty)
    }

    fn prove_equality(
        &self,
        actual: &Type,
        required: &BoundEquality,
        at: &str,
    ) -> Result<(), String> {
        let owner = required.trait_name.as_str();
        let member = required.member.as_str();
        let known = match actual {
            Type::Param(parameter) => self.abstract_equality(parameter, owner, member),
            concrete => Argument::from_type(concrete, None).and_then(|arg| {
                self.associated_impl_types
                    .get(&(owner, arg, member))
                    .copied()
            }),
        };
        if known == Some(&required.ty) {
            return Ok(());
        }
        Err(format!(
            "{at}: {actual:?} does not prove associated equality {owner}::{member} = {:?}",
            required.ty
        ))
    }

    fn check_record_loan_type(&self, name: &str) -> Result<(), String> {
        // Layouts are keyed by resolved, materialized names. Sharing a
        // source spelling or representation cannot substitute a template
        // or a different instance for the borrowed record.
        if self
            .record_layouts
            .get(name)
            .is_some_and(|layout| layout.scalar_loan)
        {
            Ok(())
        } else {
            Err(format!(
                "record loan {name} requires a declared record or concrete generic record of borrowable scalar leaves"
            ))
        }
    }

    fn borrow_type(&self, name: &str, exclusive: bool) -> Result<Type, String> {
        let binding = self.lookup(name)?;
        let record = match &binding.ty {
            Type::Named(record) if self.structs.contains_key(record.as_str()) => {
                if exclusive && !binding.mutable {
                    return Err(format!(
                        "exclusive record loan requires a mutable record binding: {name}"
                    ));
                }
                Some(record)
            }
            Type::RecordRef(record, parent_exclusive) => {
                if exclusive && !parent_exclusive {
                    return Err("cannot reborrow a shared record reference exclusively".into());
                }
                Some(record)
            }
            _ => None,
        };
        if let Some(record) = record {
            self.check_record_loan_type(record)?;
            return Ok(Type::RecordRef(record.clone(), exclusive));
        }
        let target = if let Some((target, parent_exclusive)) = binding.ty.reference() {
            if exclusive && !parent_exclusive {
                return Err(match target {
                    Referent::Bytes => format!("mutable borrow operand '{name}' must be a mutable owner or an exclusive reference to Bytes"),
                    Referent::Scalar(_) => format!("mutable borrow operand '{name}' cannot be a shared scalar reference"),
                });
            }
            target
        } else if binding.ty == Type::OwnBytes {
            if exclusive && !binding.mutable {
                return Err(format!(
                    "mutable borrow requires a mutable owned Bytes binding: {name}"
                ));
            }
            Referent::Bytes
        } else if let Some(scalar) = ScalarPlace::from_type(&binding.ty) {
            if exclusive && !binding.mutable {
                return Err(format!(
                    "mutable borrow requires a mutable scalar binding: {name}"
                ));
            }
            Referent::Scalar(scalar)
        } else {
            return Err(format!("borrow operand '{name}' must be an owned or borrowed Bytes binding, a supported scalar place, or a reference to one"));
        };
        Ok(Type::reference_to(target, exclusive))
    }

    fn field_type(&self, ty: &Type, field: &str) -> Result<&'a Type, String> {
        let (Type::Named(name) | Type::RecordRef(name, _)) = ty else {
            return Err(format!("field {field} requires a structure"));
        };
        self.structs
            .get(name.as_str())
            .ok_or_else(|| format!("unknown structure: {name}"))?
            .fields
            .iter()
            .find(|(_, n)| n == field)
            .map(|(t, _)| t)
            .ok_or_else(|| format!("unknown field {name}.{field}"))
    }

    fn field_path_type(&self, root: &Type, path: &[String]) -> Result<&'a Type, String> {
        let (first, rest) = path.split_first().ok_or("empty record path")?;
        rest.iter()
            .try_fold(self.field_type(root, first)?, |ty, field| {
                self.field_type(ty, field)
            })
    }

    fn field_operand_type(&self, expr: &Expr) -> Result<Type, String> {
        match expr {
            Expr::Name(name, range) => Ok(self.lookup_value(name, *range)?.ty.clone()),
            // Traversing an affine prefix is not an implicit whole-value read.
            Expr::Field(object, field, range) => {
                let owner = self.field_operand_type(object)?;
                Ok(self
                    .field_type(&owner, field)
                    .inspect_err(|message| self.note_type_range(message, *range))?
                    .clone())
            }
            _ => self.expr(expr),
        }
    }

    fn affine_record(&self, ty: &Type) -> bool {
        matches!(ty, Type::Named(name) if self.record_layouts.get(name.as_str()).is_some_and(|layout| layout.owns_bytes))
    }

    fn explicit_only(&self, ty: &Type) -> bool {
        *ty == Type::OwnBytes || self.affine_wrapper(ty) || self.affine_record(ty)
    }

    fn record_literal(&self, name: &str, entries: &[(String, Expr)]) -> Result<Type, String> {
        let def = self
            .structs
            .get(name)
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
        Ok(Type::Named(name.into()))
    }

    fn inferred_call(&self, owner: &str, method: &str, args: &[Expr]) -> Result<Type, String> {
        let name = format!("{owner}::auto::{method}");
        let sig = self
            .methods
            .get(owner)
            .and_then(|methods| methods.get(method))
            .ok_or_else(|| format!("undeclared static method {owner}::{method}"))?;
        if args.len() != sig.params.len() || args.is_empty() {
            return Err(format!(
                "wrong number of arguments for {name}: expected {}, found {}",
                sig.params.len(),
                args.len()
            ));
        }
        let receiver = self.expr(&args[0])?;
        if let Type::Param(parameter) = &receiver {
            if matches!(sig.params[0].0, StaticType::SelfRef(_)) {
                return Err(format!(
                    "{name}: a borrowed static method requires ref int or ref bool"
                ));
            }
            self.prove_bound(&receiver, owner, &format!("{name} receiver"))?;
            if !sig.pure {
                return Err(format!(
                    "{name}: an abstract receiver requires a pure static method"
                ));
            }
            let resolve = |kind: &StaticType| {
                match kind {
                StaticType::Concrete(t) => Ok(t.clone()),
                StaticType::SelfType => Ok(receiver.clone()),
                StaticType::SelfRef(_) => Err(format!("{name}: a borrowed static method requires ref int or ref bool")),
                StaticType::Associated(member) => self.abstract_equality(parameter, owner, member)
                    .cloned()
                    .ok_or_else(|| format!("{name}: an associated type requires a concrete receiver or proven equality for {owner}::{member}")),
            }
            };
            let out = resolve(&sig.ret)?;
            for (arg, (formal, label)) in args[1..].iter().zip(&sig.params[1..]) {
                let want = resolve(formal)?;
                require(&self.expr(arg)?, &want, &format!("{name} argument {label}"))?;
            }
            if let Some(calls) = &self.calls {
                for tag in ScalarPlace::ALL.map(ScalarPlace::source_type) {
                    if let Some(target) = self
                        .funcs
                        .get(format!("@{owner}::{tag}::{method}").as_str())
                    {
                        calls.borrow_mut().insert(&target.name);
                    }
                }
            }
            return Ok(out);
        }

        let target_type = match receiver {
            Type::ScalarRef(scalar, _) => scalar.value_type(),
            ref value => value.clone(),
        };
        let target = method_symbol(owner, &target_type, method).ok_or_else(|| {
            format!("{name}: receiver requires an ordinary scalar (borrowed static receivers require ref int or ref bool)")
        })?;
        let f = self
            .funcs
            .get(target.as_str())
            .ok_or_else(|| format!("{name}: no implementation for receiver {receiver:?}"))?;
        require(&receiver, &f.params[0].0, &format!("{name} receiver"))?;
        if let Some(calls) = &self.calls {
            calls.borrow_mut().insert(&f.name);
        }
        for (arg, (formal, label)) in args[1..].iter().zip(&f.params[1..]) {
            require(
                &self.expr(arg)?,
                formal,
                &format!("{name} argument {label}"),
            )?;
        }
        Ok(f.ret.clone())
    }

    fn call_expr(&self, name: &str, args: &[Expr]) -> Result<Type, String> {
        if let Some((owner, method)) = inferred_method(name) {
            return self.inferred_call(owner, method, args);
        }
        let (name, explicit) = super::associated::explicit_call_parts(name)
            .map_or((name, None), |(callee, signature)| (callee, Some(signature)));
        if name == "main" {
            return Err("main is the entry point, not a callable function".into());
        }
        if self.scopes.iter().rev().any(|s| s.contains_key(name)) {
            return Err(format!("local binding is not callable: {name}"));
        }
        if let Some(builtin) = builtins::resolve(name) {
            if explicit.is_some() {
                return Err(format!(
                    "{name}: explicit type arguments require a generic function"
                ));
            }
            if let (Some(f), Some(effect), Some(effects)) =
                (self.current, builtin.external_effect, &self.external_effects)
            {
                effects.borrow_mut().entry(&f.name).or_insert(effect);
            }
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
        let f = *self
            .funcs
            .get(name)
            .ok_or_else(|| format!("unknown function: {name}"))?;
        if args.len() != f.params.len() {
            return Err(format!(
                "wrong number of arguments for {name}: expected {}, found {}",
                f.params.len(),
                args.len()
            ));
        }
        if let Some(calls) = &self.calls {
            calls.borrow_mut().insert(&f.name);
        }
        let mut inferred = BTreeMap::<&str, Type>::new();
        if let Some(signature) = explicit {
            if f.type_params.is_empty() {
                return Err(format!(
                    "{name}: explicit type arguments require a generic function"
                ));
            }
            let tags = signature.split(',');
            let count = tags.clone().count();
            if count != f.type_params.len() {
                return Err(format!("{name}: wrong number of explicit type arguments: expected {}, found {count}", f.type_params.len()));
            }
            for (parameter, tag) in f.type_params.iter().zip(tags) {
                let ty = super::associated::explicit_scalar(tag).ok_or_else(|| {
                    format!("{name}: unnormalized explicit type argument")
                })?;
                inferred.insert(parameter.as_str(), ty);
            }
        }
        for (arg, (formal, arg_name)) in args.iter().zip(&f.params) {
            let actual = self.expr(arg)?;
            let at = format!("{name} argument {arg_name}");
            infer_argument(formal, &actual, f, self.current, &mut inferred, &at)?;
        }
        for (param, marker) in &f.type_bounds {
            let actual = inferred
                .get(param.as_str())
                .ok_or_else(|| format!("{name}: cannot infer bounded parameter {param}"))?;
            self.prove_bound(actual, marker, &format!("{name} type argument {param}"))?;
        }
        for eq in &f.bound_equalities {
            let actual = inferred.get(eq.parameter.as_str()).ok_or_else(|| {
                format!("{name}: cannot infer bounded parameter {}", eq.parameter)
            })?;
            self.prove_equality(
                actual,
                eq,
                &format!("{name} type argument {}", eq.parameter),
            )?;
        }
        if let Some(owner) = self.current.filter(|_| !f.type_params.is_empty()) {
            let mut shape = Vec::with_capacity(f.type_params.len());
            for t in &f.type_params {
                let arg = inferred
                    .get(t.as_str())
                    .and_then(|ty| Argument::from_type(ty, Some(owner)))
                    .ok_or_else(|| format!("cannot infer type parameter {t} in {name}"))?;
                shape.push(arg);
            }
            self.instance_calls
                .borrow_mut()
                .entry(&owner.name)
                .or_default()
                .insert((&f.name, shape));
        }
        instantiate_result(&f.ret, f, &inferred)
    }

    fn expr(&self, exp: &Expr) -> Result<Type, String> {
        use Binary::*;
        Ok(match exp {
            Expr::Unit => Type::Void,
            Expr::Int(_) => Type::Int,
            Expr::UInt(_) => Type::UInt,
            Expr::Narrow(kind, value) if kind.admits(*value) => Type::Narrow(*kind),
            Expr::Narrow(..) => return Err("narrow integer literal is out of range".into()),
            Expr::Wide(kind, _) => Type::Wide(*kind),
            Expr::Uint256(..) => Type::Uint256,
            Expr::Float32(value) if value.is_finite() => Type::Float32,
            Expr::Float32(_) => return Err("float32 literal must be finite".into()),
            Expr::Float(value) if value.is_finite() => Type::Float,
            Expr::Float(_) => return Err("float64 literal must be finite".into()),
            Expr::Bool(_) => Type::Bool,
            Expr::Char(_) => Type::Char,
            Expr::Text(_) => Type::Text,
            Expr::Name(n, range) => {
                let b = self.lookup_value(n, *range)?;
                if b.ty == Type::OwnBytes {
                    return Err(format!(
                        "owned Bytes binding {n} requires move or an explicit borrow"
                    ));
                }
                if self.affine_record(&b.ty) {
                    return Err(format!(
                        "record {n} with owned Bytes requires an explicit move"
                    ));
                }
                if self.affine_wrapper(&b.ty) {
                    return Err(format!(
                        "affine Option/Result binding {n} requires an explicit move"
                    ));
                }
                b.ty.clone()
            }
            Expr::Move(n, _) => {
                let ty = &self.lookup(n)?.ty;
                if !self.explicit_only(ty) {
                    require(ty, &Type::OwnBytes, "move operand")?;
                }
                ty.clone()
            }
            Expr::MoveField { root, path, .. } => {
                let ty = self.field_path_type(&self.lookup(root)?.ty, path)?;
                if !self.explicit_only(ty) {
                    require(ty, &Type::OwnBytes, "move field")?;
                }
                ty.clone()
            }
            Expr::Borrow(name, _) => self.borrow_type(name, false)?,
            Expr::BorrowMut(name, _) => self.borrow_type(name, true)?,
            Expr::BorrowField {
                root,
                path,
                exclusive,
                ..
            } => {
                let b = self.lookup(root)?;
                let ty = self.field_path_type(&b.ty, path)?;
                let target = if *ty == Type::OwnBytes {
                    Referent::Bytes
                } else {
                    Referent::Scalar(ScalarPlace::from_type(ty).ok_or_else(|| {
                        format!(
                            "borrowed field {root}.{} must have type int or bool, or own Bytes",
                            path.join(".")
                        )
                    })?)
                };
                if *exclusive {
                    match b.ty {
                        Type::RecordRef(_, false) => {
                            return Err(
                                "cannot borrow a field mutably through a shared record reference"
                                    .into(),
                            )
                        }
                        Type::RecordRef(_, true) => {}
                        _ if !b.mutable => {
                            return Err(format!(
                                "mutable field borrow requires a mutable record: {root}"
                            ))
                        }
                        _ => {}
                    }
                }
                Type::reference_to(target, *exclusive)
            }
            Expr::Deref(name, _) => {
                let Type::ScalarRef(scalar, _) = self.lookup(name)?.ty else {
                    return Err(format!(
                        "dereference requires a named scalar reference: {name}"
                    ));
                };
                scalar.value_type()
            }
            Expr::VectorNew(kind) => Type::Vector(*kind),
            Expr::VectorOp(op, args) => {
                if args.len() != op.arity() {
                    return Err(format!("{} expects {} arguments", op.name(), op.arity()));
                }
                let Type::Vector(kind) = self.expr(&args[0])? else {
                    return Err(format!("{} requires a Vec operand", op.name()));
                };
                let item = kind.value_type();
                match op {
                    VectorOp::Len => Type::Int,
                    VectorOp::Push => {
                        require(&self.expr(&args[1])?, &item, "vector_push element")?;
                        Type::Vector(kind)
                    }
                    VectorOp::Get => {
                        require(&self.expr(&args[1])?, &Type::Int, "vector_get index")?;
                        Type::Option(Box::new(item))
                    }
                    VectorOp::Set => {
                        require(&self.expr(&args[1])?, &Type::Int, "vector_set index")?;
                        require(&self.expr(&args[2])?, &item, "vector_set element")?;
                        Type::Option(Box::new(Type::Vector(kind)))
                    }
                    VectorOp::Truncate => {
                        require(&self.expr(&args[1])?, &Type::Int, "vector_truncate length")?;
                        Type::Option(Box::new(Type::Vector(kind)))
                    }
                }
            }
            Expr::Tuple(values) => {
                let ty = Type::Tuple(values.iter().map(|value|self.expr(value)).collect::<Result<Vec<_>, _>>()?);
                if self.generic_copy_cells(&ty, 0).is_none() {
                    return Err("tuple requires a bounded Copy value in each position".into());
                }
                ty
            }
            Expr::TupleIndex(value, index) => {
                let Type::Tuple(items) = self.expr(value)? else {
                    return Err("numeric projection requires a Tuple value".into());
                };
                items.get(*index).cloned().ok_or("tuple projection index is out of bounds")?
            }
            Expr::Array(values) => {
                if values.is_empty() || values.len() > 64 {
                    return Err("array literal needs 1..=64 elements".into());
                }
                let first = self.expr(&values[0])?;
                if !scalar(&first) {
                    return Err("array elements must be integer, float32, float64, bool or char".into());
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
            Expr::ArrayLen(array) => {
                let Type::Array(item, _) = self.expr(array)? else {
                    return Err("array_len requires a fixed scalar array".into());
                };
                if !scalar(&item) {
                    return Err("array_len requires integer, float32, float64, bool or char array elements".into());
                }
                Type::Int
            }
            Expr::ArrayGet(array, index) => {
                let Type::Array(item, _) = self.expr(array)? else {
                    return Err("array_get requires a fixed scalar array".into());
                };
                if !scalar(&item) {
                    return Err(
                        "array_get requires integer, float32, float64, bool or char array elements".into(),
                    );
                }
                require(&self.expr(index)?, &Type::Int, "array_get index")?;
                Type::Option(item)
            }
            Expr::CastError => Type::CastError,
            Expr::Cast(target, operand) => {
                let source = self.expr(operand)?;
                if !target.admits_cast_from(&source) {
                    return Err(format!(
                        "unsupported checked cast from {source:?} to {target:?}"
                    ));
                }
                Type::Result(Box::new(target.clone()), Box::new(Type::CastError))
            }
            Expr::CodePoint(item) => {
                require(&self.expr(item)?, &Type::Char, "char_code_point")?;
                Type::Int
            }
            Expr::Try(operand) => {
                let found = self.expr(operand)?;
                let return_type = self
                    .current
                    .ok_or("postfix '?' requires an enclosing Option or Result function")?;
                let enclosing = self.return_type(&return_type.ret)?;
                match (found, enclosing) {
                    (Type::Option(item), Type::Option(_)) => *item,
                    (Type::Result(item, error), Type::Result(_, expected)) => {
                        require(&error, &expected, "postfix '?' Result error type")?;
                        *item
                    }
                    (Type::Option(_), _) => {
                        return Err(
                            "postfix '?' on Option requires an enclosing Option result".into()
                        );
                    }
                    (Type::Result(..), _) => {
                        return Err(
                            "postfix '?' on Result requires an enclosing Result result".into()
                        );
                    }
                    (other, _) => {
                        return Err(format!("postfix '?' requires a standard Option or Result operand, found {other:?}"));
                    }
                }
            }
            Expr::Unary(op, value) => {
                let t = self.expr(value)?;
                match op {
                    Unary::Neg if t.unsigned_integer() => {
                        return Err("unary minus requires a signed number".into());
                    }
                    Unary::Neg => require_numeric(&t, "unary minus")?,
                    Unary::Not => require(&t, &Type::Bool, "logical negation")?,
                    Unary::BitNot => require_integer(&t, "bitwise complement")?,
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
                    Shl | Shr | BitAnd | BitXor | BitOr => {
                        require_integer(&left, "integer shift or bitwise operator")?;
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
                    Eq | Ne if scalar(&left) || left == Type::CastError => Type::Bool,
                    Eq | Ne => return Err("equality is only supported for scalar values".into()),
                }
            }
            Expr::Call(name, args, range) => self.call_expr(name, args).inspect_err(|message| {
                // A failed nested argument can already have a more precise range.
                if self.located_type_failure.borrow().is_none() {
                    self.note_type_range(message, *range);
                }
            })?,
            Expr::Variant(name, tag, args) => {
                let def = self
                    .enums
                    .get(name.as_str())
                    .ok_or_else(|| format!("unknown enum: {name}"))?;
                let types = variant(def, tag)?;
                if args.len() != types.len() {
                    return Err(format!(
                        "wrong payload arity for {name}::{tag}: expected {}, got {}",
                        types.len(),
                        args.len()
                    ));
                }
                for (arg, ty) in args.iter().zip(types) {
                    require(&self.expr(arg)?, ty, &format!("payload of {name}::{tag}"))?;
                }
                Type::Named(name.clone())
            }
            Expr::StdVariant(ty, tag, args) => {
                let ty = self.local_type(ty)?;
                let (name, cases) = ty
                    .standard_cases()
                    .ok_or("expected Option/Result constructor type")?;
                let want = cases
                    .iter()
                    .find(|(t, _)| t == tag)
                    .map(|(_, want)| *want)
                    .ok_or_else(|| format!("unknown variant {name}::{tag}"))?;
                if args.len() != want.len() {
                    return Err(format!(
                        "wrong payload arity for {name}::{tag}: expected {}, got {}",
                        want.len(),
                        args.len()
                    ));
                }
                for (arg, ty) in args.iter().zip(want) {
                    require(&self.expr(arg)?, ty, &format!("payload of {name}::{tag}"))?;
                }
                ty
            }
            Expr::Record(name, entries) => self.record_literal(name, entries)?,
            Expr::Field(object, field, range) => {
                // Starting at a local place is not a read of the whole record.
                let ty = self.field_operand_type(object)?;
                let result = self
                    .field_type(&ty, field)
                    .inspect_err(|message| self.note_type_range(message, *range))?;
                if *result == Type::OwnBytes {
                    return Err(format!(
                        "owned Bytes field {field} requires move or an explicit borrow"
                    ));
                }
                if self.affine_record(result) {
                    return Err(format!(
                        "affine record field {field} requires an explicit move"
                    ));
                }
                if self.affine_wrapper(result) {
                    return Err(format!(
                        "affine Option/Result field {field} requires an explicit move"
                    ));
                }
                result.clone()
            }
        })
    }

    fn block(&mut self, block: &'a [Stmt], returns: &Type) -> Result<bool, String> {
        self.scopes.push(BTreeMap::new());
        let res = self.body(block, returns);
        self.scopes.pop();
        res
    }

    fn check_match(
        &mut self,
        value: &Expr,
        arms: &'a [MatchArm],
        returns: &Type,
    ) -> Result<bool, String> {
        let actual = self.expr(value)?;
        let (name, cases) = if let Some((name, cases)) = actual.standard_cases() {
            (name, cases.to_vec())
        } else if let Type::Named(name) = &actual {
            let def = *self
                .enums
                .get(name.as_str())
                .ok_or("match requires a user-defined enum value or Option/Result")?;
            (
                name.as_str(),
                def.variants
                    .iter()
                    .map(|(tag, payload)| (tag.as_str(), payload.as_slice()))
                    .collect(),
            )
        } else {
            return Err("match requires a user-defined enum value or Option/Result".into());
        };
        let mut seen = BTreeSet::new();
        let mut all_return = true;
        let mut covers_rest = false;
        for (index, arm) in arms.iter().enumerate() {
            if arm.wildcard() {
                if index + 1 != arms.len() {
                    return Err("wildcard match arm must be last".into());
                }
                if seen.len() == cases.len() {
                    return Err("wildcard match arm follows exhaustive patterns".into());
                }
                if self.explicit_only(&actual) || cases.iter()
                    .filter(|(variant, _)| !seen.contains(variant))
                    .any(|(_, payload)| payload.iter().any(|ty| self.explicit_only(ty)))
                {
                    return Err("wildcard match cannot discard a value with affine ownership".into());
                }
                covers_rest = true;
                all_return &= self.block(&arm.body, returns)?;
                continue;
            }
            if arm.enum_name != name {
                return Err(format!(
                    "wrong enum in match pattern: expected {name}, got {}",
                    arm.enum_name
                ));
            }
            let types = cases
                .iter()
                .find(|(tag, _)| *tag == arm.variant)
                .map(|(_, payload)| *payload)
                .ok_or_else(|| format!("unknown variant {name}::{}", arm.variant))?;
            if !seen.insert(arm.variant.as_str()) {
                return Err(format!("duplicate match arm {name}::{}", arm.variant));
            }
            if arm.bindings.len() != types.len() {
                return Err(format!(
                    "wrong match payload arity for {name}::{}: expected {}, got {}",
                    arm.variant,
                    types.len(),
                    arm.bindings.len()
                ));
            }
            self.scopes.push(BTreeMap::new());
            let checked = (|| {
                for (binding, ty) in arm.bindings.iter().zip(types) {
                    if binding == "_" {
                        if self.explicit_only(ty) {
                            return Err("wildcard payload cannot discard a value with affine ownership".into());
                        }
                    } else {
                        self.define(binding, ty, false)?;
                    }
                }
                self.body(&arm.body, returns)
            })();
            self.scopes.pop();
            all_return &= checked?;
        }
        let missing: Vec<_> = cases
            .iter()
            .map(|(tag, _)| *tag)
            .filter(|tag| !seen.contains(tag))
            .collect();
        if !covers_rest && !missing.is_empty() {
            return Err(format!(
                "non-exhaustive match for {name}: missing {}",
                missing.join(", ")
            ));
        }
        Ok(all_return)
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
                    initializer_range,
                    binding_range,
                } => {
                    if *mutable && matches!(ty, Type::RecordRef(..)) {
                        return Err("record reference bindings cannot be mutable".into());
                    }
                    let (ty, actual) = if let Type::Auto(at) = ty {
                        let actual = self.expr(value)?;
                        let function = self.current.ok_or("auto binding requires a function")?;
                        let slots = self
                            .inferred_locals
                            .entry(function.name.clone())
                            .or_default();
                        if slots.insert(*at, actual.clone()).is_some() {
                            return Err("duplicate inferred local source position".into());
                        }
                        (actual.clone(), actual)
                    } else {
                        (self.local_type(ty)?, self.expr(value)?)
                    };
                    if *mutable && matches!(ty, Type::RecordRef(..)) {
                        return Err("record reference bindings cannot be mutable".into());
                    }
                    let at = super::parse::range_slot_role(name)
                        .map_or_else(|| format!("initializer {name}"), str::to_owned);
                    require(&actual, &ty, &at)
                        .inspect_err(|message| self.note_type_range(message, *initializer_range))?;
                    self.define(name, &ty, *mutable)
                        .inspect_err(|message| self.note_type_range(message, *binding_range))?;
                    false
                }
                Stmt::UninitOwner { name, binding_range } => {
                    self.define(name, &Type::OwnBytes, true)
                        .inspect_err(|message| self.note_type_range(message, *binding_range))?;
                    false
                }
                Stmt::Assign {
                    name, op, value, range
                } => {
                    let var = self.lookup_value(name, *range)?;
                    if !var.mutable {
                        let message = format!("assignment to immutable binding: {name}");
                        if !name.starts_with('@') {
                            self.note_type_range(&message, *range);
                        }
                        return Err(message);
                    }
                    if *op != AssignOp::Set {
                        require_compound(*op, &var.ty, "compound assignment")?;
                    }
                    require(
                        &self.expr(value)?,
                        &var.ty,
                        &format!("assignment to {name}"),
                    )?;
                    false
                }
                Stmt::AssignField {
                    root,
                    path,
                    op,
                    value,
                    ..
                } => {
                    let var = self.lookup(root)?;
                    if !var.mutable || !matches!(var.ty, Type::Named(_)) {
                        return Err(format!(
                            "field assignment requires a mutable record: {root}"
                        ));
                    }
                    let ty = self.field_path_type(&var.ty, path)?;
                    if self.affine_record(&var.ty) {
                        if *op != AssignOp::Set {
                            return Err("compound field assignment requires a Copy record".into());
                        }
                        if !self.explicit_only(ty) {
                            require(ty, &Type::OwnBytes, "field assignment target")?;
                        }
                    } else if *op != AssignOp::Set {
                        require_compound(*op, ty, "compound field assignment")?;
                    } else if !scalar(ty)
                        && !matches!(ty, Type::Named(_))
                        && scalar_array_cells(ty).is_none()
                    {
                        return Err(
                            "field assignment target must be a scalar, fixed scalar array or Copy record".into()
                        );
                    }
                    require(&self.expr(value)?, ty, "field assignment value")?;
                    false
                }
                Stmt::AssignDeref { name, value, .. } => {
                    let Type::ScalarRef(scalar, true) = self.lookup(name)?.ty else {
                        return Err(format!(
                            "dereference assignment requires a mutable scalar reference: {name}"
                        ));
                    };
                    require(
                        &self.expr(value)?,
                        &scalar.value_type(),
                        "dereference assignment",
                    )?;
                    false
                }
                Stmt::AssignIndex {
                    name,
                    path,
                    index,
                    op,
                    value,
                    ..
                } => {
                    let var = self.lookup(name)?;
                    if !var.mutable {
                        return Err(format!("assignment to immutable binding: {name}"));
                    }
                    let array = if path.is_empty() {
                        &var.ty
                    } else {
                        if !matches!(var.ty, Type::Named(_)) || self.affine_record(&var.ty) {
                            return Err(
                                "indexed field assignment requires a mutable owned Copy record"
                                    .into(),
                            );
                        }
                        self.field_path_type(&var.ty, path)?
                    };
                    let Type::Array(item, _) = array else {
                        return Err("indexed assignment requires an array".into());
                    };
                    require(&self.expr(index)?, &Type::Int, "array index")?;
                    if *op != AssignOp::Set {
                        require_compound(*op, item, "compound assignment")?;
                    }
                    require(&self.expr(value)?, item, "array assignment")?;
                    false
                }
                Stmt::Drop(value) => {
                    let ty = self.expr(value)?;
                    if !self.explicit_only(&ty) {
                        return Err("drop requires an affine owned value".into());
                    }
                    false
                }
                Stmt::CallStatement(call) => {
                    let result = self.expr(call)?;
                    if result == Type::Never {
                        true
                    } else {
                        require(&result, &Type::Void, "standalone procedure call")?;
                        false
                    }
                }
                Stmt::Return(exp, range) => {
                    let contract = if *returns == Type::Never {
                        Err("never procedure cannot use return".into())
                    } else if *returns == Type::Void && !matches!(exp, Expr::Unit) {
                        Err("void procedure must return without a value".into())
                    } else {
                        // Do not replace a more precise error from the expression itself.
                        require(&self.expr(exp)?, returns, "return")
                    };
                    contract.inspect_err(|message| self.note_type_range(message, *range))?;
                    true
                }
                Stmt::If { cond, cond_range, yes, no } => {
                    require(&self.expr(cond)?, &Type::Bool, "if condition")
                        .inspect_err(|message| self.note_type_range(message, *cond_range))?;
                    let a = self.block(yes, returns)?;
                    let b = self.block(no, returns)?;
                    a && b
                }
                Stmt::Match { value, arms } => self.check_match(value, arms, returns)?,
                Stmt::While { cond, cond_range, body } => {
                    require(&self.expr(cond)?, &Type::Bool, "while condition")
                        .inspect_err(|message| self.note_type_range(message, *cond_range))?;
                    self.loops += 1;
                    let result = self.block(body, returns);
                    self.loops -= 1;
                    result?;
                    false // Conservative: the condition might be false before the first iteration.
                }
                Stmt::Loop(body) => {
                    self.loops += 1;
                    let result = self.block(body, returns);
                    self.loops -= 1;
                    result?;
                    // A loop may satisfy the no-fallthrough requirement
                    // without returning; the runtime budget still applies.
                    !break_targets_current_loop(body)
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

/// Reject strongly-connected call components that contain a generic function.
/// Ordinary recursive functions stay legal. Both DFS passes use explicit
/// stacks so a long valid chain cannot overflow the compiler's call stack.
fn reject_generic_cycles(p: &Program, edges: &CallEdges<'_>) -> Result<(), String> {
    if p.functions.iter().all(|f| f.type_params.is_empty()) {
        return Ok(());
    }
    let n = p.functions.len();
    let ids: BTreeMap<_, _> = p
        .functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let mut next = vec![Vec::new(); n];
    let mut prev = vec![Vec::new(); n];
    let mut self_edge = vec![false; n];
    for (&from, targets) in edges {
        let a = ids[from];
        for &to in targets {
            let b = ids[to];
            next[a].push(b);
            prev[b].push(a);
            self_edge[a] |= a == b;
        }
    }
    let mut seen = vec![false; n];
    let mut order = Vec::with_capacity(n);
    let mut stack = Vec::new();
    for root in 0..n {
        if seen[root] {
            continue;
        }
        stack.push((root, false));
        while let Some((v, exit)) = stack.pop() {
            if exit {
                order.push(v);
            } else if !seen[v] {
                seen[v] = true;
                stack.push((v, true));
                stack.extend(next[v].iter().map(|&w| (w, false)));
            }
        }
    }
    seen.fill(false);
    let mut todo = Vec::new();
    for root in order.into_iter().rev() {
        if seen[root] {
            continue;
        }
        seen[root] = true;
        todo.push(root);
        let mut size = 0;
        let mut generic = None;
        while let Some(v) = todo.pop() {
            size += 1;
            if !p.functions[v].type_params.is_empty() {
                generic = Some(v);
            }
            for &w in &prev[v] {
                if !seen[w] {
                    seen[w] = true;
                    todo.push(w);
                }
            }
        }
        if let Some(v) = generic {
            if size > 1 || self_edge[v] {
                return Err(format!(
                    "{}: recursive call cycle containing a generic function is not supported",
                    p.functions[v].name
                ));
            }
        }
    }
    Ok(())
}

/// Bound the native backend's monomorphization input, not just cycles:
/// an acyclic chain can fan out into many concrete instantiations. Start at
/// every ordinary definition (including unused ones), expand each concrete
/// generic instance once, and cap work as well as output size. Calls *to*
/// ordinary definitions need no propagation: their type context is empty.
fn bound_instances(p: &Program, edges: &InstanceCalls<'_>) -> Result<(), String> {
    let mut pending = Vec::new();
    for f in &p.functions {
        if f.type_params.is_empty() && edges.contains_key(f.name.as_str()) {
            pending.push((f.name.as_str(), Vec::<Argument>::new()));
        }
    }
    let mut seen = BTreeSet::new();
    let mut expansions = 0;
    while let Some((caller, bindings)) = pending.pop() {
        let Some(calls) = edges.get(caller) else {
            continue;
        };
        for &(callee, ref shape) in calls {
            expansions += 1;
            if expansions > MAX_INSTANCE_EDGES {
                return Err(format!(
                    "{caller}: generic call expansion budget exceeded ({MAX_INSTANCE_EDGES})"
                ));
            }
            let mut args = Vec::with_capacity(shape.len());
            for &arg in shape {
                args.push(match arg {
                    Argument::Caller(i) => *bindings.get(i).ok_or_else(|| {
                        format!("{caller}: unresolved type argument at call to {callee}")
                    })?,
                    concrete => concrete,
                });
            }
            let instance = (callee, args);
            if seen.insert(instance.clone()) {
                if seen.len() > MAX_INSTANCES {
                    return Err(format!(
                        "{callee}: generic specialization limit exceeded ({MAX_INSTANCES})"
                    ));
                }
                pending.push(instance);
            }
        }
    }
    Ok(())
}

const MAX_TRAIT_DEPTH: usize = 16;
const MAX_TRAIT_ANCESTORS: usize = 64;

/// Resolve the transitive entailment relation. Kahn's algorithm bounds
/// compiler stack use even for long cyclic malformed graphs.
fn trait_hierarchy<'a>(
    traits: &BTreeSet<&'a str>,
    edges: &'a [(String, String)],
) -> Result<BTreeMap<&'a str, BTreeSet<&'a str>>, String> {
    let mut parents = BTreeMap::<_, BTreeSet<_>>::new();
    let mut dependents = BTreeMap::<_, Vec<_>>::new();
    for (child, parent) in edges {
        let child = child.as_str();
        let parent = parent.as_str();
        if !traits.contains(child) || !traits.contains(parent) {
            return Err(format!("trait {child} has unknown supertrait {parent}"));
        }
        let direct = parents.entry(child).or_default();
        if !direct.insert(parent) {
            return Err(format!(
                "duplicate direct supertrait {parent} for trait {child}"
            ));
        }
        if direct.len() > MAX_DIRECT_TRAIT_OBLIGATIONS {
            return Err(format!(
                "trait {child} exceeds {MAX_DIRECT_TRAIT_OBLIGATIONS} direct supertraits"
            ));
        }
        dependents.entry(parent).or_default().push(child);
    }

    let mut pending: BTreeMap<_, _> = parents.iter().map(|(&c, p)| (c, p.len())).collect();
    let mut ready: Vec<_> = dependents
        .keys()
        .copied()
        .filter(|t| !parents.contains_key(t))
        .collect();
    let mut done = BTreeMap::<_, (BTreeSet<_>, usize)>::new();
    while let Some(t) = ready.pop() {
        let mut ancestors = BTreeSet::new();
        let mut depth = 0;
        if let Some(direct) = parents.get(t) {
            for &parent in direct {
                let (inherited, parent_depth) = &done[parent];
                depth = depth.max(parent_depth + 1);
                ancestors.insert(parent);
                ancestors.extend(inherited.iter().copied());
                if depth > MAX_TRAIT_DEPTH || ancestors.len() > MAX_TRAIT_ANCESTORS {
                    return Err(format!("supertrait hierarchy of {t} exceeds depth {MAX_TRAIT_DEPTH} or {MAX_TRAIT_ANCESTORS} distinct ancestors"));
                }
            }
        }
        done.insert(t, (ancestors, depth));
        for &child in dependents.get(t).into_iter().flatten() {
            let left = pending.get_mut(child).expect("child has a parent");
            *left -= 1;
            if *left == 0 {
                ready.push(child);
            }
        }
    }
    if let Some((name, _)) = pending.iter().find(|(_, count)| **count != 0) {
        return Err(format!("cyclic supertrait requirements involving {name}"));
    }
    Ok(done
        .into_iter()
        .map(|(name, (ancestors, _))| (name, ancestors))
        .collect())
}

#[cfg(test)]
pub fn check(p: &Program) -> Result<(), String> {
    infer_types(p, &mut None).map(|_| ())
}

pub(super) fn infer_types(
    p: &Program,
    primary: &mut Option<PrimaryLocation>,
) -> Result<super::inference::Types, String> {
    let mut c = Checker {
        structs: BTreeMap::new(),
        record_layouts: BTreeMap::new(),
        record_templates: BTreeSet::new(),
        enum_templates: BTreeSet::new(),
        enums: BTreeMap::new(),
        enum_cells: BTreeMap::new(),
        traits: BTreeSet::new(),
        trait_ancestors: BTreeMap::new(),
        methods: BTreeMap::new(),
        trait_impls: BTreeSet::new(),
        associated_impl_types: BTreeMap::new(),
        funcs: BTreeMap::new(),
        scopes: Vec::new(),
        current: None,
        located_type_failure: RefCell::default(),
        calls: None,
        external_effects: None,
        instance_calls: RefCell::default(),
        inferred_locals: BTreeMap::new(),
        loops: 0,
        frame_cells: 0,
    };
    c.record_templates.extend(p.record_templates.iter().map(String::as_str));
    c.enum_templates.extend(p.enum_templates.iter().map(String::as_str));
    for name in &p.traits {
        name_ok(name, false)?;
        if builtins::resolve(name).is_some() {
            return Err(format!("trait name reserved by runtime: {name}"));
        }
        if !c.traits.insert(name) {
            return Err(format!("duplicate marker trait: {name}"));
        }
    }
    c.trait_ancestors = trait_hierarchy(&c.traits, &p.trait_parents)?;
    let associated = super::associated::declarations(p)?;
    // Qualified symbols begin with @ (not an identifier byte in source).
    let mut signatures: BTreeMap<&str, BTreeMap<&str, &StaticSignature>> = BTreeMap::new();
    for sig in &p.static_methods {
        name_ok(&sig.method, false)?;
        super::associated::check_signature(sig, associated.get(sig.trait_name.as_str()))?;
        // Validate the declaration itself even when no impl inherits its body.
        // Overriding a default must not make a reserved parameter name legal.
        for (_, name) in &sig.params {
            name_ok(name, false)
                .map_err(|why| format!("{}::{} parameter: {why}", sig.trait_name, sig.method))?;
        }
        let methods = signatures.entry(&sig.trait_name).or_default();
        if methods.insert(&sig.method, sig).is_some() {
            return Err(format!(
                "duplicate static method {}::{}",
                sig.trait_name, sig.method
            ));
        }
    }
    for sig in &p.static_methods {
        super::associated::check_default_calls(sig, &signatures)?;
    }
    let lowered: BTreeMap<&str, &Function> = p
        .functions
        .iter()
        .filter(|f| f.name.starts_with('@'))
        .map(|f| (f.name.as_str(), f))
        .collect();
    let mut validated = BTreeSet::new();
    let mut pure_methods = BTreeSet::new();
    for imp in &p.impls {
        let name = imp.trait_name.as_str();
        if !c.traits.contains(name) {
            return Err(format!("unknown marker trait in impl: {name}"));
        }
        let ty = Argument::from_type(&imp.ty, None).ok_or_else(|| {
            format!(
                "marker impl {name} target must be a scalar or Copy runtime value, not {:?}",
                imp.ty
            )
        })?;
        if !c.trait_impls.insert((name, ty)) {
            return Err(format!("duplicate marker impl {name} for {:?}", imp.ty));
        }
        super::associated::check_impl(imp, associated.get(name))?;
        for (member, resolved) in &imp.associated_types {
            c.associated_impl_types
                .insert((name, ty, member.as_str()), resolved);
        }
        let expected = signatures.get(name);
        let mut supplied = BTreeSet::new();
        if expected.is_some() && scalar_tag(&imp.ty).is_none() {
            return Err(format!("static impl {name} requires a scalar type"));
        }
        if ScalarPlace::trait_receiver(&imp.ty).is_none()
            && expected.is_some_and(|methods| {
                methods
                    .values()
                    .any(|sig| matches!(sig.params.first(), Some((StaticType::SelfRef(_), _))))
            })
        {
            return Err(format!(
                "borrowed static trait receiver requires int or bool target: {name}"
            ));
        }
        for method in &imp.methods {
            let sig = expected
                .and_then(|m| m.get(method.as_str()))
                .ok_or_else(|| format!("undeclared static method {name}::{method}"))?;
            if !supplied.insert(method.as_str()) {
                return Err(format!("duplicate static method {name}::{method}"));
            }
            let symbol = method_symbol(name, &imp.ty, method).ok_or("invalid static target")?;
            let fun = lowered
                .get(symbol.as_str())
                .ok_or("missing lowered static method")?;
            let (ret, params) = sig.resolve(imp)?;
            if ret != fun.ret || !params.iter().eq(fun.params.iter().map(|(ty, _)| ty)) {
                return Err(format!(
                    "static method signature mismatch for {name}::{method}"
                ));
            }
            if sig.pure {
                pure_methods.insert(fun.name.as_str());
            }
            validated.insert(symbol);
        }
        if let Some(methods) = expected {
            if let Some(key) = methods.keys().find(|k| !supplied.contains(**k)) {
                return Err(format!("missing static method {name}::{key}"));
            }
        }
    }
    // Validate prerequisites independent of source/import order.
    for imp in &p.impls {
        let target = Argument::from_type(&imp.ty, None).expect("impl target already checked");
        if let Some((child, parents)) = c.trait_ancestors.get_key_value(imp.trait_name.as_str()) {
            for parent in parents {
                if !c.trait_impls.contains(&(parent, target)) {
                    return Err(format!("marker impl {child} for {:?} requires explicit impl of supertrait {parent}", imp.ty));
                }
            }
        }
    }
    for def in &p.enums {
        if let Some((template, _)) = super::generic_records::split_application(&def.name) {
            c.enum_templates.insert(template);
        } else {
            name_ok(&def.name, false)?;
        }
        if c.traits.contains(def.name.as_str()) || c.enums.insert(&def.name, def).is_some() {
            return Err(format!("duplicate top-level name: {}", def.name));
        }
        if !(1..=MAX_VARIANTS).contains(&def.variants.len()) {
            return Err(format!(
                "enum {} requires 1..={MAX_VARIANTS} variants",
                def.name
            ));
        }
        let mut names = BTreeSet::new();
        let mut cells = 1;
        for (tag, types) in &def.variants {
            name_ok(tag, false)?;
            if !names.insert(tag) {
                return Err(format!("duplicate enum variant {}::{tag}", def.name));
            }
            let width = (types.len() <= MAX_PAYLOADS)
                .then(|| {
                    types.iter().try_fold(1, |cells, ty| {
                        Some(cells + ty.aggregate_copy_cells(0)?)
                    })
                })
                .flatten()
                .ok_or_else(|| format!("unsupported payload in {}::{tag}: expected up to {MAX_PAYLOADS} bounded Copy payloads", def.name))?;
            if width > MAX_ENUM_CELLS {
                return Err(format!(
                    "enum {}::{tag} exceeds {MAX_ENUM_CELLS} transitive layout cells",
                    def.name
                ));
            }
            cells = cells.max(width);
        }
        c.enum_cells.insert(&def.name, cells);
    }
    for s in &p.structs {
        if let Some((template, _)) = super::generic_records::split_application(&s.name) {
            c.record_templates.insert(template);
        } else {
            name_ok(&s.name, false)?;
        }
        if c.traits.contains(s.name.as_str()) || c.enums.contains_key(s.name.as_str()) {
            return Err(format!("duplicate top-level name: {}", s.name));
        }
        if c.structs.insert(&s.name, s).is_some() {
            return Err(format!("duplicate structure: {}", s.name));
        }
        let mut seen = BTreeSet::new();
        if s.fields.len() > MAX_RECORD_FIELDS {
            return Err(format!(
                "structure {} exceeds {MAX_RECORD_FIELDS} fields",
                s.name
            ));
        }
        for (t, f) in &s.fields {
            name_ok(f, false)?;
            if matches!(t, Type::RefBytes | Type::MutRefBytes) {
                return Err(format!(
                    "structure field {}.{f} cannot store borrowed Bytes",
                    s.name
                ));
            }
            if matches!(t, Type::ScalarRef(..)) {
                return Err(format!(
                    "structure field {}.{f} cannot store scalar references",
                    s.name
                ));
            }
            if !seen.insert(f) {
                return Err(format!("duplicate field declaration {}.{f}", s.name));
            }
        }
    }
    let mut active = BTreeSet::new();
    for &name in c.structs.keys() {
        record_layout(&c.structs, &mut c.record_layouts, &mut active, name)?;
    }
    for f in &p.functions {
        if !validated.contains(&f.name) {
            name_ok(&f.name, true)?;
        }
        if builtins::resolve(&f.name).is_some() {
            return Err(format!("function name reserved by runtime: {}", f.name));
        }
        if c.structs.contains_key(f.name.as_str())
            || c.enums.contains_key(f.name.as_str())
            || c.traits.contains(f.name.as_str())
            || c.funcs.insert(&f.name, f).is_some()
        {
            return Err(format!("duplicate top-level name: {}", f.name));
        }
    }
    c.methods = signatures;
    let entry = c.funcs.get("main").ok_or("missing int main()")?;
    if !entry.type_params.is_empty() {
        return Err("entry point main cannot be generic".into());
    }
    if entry.ret != Type::Int || !entry.params.is_empty() {
        return Err("entry point must be int main() or int64 main()".into());
    }
    let check_effects = !pure_methods.is_empty() || p.functions.iter().any(|f| f.pure);
    let check_cycles = p.functions.iter().any(|f| !f.type_params.is_empty());
    c.calls = (check_effects || check_cycles).then(RefCell::default);
    c.external_effects = check_effects.then(RefCell::default);
    let mut edges = CallEdges::new();
    for f in &p.functions {
        c.located_type_failure.get_mut().take();
        (|| {
            c.current = Some(f);
            if f.type_params.len() > 8 {
                return Err("at most 8 type parameters are supported".into());
            }
            let mut seen = BTreeSet::new();
            for t in &f.type_params {
                name_ok(t, false)?;
                if !seen.insert(t) {
                    return Err(format!("duplicate type parameter: {t}"));
                }
                if c.record_name(t) {
                    return Err(format!("type parameter {t} shadows a structure"));
                }
                if c.enum_name(t) {
                    return Err(format!("type parameter {t} shadows an enum"));
                }
                if c.traits.contains(t.as_str()) {
                    return Err(format!("type parameter {t} shadows a marker trait"));
                }
                if !f.params.iter().any(|(ty, _)| inferred_from_input(ty, t, f)) {
                    return Err(format!("cannot infer type parameter {t}: it must appear directly or within Option/Result/Tuple in a formal parameter"));
                }
            }
            let mut bounded = BTreeMap::<_, BTreeSet<_>>::new();
            for (p, marker) in &f.type_bounds {
                if !seen.contains(p) {
                    return Err(format!("marker bound on undeclared type parameter: {p}"));
                }
                let bounds = bounded.entry(p).or_default();
                if !bounds.insert(marker) {
                    return Err(format!("duplicate marker bound {marker} on type parameter: {p}"));
                }
                if bounds.len() > MAX_DIRECT_TRAIT_OBLIGATIONS {
                    return Err(format!("maximum {MAX_DIRECT_TRAIT_OBLIGATIONS} bounds per type parameter"));
                }
                if !c.traits.contains(marker.as_str()) {
                    return Err(format!("unknown marker trait: {marker}"));
                }
            }
            let mut equalities = BTreeMap::<_, BTreeSet<_>>::new();
            for eq in &f.bound_equalities {
                let owner = eq.trait_name.as_str();
                if !bounded.get(&eq.parameter).is_some_and(|markers| markers.contains(&eq.trait_name)) {
                    return Err(format!("associated equality on {} requires direct bound {owner}", eq.parameter));
                }
                if !associated.get(owner).is_some_and(|members| members.contains(eq.member.as_str())) {
                    return Err(format!("undeclared associated type {owner}::{} in bound on {}", eq.member, eq.parameter));
                }
                let members = equalities.entry((&eq.parameter, owner)).or_default();
                if !members.insert(eq.member.as_str()) {
                    return Err(format!("duplicate associated equality {owner}::{} on {}", eq.member, eq.parameter));
                }
                if members.len() > MAX_ASSOC_EQUALITIES || scalar_tag(&eq.ty).is_none() {
                    return Err(format!("associated bound allows at most {MAX_ASSOC_EQUALITIES} scalar equalities"));
                }
            }
            if let Type::RecordRef(record, exclusive) = &f.ret {
                let origin = f.return_borrow.as_deref().ok_or(
                    "returning a record reference requires 'from PARAMETER'",
                )?;
                if f.return_borrow_projection().is_some() {
                    return Err("a whole-record reference result requires an unprojected 'from PARAMETER'".into());
                }
                let input = f.return_borrow_parameter().map(|index| &f.params[index].0);
                let Some(Type::RecordRef(input_record, input_exclusive)) = input else {
                    return Err(format!("record return lifetime origin '{origin}' must name a borrowed record parameter"));
                };
                if input_record != record {
                    return Err(format!("record return lifetime origin '{origin}' must have the same nominal record type as the result"));
                }
                if *exclusive && !input_exclusive {
                    return Err("an exclusive record result requires an exclusive record parameter".into());
                }
            } else if let Some(path) = f.return_borrow_projection() {
                let Some((Referent::Scalar(scalar), exclusive)) = f.ret.reference() else {
                    return Err("a projected lifetime origin requires an int or bool reference result".into());
                };
                let Some(index) = f.return_borrow_parameter() else {
                    return Err("a projected lifetime origin must name a borrowed record parameter".into());
                };
                let input = &f.params[index].0;
                let Type::RecordRef(record, input_exclusive) = input else {
                    return Err("a projected lifetime origin must name a borrowed record parameter".into());
                };
                if exclusive && !input_exclusive {
                    return Err("an exclusive projected result requires an exclusive record parameter".into());
                }
                c.check_record_loan_type(record)?;
                let components = path.split('.').map(str::to_owned).collect::<Vec<_>>();
                if components.len() > MAX_RECORD_DEPTH {
                    return Err("return origin path exceeds the 8-field limit".into());
                }
                let leaf = c.field_path_type(input, &components)?;
                require(leaf, &scalar.value_type(), "projected return origin field")?;
            } else {
            match (f.ret.reference(), &f.return_borrow) {
                (Some((referent, exclusive)), Some(origin)) => {
                    let origin_type = f
                        .return_borrow_parameter()
                        .and_then(|index| f.params[index].0.reference());
                    let valid = origin_type.is_some_and(|(source, mutable)| {
                        source == referent && (!exclusive || mutable)
                    });
                    if !valid {
                        let requirement = match (referent, exclusive) {
                            (Referent::Bytes, false) => "a borrowed Bytes parameter".to_owned(),
                            (Referent::Bytes, true) => "a mut ref Bytes parameter".to_owned(),
                            (Referent::Scalar(scalar), false) => {
                                format!("a borrowed {} parameter", scalar.source_type())
                            }
                            (Referent::Scalar(scalar), true) => {
                                format!("a mut ref {} parameter", scalar.source_type())
                            }
                        };
                        let kind = if referent == Referent::Bytes && exclusive {
                            "exclusive "
                        } else {
                            ""
                        };
                        return Err(format!("{kind}return lifetime origin '{origin}' must name {requirement}"));
                    }
                }
                (Some((Referent::Bytes, _)), None) => {
                    return Err("returning borrowed Bytes requires 'from PARAMETER'".into());
                }
                (Some((Referent::Scalar(_), _)), None) => {
                    return Err("returning a scalar reference requires 'from PARAMETER'".into());
                }
                (None, Some(_)) => {
                    return Err("'from PARAMETER' requires a 'ref Bytes' or 'mut ref Bytes' result, or a scalar reference result".into());
                }
                (None, None) => {}
            }
            }
            let ret = c.return_type(&f.ret)?;
            c.frame_cells = 0;
            c.scopes.push(BTreeMap::new());
            for (ty, name) in &f.params {
                let resolved = c.local_type(ty)?;
                c.define(name, &resolved, false)?;
            }
            let definite = c.body(&f.body, &ret)?;
            c.scopes.pop();
            if !definite && ret != Type::Void {
                return Err(
                    "not all paths provably return (a while loop alone does not count)".into(),
                );
            }
            Ok(())
        })()
        .map_err(|msg: String| {
            if let Some((origin, location)) = c.located_type_failure.get_mut().take() {
                if origin == msg {
                    *primary = Some(location);
                }
            }
            format!("{}: {msg}", f.name)
        })?;
        if let Some(calls) = &mut c.calls {
            let targets = calls.get_mut();
            if !targets.is_empty() {
                edges.insert(f.name.as_str(), std::mem::take(targets));
            }
        }
    }
    reject_generic_cycles(p, &edges)?;
    if let Some(effects) = c.external_effects {
        super::effects::check(p, &edges, effects.into_inner(), &pure_methods)?;
    }
    bound_instances(p, &c.instance_calls.into_inner())?;
    Ok(c.inferred_locals)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn checker() -> Checker<'static> {
        Checker {
            structs: BTreeMap::new(),
            record_layouts: BTreeMap::new(),
            record_templates: BTreeSet::new(),
            enum_templates: BTreeSet::new(),
            enums: BTreeMap::new(),
            enum_cells: BTreeMap::new(),
            traits: BTreeSet::new(),
            trait_ancestors: BTreeMap::new(),
            methods: BTreeMap::new(),
            trait_impls: BTreeSet::new(),
            associated_impl_types: BTreeMap::new(),
            funcs: BTreeMap::new(),
            scopes: vec![BTreeMap::new()],
            current: None,
            located_type_failure: RefCell::default(),
            calls: None,
            external_effects: None,
            instance_calls: RefCell::default(),
            inferred_locals: BTreeMap::new(),
            loops: 0,
            frame_cells: 0,
        }
    }

    fn name(n: &str) -> Expr {
        Expr::Name(n.into(), TextRange::default())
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
            ("ir", Type::IntResult),
            ("br", Type::BytesResult),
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
                    range: TextRange::default(),
                    op,
                    value: value(),
                },
                Stmt::AssignIndex {
                    name: "a".into(),
                    path: Vec::new(),
                    range: TextRange::default(),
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
                        record_layouts: BTreeMap::new(),
                        record_templates: BTreeSet::new(),
                        enum_templates: BTreeSet::new(),
                        enums: BTreeMap::new(),
                        enum_cells: BTreeMap::new(),
                        traits: BTreeSet::new(),
                        trait_ancestors: BTreeMap::new(),
                        methods: BTreeMap::new(),
                        trait_impls: BTreeSet::new(),
                        associated_impl_types: BTreeMap::new(),
                        funcs: BTreeMap::new(),
                        scopes: vec![BTreeMap::new()],
                        current: None,
                        located_type_failure: RefCell::default(),
                        calls: None,
                        external_effects: None,
                        instance_calls: RefCell::default(),
                        inferred_locals: BTreeMap::new(),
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

    fn source(source: &str) -> Result<(), String> {
        check(&super::super::parse::parse(source).expect("well-formed checker test program"))
    }

    #[test]
    fn inferred_calls_substitute_in_callee_scope_once() {
        source(
            r#"
          A first<A,B>(A a, B b) { return a; }
          V swap_names<V,U>(V v, U u) { return first(v,u); }
          T id<T>(T x) { mut T y=x; y=x; return y; }
          T forward<U,T>(U a, T b) { return id(swap_names(b,a)); }
          int main() {
            bool yes = id(true);
            float64 n = id(2.5);
            string s = forward(false, "x");
            Bytes b = id(bytes_from_utf8(s));
            Json j = id(json_object());
            IntVec v = id(vec_new());
            return forward(s, id(17));
          }"#,
        )
        .unwrap();
    }

    #[test]
    fn eight_bindings_and_forward_declarations_are_supported() {
        source(
            r#"int main() { return last(1,2.0,false,"t",json_object(),vec_new(),true,8); }
          H last<A,B,C,D,E,F,G,H>(A a,B b,C c,D d,E e,F f,G g,H h) { return h; }"#,
        )
        .unwrap();
    }

    #[test]
    fn rejects_non_inferable_mixed_shadowed_and_aggregate_type_arguments() {
        for (src,error) in [
            ("T pick<T>(T a,T b) {return a;} int main(){return pick(1,true);}","type mismatch"),
            ("T pick<T>(T a,T b) {return a;} T mix<U,T>(U a,T b){return pick(a,b);} int main(){return 0;}","type mismatch"),
            ("T absent<T>(int x){return x;} int main(){return 0;}","must appear directly"),
            ("struct Node {int v;} T bad<Node,T>(Node n,T x){return x;} int main(){return 0;}","shadows a structure"),
            ("T bad<T>(T x){T T=x;return T;} int main(){return 0;}","shadows type name"),
            ("T bad<T>(T T){return T;} int main(){return 0;}","shadows type name"),
            ("int main<T>() {return 0;}","main cannot be generic"),
            ("T id<T>(T x){return x;} int main(){int[2] a=id([1,2]); return a[0];}","generic argument"),
            ("struct Node {int a;} T id<T>(T x){return x;} int main(){Node n=id(Node {a:1});return n.a;}","generic argument"),
            ("T bad<T>(T a,T[2] b){return a;} int main(){return 0;}","arrays need"),
            ("T leak<T>(T a){return a;} T bad(T a){return a;} int main(){return 0;}","unknown type"),
            ("T bad<T,U>(T a,U b){return b;} int main(){return 0;}","type mismatch"),
            ("T bad<T,U>(T a,U b){mut T c=a;c=b;return c;} int main(){return 0;}","type mismatch"),
            ("int f(int x){return x;} T bad<T>(T a){return f(a);} int main(){return 0;}","type mismatch"),
        ] {
            let got=source(src).unwrap_err();
            assert!(got.contains(error),"{src}: {got}");
        }
    }

    #[test]
    fn opaque_types_have_no_operators_or_aggregate_access() {
        for (body, error) in [
            ("return x+x;", "arithmetic"),
            ("bool b=x==x; return x;", "equality"),
            ("bool b=x<x; return x;", "comparison"),
            ("if(x){return x;} return x;", "if condition"),
            ("mut T y=x; y+=x; return x;", "compound assignment"),
            ("return x[0];", "indexing requires an array"),
            ("return x.y;", "requires a structure"),
            ("return bytes_slice(x,0,1);", "type mismatch"),
        ] {
            let s = format!("T f<T>(T x){{{body}}} int main(){{return 0;}}");
            let got = source(&s).unwrap_err();
            assert!(got.contains(error), "{s}: {got}");
        }
    }

    #[test]
    fn typed_results_support_storage_identity_and_not_interchange() {
        source(
            "struct Pair{IntResult value; BytesResult data;}
          T id<T>(T x){return x;}
          IntResult take(Pair p){return id(p.value);}
          BytesResult keep(BytesResult r){mut BytesResult copy=id(r); copy=r; return copy;}
          int main(){return 0;}",
        )
        .unwrap();
        for src in [
            "IntResult f(BytesResult r){return r;} int main(){return 0;}",
            "bool f(IntResult a,IntResult b){return a==b;} int main(){return 0;}",
            "BytesResult[2] f(BytesResult a){return [a,a];} int main(){return 0;}",
        ] {
            assert!(source(src).is_err(), "{src}");
        }
    }

    #[test]
    fn rejects_direct_and_indirect_generic_cycles_but_not_ordinary_recursion() {
        for functions in [
            "T r<T>(T x){return r(x);}",
            "T a<T>(T x){return b(x);} U b<U>(U u){return a(u);}",
            "int a<T>(T x){return b();} int b(){return c();} int c(){return a(1);}",
            "int a<T>(T x){if(false){return a(true);} return 0;}",
        ] {
            let s = format!("{functions} int main(){{return 0;}}");
            assert!(
                source(&s).unwrap_err().contains("recursive call cycle"),
                "{s}"
            );
        }
        source("T id<T>(T x){return x;} int a(int n){return b(n);} int b(int n){if(n==0){return id(1);}return a(n-1);} int main(){return a(2);}").unwrap();
    }

    #[test]
    fn declaration_limits_apply_even_to_direct_ast_clients() {
        for (params, error) in [
            (vec!["T", "T"], "duplicate type parameter"),
            (
                vec!["T", "U", "V", "W", "X", "Y", "Z", "A", "B"],
                "at most 8",
            ),
            (vec!["IntResult"], "invalid or reserved"),
        ] {
            let mut p = super::super::parse::parse("T id<T>(T x){return x;} int main(){return 0;}")
                .unwrap();
            p.functions[0].type_params = params.into_iter().map(str::to_owned).collect();
            assert!(check(&p).unwrap_err().contains(error));
        }
    }

    #[test]
    fn opaque_params_preserve_the_existing_frame_budget() {
        let good = (0..511).map(|i| format!("T v{i}=x;")).collect::<String>();
        source(&format!(
            "T f<T>(T x){{{good} return x;}} int main(){{return 0;}}"
        ))
        .unwrap();
        assert!(source(&format!(
            "T f<T>(T x){{{good} T extra=x;return x;}} int main(){{return 0;}}"
        ))
        .unwrap_err()
        .contains("512 scalar cells"));
    }

    /// Each layer adds one parameter position with four possible concrete
    /// types. There is no recursive call and no type constructor.
    fn fanout(layers: usize, leaf: &str) -> String {
        let choices = ["1", "true", "2.0", r#""x""#];
        let mut s = String::new();
        for level in 0..=layers {
            let vars = (0..level).map(|i| format!("v{i}")).collect::<Vec<_>>();
            if level == 0 {
                s.push_str("int main(){");
            } else {
                let ts = (0..level).map(|i| format!("T{i}")).collect::<Vec<_>>();
                let params = ts
                    .iter()
                    .zip(&vars)
                    .map(|(t, v)| format!("{t} {v}"))
                    .collect::<Vec<_>>();
                s.push_str(&format!(
                    "int g{level}<{}>({}){{",
                    ts.join(","),
                    params.join(",")
                ));
            }
            if level == layers {
                s.push_str(leaf);
            } else {
                let prefix = if vars.is_empty() {
                    String::new()
                } else {
                    vars.join(",") + ","
                };
                let calls = choices
                    .iter()
                    .map(|x| format!("g{}({prefix}{x})", level + 1))
                    .collect::<Vec<_>>();
                s.push_str(&format!("return {};", calls.join("+")));
            }
            s.push('}');
        }
        s
    }

    #[test]
    fn rejects_excessive_distinct_specializations_even_on_acyclic_graphs() {
        source(&fanout(4, "return 0;")).unwrap(); // 4+16+64+256 distinct instances
        assert!(source(&fanout(5, "return 0;"))
            .unwrap_err()
            .contains("generic specialization limit exceeded (1024)"));
    }

    #[test]
    fn bounds_symbolic_edge_expansion_even_if_concrete_sinks_coincide() {
        let items = ["v0", "v1", "v2", "v3", "1", "true", "2.0", r#""x""#];
        let mut leaf = String::new();
        // 257 different call shapes, in 256 instances. All map to at most
        // 4^3 concrete sink instances; the *edge work* limit triggers first.
        for i in 0..257 {
            leaf.push_str(&format!(
                "int a{i}=sink({},{},{});",
                items[i / 64],
                items[(i / 8) % 8],
                items[i % 8]
            ));
        }
        leaf.push_str("return 0;");
        let src = fanout(4, &leaf) + "int sink<A,B,C>(A a,B b,C c){return 0;}";
        assert!(source(&src)
            .unwrap_err()
            .contains("generic call expansion budget exceeded (65536)"));
    }

    #[test]
    fn marker_impls_support_concrete_and_forwarded_arguments() {
        source(
            r#"
          int main() {
            Bytes b = identity(bytes_from_utf8("proof"));
            return forward(3, b);
          }
          T identity<T: Verified>(T x) { return x; }
          R forward<U: Verified, R: Verified>(R a, U b) {
            U copied = identity(b);
            return identity(a);
          }
          trait Verified {}
          impl Verified for int64 {}
          impl Verified for Bytes {}
        "#,
        )
        .unwrap();
    }

    #[test]
    fn marker_traits_require_explicit_exact_impl_or_caller_bound() {
        let start = "trait Tagged {} trait Other {} impl Tagged for int {} impl Other for int {} T id<T: Tagged>(T v){return v;} ";
        for (src, error) in [
            (
                "int main(){bool x=id(true);return 0;}",
                "does not satisfy marker trait Tagged",
            ),
            (
                "T forward<T>(T x){return id(x);} int main(){return forward(1);}",
                "does not satisfy marker trait Tagged",
            ),
            (
                "T forward<T: Other>(T x){return id(x);} int main(){return forward(1);}",
                "does not satisfy marker trait Tagged",
            ),
            (
                "T forward<T: Unknown>(T x){return x;} int main(){return 0;}",
                "unknown marker trait",
            ),
            (
                "T forward<Tagged,T>(Tagged t,T x){return x;} int main(){return 0;}",
                "shadows a marker trait",
            ),
            (
                "trait Tagged {} int main(){return 0;}",
                "duplicate marker trait",
            ),
            (
                "impl Tagged for int64 {} int main(){return 0;}",
                "duplicate marker impl",
            ),
            (
                "impl Unknown for int {} int main(){return 0;}",
                "unknown marker trait in impl",
            ),
            (
                "impl Tagged for int[2] {} int main(){return 0;}",
                "marker impl Tagged target",
            ),
            (
                "impl Tagged for own Bytes {} int main(){return 0;}",
                "marker impl Tagged target",
            ),
            (
                "struct Point {int x;} impl Tagged for Point {} int main(){return 0;}",
                "marker impl Tagged target",
            ),
            (
                "struct Tagged {int v;} int main(){return 0;}",
                "duplicate top-level name",
            ),
            (
                "int Tagged(){return 0;} int main(){return 0;}",
                "duplicate top-level name",
            ),
        ] {
            let got = source(&(start.to_owned() + src)).unwrap_err();
            assert!(got.contains(error), "{src}: {got}");
        }
    }

    #[test]
    fn invalid_bounds_rejected_for_direct_ast_users() {
        for (bounds, err) in [
            (vec![("Q", "Marker")], "undeclared type parameter"),
            (
                vec![("T", "Marker"), ("T", "Marker")],
                "duplicate marker bound",
            ),
        ] {
            let mut p = super::super::parse::parse(
                "trait Marker {} T id<T>(T x){return x;} int main(){return 0;}",
            )
            .unwrap();
            p.functions[0].type_bounds = bounds
                .into_iter()
                .map(|(p, m)| (p.into(), m.into()))
                .collect();
            assert!(check(&p).unwrap_err().contains(err));
        }
    }

    #[test]
    fn ownership_metadata_types_allow_move_and_typed_borrows() {
        source(
            r#"
            own Bytes forward(own Bytes v){ return move v; }
            Bytes read(ref Bytes r){ return borrow_bytes(r); }
            int replace(mut ref Bytes r, Bytes v){ return replace_bytes(r,v); }
            int main(){
                Bytes original=bytes_from_utf8("hello");
                mut own Bytes b=own_bytes(original);
                ref Bytes r=ref b;
                Bytes snapshot=read(r);
                int status=replace(mut ref b,snapshot);
                own Bytes c=forward(move b);
                b=own_bytes(original);
                return bytes_len(read(ref c))+bytes_len(read(ref b))+status;
            }
        "#,
        )
        .unwrap();
    }

    #[test]
    fn ownership_type_errors_are_detected_before_native_analysis() {
        let pre = r#"T id<T>(T x){return x;} own Bytes receive(own Bytes x){return move x;}
                     int main(){Bytes raw=bytes_from_utf8("xyz");own Bytes b=own_bytes(raw);"#;
        for (tail, err) in [
            (
                "own Bytes c=b;return 0;}",
                "requires move or an explicit borrow",
            ),
            (
                "own Bytes c=receive(b);return 0;}",
                "requires move or an explicit borrow",
            ),
            ("own Bytes c=receive(move raw);return 0;}", "move operand"),
            ("Bytes c=borrow_bytes(ref raw);return 0;}", "borrow operand"),
            (
                "int c=replace_bytes(mut ref b,raw);return c;}",
                "requires a mutable owned Bytes binding",
            ),
            (
                "Bytes c=borrow_bytes(b);return 0;}",
                "requires move or an explicit borrow",
            ),
            ("own Bytes c=id(move b);return 0;}", "generic argument"),
            ("ref Bytes c=id(ref b);return 0;}", "generic argument"),
            ("own Bytes[1] c=move b;return 0;}", "arrays need"),
            ("ref Bytes[1] c=ref b;return 0;}", "arrays need"),
        ] {
            let got = source(&(pre.to_owned() + tail)).unwrap_err();
            assert!(got.contains(err), "{tail}: {got}");
        }
        for (src, err) in [
            (
                "ref Bytes f(own Bytes a){return ref a;} int main(){return 0;}",
                "returning borrowed Bytes",
            ),
            (
                "mut ref Bytes f(mut ref Bytes a){return a;} int main(){return 0;}",
                "returning borrowed Bytes",
            ),
            (
                "struct Inner {own Bytes v;} struct Outer {Inner rec;} ref Bytes f(Outer r) from r {return ref r.rec.v;} int main(){return 0;}",
                "must name a borrowed Bytes parameter",
            ),
            (
                "struct Rec {ref Bytes v;} int main(){return 0;}",
                "cannot store borrowed Bytes",
            ),
            (
                "own Bytes f(own Bytes a){return a;} int main(){return 0;}",
                "requires move or an explicit borrow",
            ),
        ] {
            let got = source(src).unwrap_err();
            assert!(got.contains(err), "{src}: {got}");
        }
    }
}
