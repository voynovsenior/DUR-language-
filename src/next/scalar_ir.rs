//! Typed control-flow IR for native scalar functions.
//! Deterministic admission checks the entire program; general emission also
//! verifies compatible individual bodies after normal frontend validation.
use super::ast::{
    break_targets_current_loop, AssignOp, Binary, Expr, Function, MatchArm, NarrowInt, Program,
    Stmt, StructDef, Type, Unary, WideInt, MAX_RECORD_CELLS, MAX_RECORD_DEPTH, MAX_RECORD_FIELDS,
    MAX_TUPLE_ITEMS,
};
use super::builtins::{Wrapping, WrappingOp};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

mod direct_c;
mod direct_x86;
mod provider_bridge;
mod rust_backend;

type R<T> = Result<T, String>;
type Id = usize;
type Loops = Option<(Id, Id)>; // (break, continue)

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Ty {
    Void,
    Never,
    CastError,
    Int,
    UInt,
    Narrow(NarrowInt),
    Wide(WideInt),
    Uint256,
    Bool,
    Char,
    Float,
    Float32,
    Array(Atom, usize),
    Tuple(TupleShape),
    Record(Id),
    Sum(SumShape),
    CheckedIndex(ArrayPlace, bool), // Exact place; true after a compound capture.
    CapturedField(Id),              // Internal operand for exactly one compound projected write.
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Atom {
    CastError,
    Int,
    UInt,
    Narrow(NarrowInt),
    Wide(WideInt),
    Uint256,
    Bool,
    Char,
    Float,
    Float32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct TupleShape {
    items: [Atom; MAX_TUPLE_ITEMS],
    len: usize,
}

impl TupleShape {
    fn new<I: ExactSizeIterator<Item = Option<Atom>>>(members: I) -> Option<Self> {
        let len = members.len();
        if !(1..=MAX_TUPLE_ITEMS).contains(&len) {
            return None;
        }
        let mut items = [Atom::Int; MAX_TUPLE_ITEMS];
        for (slot, member) in items.iter_mut().zip(members) {
            *slot = member?;
        }
        Some(Self { items, len })
    }

    fn members(&self) -> &[Atom] {
        &self.items[..self.len]
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum SumShape {
    Option(Atom),
    Result(Atom, Atom),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Case {
    First,
    Second,
}

impl Case {
    const ALL: [Self; 2] = [Self::First, Self::Second];
}

impl SumShape {
    fn from_type(kind: &Type) -> Option<Self> {
        match kind {
            Type::Option(item) => Some(Self::Option(Atom::from_type(item)?)),
            Type::Result(ok, err) => {
                Some(Self::Result(Atom::from_type(ok)?, Atom::from_type(err)?))
            }
            _ => None,
        }
    }

    fn name(self) -> &'static str {
        match self {
            Self::Option(_) => "Option",
            Self::Result(..) => "Result",
        }
    }

    fn tag(self, case: Case) -> &'static str {
        match (self, case) {
            (Self::Option(_), Case::First) => "None",
            (Self::Option(_), Case::Second) => "Some",
            (Self::Result(..), Case::First) => "Ok",
            (Self::Result(..), Case::Second) => "Err",
        }
    }

    fn case(self, tag: &str) -> R<Case> {
        Case::ALL
            .into_iter()
            .find(|&case| self.tag(case) == tag)
            .ok_or_else(|| format!("unknown IR tag {}::{tag}", self.name()))
    }

    fn success_case(self) -> Case {
        match self {
            Self::Option(_) => Case::Second,
            Self::Result(..) => Case::First,
        }
    }

    fn failure_case(self) -> Case {
        match self.success_case() {
            Case::First => Case::Second,
            Case::Second => Case::First,
        }
    }

    fn propagation_payload(self, enclosing: Ty) -> R<Ty> {
        match (self, enclosing) {
            (Self::Option(item), Ty::Sum(Self::Option(_))) => Ok(Ty::from_atom(item)),
            (Self::Result(item, error), Ty::Sum(Self::Result(_, expected)))
                if error == expected =>
            {
                Ok(Ty::from_atom(item))
            }
            _ => Err("IR propagation requires the same sum family and exact error type".into()),
        }
    }

    fn payload(self, case: Case) -> Option<Ty> {
        match (self, case) {
            (Self::Option(_), Case::First) => None,
            (Self::Option(atom), Case::Second) | (Self::Result(atom, _), Case::First) => {
                Some(Ty::from_atom(atom))
            }
            (Self::Result(_, err), Case::Second) => Some(Ty::from_atom(err)),
        }
    }
}

pub(super) fn admits_scalar_sum(kind: &Type) -> bool {
    SumShape::from_type(kind).is_some()
}

pub(super) fn admits_flat_tuple(members: &[Type]) -> bool {
    TupleShape::new(members.iter().map(Atom::from_type)).is_some()
}

const TUPLE_AST_ONLY: &str = "IR tuple needs scalar members";

const MAX_ARRAY_LEN: usize = 64;
const MAX_AGGREGATE_CELLS: usize = 512;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ArrayPlace {
    Local(Id),
    Projected(Id),
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Deterministic,
    Native,
}

#[derive(Default)]
struct RecordTable<'a> {
    ids: BTreeMap<&'a str, Id>,
    layouts: Vec<RecordLayout>,
    field_ids: BTreeMap<&'a str, Id>,
    field_symbols: Vec<String>,
}

struct RecordLayout {
    symbol: String,
    fields: Vec<(Id, Ty)>,
    depth: usize,
    cells: usize,
}

impl<'a> RecordTable<'a> {
    fn from_program(p: &'a Program) -> Self {
        let mut table = Self::default();
        let defs: BTreeMap<_, _> = p
            .structs
            .iter()
            .map(|def| (def.name.as_str(), def))
            .collect();
        let mut active = Vec::new();
        for def in &p.structs {
            table.resolve(def, &defs, &mut active);
        }
        table
    }

    fn resolve(
        &mut self,
        def: &'a StructDef,
        defs: &BTreeMap<&'a str, &'a StructDef>,
        active: &mut Vec<&'a str>,
    ) -> Option<Id> {
        if let Some(&known) = self.ids.get(def.name.as_str()) {
            return Some(known);
        }
        if active.len() >= MAX_RECORD_DEPTH
            || !(1..=MAX_RECORD_FIELDS).contains(&def.fields.len())
            || active.contains(&def.name.as_str())
        {
            return None;
        }
        // Only completed children are memoized. Reaching the depth guard
        // inside an ineligible parent must not blacklist a valid later root.
        active.push(&def.name);
        let shape = (|| {
            let mut types = Vec::with_capacity(def.fields.len());
            let mut cells = 0;
            let mut depth = 1;
            for (kind, _) in &def.fields {
                if let Some(atom) = Atom::from_type(kind) {
                    types.push(Ty::from_atom(atom));
                    cells += 1;
                } else if let Type::Array(item, len) = kind {
                    if !(1..=MAX_ARRAY_LEN).contains(len) {
                        return None;
                    }
                    types.push(Ty::Array(Atom::from_type(item)?, *len));
                    cells += *len;
                } else if let Some(sum) = SumShape::from_type(kind) {
                    let ty = Ty::Sum(sum);
                    types.push(ty);
                    cells += ty.aggregate_cells(self);
                } else if let Type::Named(child) = kind {
                    let child = self.resolve(defs.get(child.as_str())?, defs, active)?;
                    let layout = &self.layouts[child];
                    types.push(Ty::Record(child));
                    cells += layout.cells;
                    depth = depth.max(layout.depth + 1);
                } else {
                    return None;
                }
                if cells > MAX_RECORD_CELLS || depth > MAX_RECORD_DEPTH {
                    return None;
                }
            }
            Some((types, cells, depth))
        })();
        active.pop();
        let (types, cells, depth) = shape?;

        let fields = def
            .fields
            .iter()
            .zip(types)
            .map(|((_, name), ty)| {
                let field = *self.field_ids.entry(name).or_insert_with(|| {
                    let id = self.field_symbols.len();
                    self.field_symbols.push(super::emit::field(name));
                    id
                });
                (field, ty)
            })
            .collect();
        let id = self.layouts.len();
        self.ids.insert(&def.name, id);
        self.layouts.push(RecordLayout {
            symbol: super::emit::record(&def.name),
            fields,
            depth,
            cells,
        });
        Some(id)
    }

    fn get(&self, id: Id) -> R<&RecordLayout> {
        self.layouts
            .get(id)
            .ok_or_else(|| "unknown IR record layout".into())
    }
}

impl Atom {
    fn source_type(self) -> Type {
        match self {
            Self::CastError => Type::CastError,
            Self::Int => Type::Int,
            Self::UInt => Type::UInt,
            Self::Narrow(kind) => Type::Narrow(kind),
            Self::Wide(kind) => Type::Wide(kind),
            Self::Uint256 => Type::Uint256,
            Self::Bool => Type::Bool,
            Self::Float => Type::Float,
            Self::Float32 => Type::Float32,
            Self::Char => Type::Char,
        }
    }

    fn scalar_cast_from(self, source: Atom) -> bool {
        self.source_type().admits_cast_from(&source.source_type())
    }

    fn from_type(kind: &Type) -> Option<Self> {
        match kind {
            Type::Int => Some(Self::Int),
            Type::UInt => Some(Self::UInt),
            Type::Narrow(kind) => Some(Self::Narrow(*kind)),
            Type::Wide(kind) => Some(Self::Wide(*kind)),
            Type::Uint256 => Some(Self::Uint256),
            Type::Bool => Some(Self::Bool),
            Type::Char => Some(Self::Char),
            Type::CastError => Some(Self::CastError),
            Type::Float => Some(Self::Float),
            Type::Float32 => Some(Self::Float32),
            _ => None,
        }
    }
}

impl Ty {
    fn from_type(kind: &Type, mode: Mode, records: &RecordTable<'_>) -> Option<Self> {
        match kind {
            Type::Int => Some(Self::Int),
            Type::Bool => Some(Self::Bool),
            Type::UInt if mode == Mode::Native => Some(Self::UInt),
            Type::Narrow(kind) if mode == Mode::Native => Some(Self::Narrow(*kind)),
            Type::Wide(kind) if mode == Mode::Native => Some(Self::Wide(*kind)),
            Type::Uint256 if mode == Mode::Native => Some(Self::Uint256),
            Type::Char if mode == Mode::Native => Some(Self::Char),
            Type::CastError if mode == Mode::Native => Some(Self::CastError),
            Type::Void if mode == Mode::Native => Some(Self::Void),
            Type::Never if mode == Mode::Native => Some(Self::Never),
            Type::Float if mode == Mode::Native => Some(Self::Float),
            Type::Float32 if mode == Mode::Native => Some(Self::Float32),
            Type::Named(name) if mode == Mode::Native => {
                Some(Self::Record(*records.ids.get(name.as_str())?))
            }
            Type::Array(item, len) if mode == Mode::Native && (1..=MAX_ARRAY_LEN).contains(len) => {
                let atom = Atom::from_type(item)?;
                (atom != Atom::CastError).then_some(Self::Array(atom, *len))
            }
            Type::Tuple(items) if mode == Mode::Native => {
                TupleShape::new(items.iter().map(Atom::from_type)).map(Self::Tuple)
            }
            kind if mode == Mode::Native => SumShape::from_type(kind).map(Self::Sum),
            _ => None,
        }
    }

    fn atom(self) -> Option<Atom> {
        match self {
            Self::Int => Some(Atom::Int),
            Self::UInt => Some(Atom::UInt),
            Self::Narrow(kind) => Some(Atom::Narrow(kind)),
            Self::Wide(kind) => Some(Atom::Wide(kind)),
            Self::Uint256 => Some(Atom::Uint256),
            Self::Bool => Some(Atom::Bool),
            Self::Char => Some(Atom::Char),
            Self::CastError => Some(Atom::CastError),
            Self::Float => Some(Atom::Float),
            Self::Float32 => Some(Atom::Float32),
            _ => None,
        }
    }

    fn from_atom(atom: Atom) -> Self {
        match atom {
            Atom::Int => Self::Int,
            Atom::UInt => Self::UInt,
            Atom::Narrow(kind) => Self::Narrow(kind),
            Atom::Wide(kind) => Self::Wide(kind),
            Atom::Uint256 => Self::Uint256,
            Atom::Bool => Self::Bool,
            Atom::Char => Self::Char,
            Atom::CastError => Self::CastError,
            Atom::Float => Self::Float,
            Atom::Float32 => Self::Float32,
        }
    }

    fn aggregate_cells(self, records: &RecordTable<'_>) -> usize {
        match self {
            Self::Array(_, len) => len,
            Self::Tuple(tuple) => tuple.len,
            Self::Record(id) => records.layouts[id].cells,
            Self::Sum(_) => 2,
            _ => 0,
        }
    }

    fn check_mode(self, mode: Mode, context: &str, records: &RecordTable<'_>) -> R<()> {
        match self {
            Self::CheckedIndex(..) => {
                Err("checked IR offset cannot appear in a slot or signature".into())
            }
            Self::CapturedField(_) => {
                Err("captured IR field cannot appear in a slot or signature".into())
            }
            Self::Tuple(_) if mode == Mode::Deterministic => Err(format!(
                "tuple {context} are not allowed in deterministic IR"
            )),
            Self::Tuple(tuple) if !(1..=MAX_TUPLE_ITEMS).contains(&tuple.len) => {
                Err("invalid IR tuple width".into())
            }
            Self::Sum(_) if mode == Mode::Deterministic => Err(format!(
                "tagged sum {context} are not allowed in deterministic IR"
            )),
            Self::Never if mode == Mode::Deterministic => Err(format!(
                "never {context} are not allowed in deterministic IR"
            )),
            Self::Void if mode == Mode::Deterministic => Err(format!(
                "void {context} are not allowed in deterministic IR"
            )),
            Self::CastError if mode == Mode::Deterministic => Err(format!(
                "CastError {context} are not allowed in deterministic IR"
            )),
            Self::Uint256 if mode == Mode::Deterministic => Err(format!(
                "uint256 values are not allowed in deterministic IR {context}"
            )),
            Self::Wide(_) if mode == Mode::Deterministic => Err(format!(
                "128-bit integers are not allowed in deterministic IR {context}"
            )),
            Self::Narrow(_) if mode == Mode::Deterministic => Err(format!(
                "narrow integers are not allowed in deterministic IR {context}"
            )),
            Self::UInt if mode == Mode::Deterministic => Err(format!(
                "UInt {context} are not allowed in deterministic IR"
            )),
            Self::Char if mode == Mode::Deterministic => Err(format!(
                "Char {context} are not allowed in deterministic IR"
            )),
            Self::Float32 if mode == Mode::Deterministic => Err(format!(
                "Float32 {context} are not allowed in deterministic IR"
            )),
            Self::Float if mode == Mode::Deterministic => Err(format!(
                "Float {context} are not allowed in deterministic IR"
            )),
            Self::Record(_) if mode == Mode::Deterministic => Err(format!(
                "record {context} are not allowed in deterministic IR"
            )),
            Self::Record(id) => records.get(id).map(|_| ()),
            Self::Array(..) if mode == Mode::Deterministic => Err(format!(
                "array {context} are not allowed in deterministic IR"
            )),
            Self::Array(Atom::CastError, _) => Err("CastError is not a fixed array element".into()),
            Self::Array(_, n) if !(1..=MAX_ARRAY_LEN).contains(&n) => {
                Err("invalid IR array width".into())
            }
            _ => Ok(()),
        }
    }

    fn numeric(self) -> bool {
        matches!(
            self,
            Self::Int
                | Self::UInt
                | Self::Narrow(_)
                | Self::Wide(_)
                | Self::Uint256
                | Self::Float
                | Self::Float32
        )
    }
}

#[derive(Clone, Debug)]
enum Op {
    Tick,
    Unit,
    DiscardUnit,
    DiscardAtom(Atom),
    Int(i64),
    UInt(u64),
    Narrow(NarrowInt, i64),
    Wide(WideInt, u128),
    Uint256(u128, u128),
    Bool(bool),
    Char(char),
    CodePoint,
    Cast(Atom),
    CastError,
    Float(u64),   // Exact IEEE binary64 bits, verified finite before emission.
    Float32(u32), // Exact IEEE binary32 bits.
    Read(Id),
    Write(Id),
    Unary(Unary),
    Binary(Binary),
    Wrapping(Wrapping),
    MakeArray(usize),
    MakeTuple(usize),
    TupleIndex(usize),
    MakeSum(SumShape, Case),
    MakeRecord(Id, Box<[usize]>), // Layout and literal field indices in source order.
    Field(Id),                    // Global field ID, checked against operand layout.
    Index,
    ArrayGet,
    ArrayLen,
    CheckIndex(ArrayPlace),
    ReadIndexed(ArrayPlace),
    WriteIndexed(ArrayPlace, bool),
    CaptureField(Id),
    WriteField { place: Id, compound: bool },
    Call(Id),
}
#[derive(Clone, Copy, Debug)]
enum Exit {
    End,
    Jump(Id),
    If(Id, Id),
    Match(SumShape, [Id; 2]),
    Try(SumShape, Id), // Success edge; failure returns its residual from the function.
    NeverCall(Id),     // Checked call with no continuation or result value.
    Return,
}
#[derive(Debug)]
struct Block {
    ops: Vec<Op>,
    exit: Exit,
}
struct Graph {
    blocks: Vec<Block>,
    locals: Vec<Ty>,
    record_writes: RecordWrites,
}

#[derive(Default)]
struct RecordWrites {
    places: Vec<RecordPlace>,
    // Mutable aggregate roots, for both whole-array indexing and record paths.
    writable: BTreeSet<Id>,
}

struct RecordPlace {
    local: Id,
    fields: Box<[Id]>,
}
struct Signature {
    params: Vec<Ty>,
    ret: Ty,
}

/// Only lowering plus successful verification can construct this artifact.
pub(super) struct VerifiedProgram {
    signatures: Vec<Signature>,
    functions: Vec<LinkedFunction>,
    entry: Id,
}
enum LinkedFunction {
    Local(VerifiedFunction),
    Provider(String),
}
struct VerifiedFunction {
    graph: Graph,
    block_stacks: Vec<Vec<Ty>>,
    projected_cells: usize,
}

#[derive(Debug)]
struct VerifiedFlow {
    block_stacks: Vec<Vec<Ty>>,
    projected_cells: usize,
}

impl VerifiedProgram {
    pub(super) fn emit_rust(&self) -> String {
        let (source, bridge) = rust_backend::emit(self);
        assert!(
            bridge.is_none(),
            "regular compiler path cannot emit provider bindings"
        );
        source
    }

    pub(super) fn emit_direct_x86_64_linux(&self) -> R<String> {
        direct_x86::emit(self)
    }

    pub(super) fn emit_direct_c11(&self) -> R<String> {
        direct_c::emit(self)
    }

    pub(super) fn emit_provider_rust(&self) -> R<(String, String)> {
        let (source, bridge) = rust_backend::emit(self);
        Ok((source, bridge.ok_or("no linked provider bindings")?))
    }
}

fn scalar(t: &Type, mode: Mode, records: &RecordTable<'_>) -> R<Ty> {
    Ty::from_type(t, mode, records).ok_or_else(|| format!("non-scalar type: {t:?}"))
}

pub(super) fn compile(p: &Program) -> R<VerifiedProgram> {
    compile_with_provider(p, &BTreeMap::new())
}

pub(super) fn compile_with_provider(
    p: &Program,
    provider: &BTreeMap<String, String>,
) -> R<VerifiedProgram> {
    let mode = Mode::Deterministic;
    let records = RecordTable::default();
    let ids: BTreeMap<_, _> = p
        .functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let sigs = p
        .functions
        .iter()
        .map(|f| {
            Ok(Signature {
                params: f
                    .params
                    .iter()
                    .map(|(t, _)| scalar(t, mode, &records))
                    .collect::<R<_>>()?,
                ret: scalar(&f.ret, mode, &records)?,
            })
        })
        .collect::<R<Vec<_>>>()?;
    let entry = *ids.get("main").ok_or("missing entry point")?;
    let signature = &sigs[entry];
    if !signature.params.is_empty() || signature.ret != Ty::Int {
        return Err("invalid main signature".into());
    }
    for (name, symbol) in provider {
        let id = *ids
            .get(name.as_str())
            .ok_or("provider binding not present in the linked program")?;
        let signature = &sigs[id];
        if id == entry
            || !matches!(signature.ret, Ty::Int | Ty::Bool)
            || signature
                .params
                .iter()
                .any(|ty| !matches!(ty, Ty::Int | Ty::Bool))
            || !symbol.starts_with("dur_provider_v1_")
            || !symbol
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_')
        {
            return Err("invalid provider binding signature or export".into());
        }
    }
    let mut budget = VerifyBudget(MAX_VERIFY_WORK);
    let functions = p
        .functions
        .iter()
        .zip(&sigs)
        .map(|(f, sig)| {
            if let Some(symbol) = provider.get(&f.name) {
                // Source admission uses the checked external declaration only.
                // No declaration stand-in body enters the verified native IR.
                return Ok(LinkedFunction::Provider(symbol.clone()));
            }
            lower_and_verify(f, &ids, sig, &sigs, &records, mode, &mut budget)
                .map(LinkedFunction::Local)
                .map_err(|error| format!("{}: {}", f.name, error.diagnostic()))
        })
        .collect::<R<_>>()?;
    Ok(VerifiedProgram {
        signatures: sigs,
        functions,
        entry,
    })
}

/// A scalar-call ABI table for ordinary native output, with verified bodies
/// present only where the scalar CFG is applicable and within its own budget.
pub(super) struct GeneralScalars<'a> {
    ids: BTreeMap<&'a str, Id>,
    names: Vec<String>,
    signatures: Vec<Signature>,
    verified: BTreeMap<Id, VerifiedFunction>,
    records: RecordTable<'a>,
}

impl GeneralScalars<'_> {
    pub(super) fn emit_function(&self, out: &mut String, name: &str) -> bool {
        let Some(id) = self.ids.get(name) else {
            return false;
        };
        let Some(body) = self.verified.get(id) else {
            return false;
        };
        // Initialization in Rust is an implementation detail of the verified
        // block state machine, not a user-visible DUR write or warning.
        out.push_str("#[allow(unused_assignments)]\n");
        rust_backend::emit_function(out, *id, body, &self.signatures, &self.names, &self.records);
        true
    }
}

pub(super) fn compile_general(p: &Program) -> R<GeneralScalars<'_>> {
    compile_general_with_budget(p, MAX_VERIFY_WORK)
}

fn compile_general_with_budget(p: &Program, work: usize) -> R<GeneralScalars<'_>> {
    compile_general_observed(p, work, |_, _| {})
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(super) enum NativeDecision {
    Verified,
    Signature,
    Body,
    Tuple,
    Aggregate,
    Work,
}

impl NativeDecision {
    pub(super) const fn reason(self) -> Option<&'static str> {
        match self {
            Self::Verified => None,
            Self::Signature => Some("unsupported-signature"),
            Self::Body => Some("unsupported-body"),
            Self::Tuple => Some("unsupported-tuple"),
            Self::Aggregate => Some("aggregate-projection-limit"),
            Self::Work => Some("verifier-work-limit"),
        }
    }
}

pub(super) fn plan_general(p: &Program) -> R<Vec<NativeDecision>> {
    plan_general_with_budget(p, MAX_VERIFY_WORK)
}

fn plan_general_with_budget(p: &Program, work: usize) -> R<Vec<NativeDecision>> {
    let mut plan = vec![NativeDecision::Work; p.functions.len()];
    compile_general_observed(p, work, |index, decision| plan[index] = decision)?;
    Ok(plan)
}

fn compile_general_observed(
    p: &Program,
    work: usize,
    mut note: impl FnMut(usize, NativeDecision),
) -> R<GeneralScalars<'_>> {
    let mode = Mode::Native;
    let mut result = GeneralScalars {
        ids: BTreeMap::new(),
        names: Vec::new(),
        signatures: Vec::new(),
        verified: BTreeMap::new(),
        records: RecordTable::from_program(p),
    };
    for (index, function) in p.functions.iter().enumerate() {
        if !function.type_params.is_empty()
            || !function.type_bounds.is_empty()
            || function.return_borrow.is_some()
        {
            note(index, NativeDecision::Signature);
            continue;
        }
        let params = function
            .params
            .iter()
            .map(|(t, _)| Ty::from_type(t, mode, &result.records))
            .collect::<Option<Vec<_>>>();
        if let (Some(params), Some(ret)) =
            (params, Ty::from_type(&function.ret, mode, &result.records))
        {
            let id = result.signatures.len();
            result.ids.insert(&function.name, id);
            result.names.push(super::emit::function(&function.name));
            result.signatures.push(Signature { params, ret });
        } else {
            note(index, NativeDecision::Signature);
        }
    }

    let mut budget = VerifyBudget(work);
    for (index, function) in p.functions.iter().enumerate() {
        let Some(&id) = result.ids.get(function.name.as_str()) else {
            continue;
        };
        if !super::deterministic::admits_scalar_body(
            function,
            |name| result.ids.contains_key(name),
            |name| result.records.ids.contains_key(name),
        ) {
            note(index, NativeDecision::Body);
            continue;
        }
        match lower_and_verify(
            function,
            &result.ids,
            &result.signatures[id],
            &result.signatures,
            &result.records,
            mode,
            &mut budget,
        ) {
            Ok(body) if body.fits_aggregate_projection(&result.signatures, &result.records) => {
                result.verified.insert(id, body);
                note(index, NativeDecision::Verified);
            }
            Ok(_) => note(index, NativeDecision::Aggregate),
            Err(VerifyError::WorkLimit) => break,
            // The checked AST admits nested and standard-wrapper tuples; they
            // are not representable in this intentionally flat IR.
            Err(VerifyError::TupleNeedsAst) => note(index, NativeDecision::Tuple),
            Err(error) => {
                return Err(format!(
                    "scalar control flow: {}: {}",
                    function.name,
                    error.diagnostic()
                ))
            }
        }
    }
    Ok(result)
}

impl VerifiedFunction {
    // Conservative sum of explicit aggregate slots rendered for this function,
    // not a byte estimate of the host compiler's machine stack frame.
    fn fits_aggregate_projection(
        &self,
        signatures: &[Signature],
        records: &RecordTable<'_>,
    ) -> bool {
        let mut cells = self.projected_cells
            + self
                .graph
                .locals
                .iter()
                .copied()
                .map(|ty| ty.aggregate_cells(records))
                .sum::<usize>();
        for (block, stack) in self.graph.blocks.iter().zip(&self.block_stacks) {
            cells += stack
                .iter()
                .copied()
                .map(|ty| ty.aggregate_cells(records))
                .sum::<usize>();
            for op in &block.ops {
                cells += match *op {
                    Op::MakeArray(len) | Op::MakeTuple(len) => len,
                    Op::MakeSum(sum, _) => Ty::Sum(sum).aggregate_cells(records),
                    Op::MakeRecord(id, _) => records.layouts[id].cells,
                    Op::Read(id) => self.graph.locals[id].aggregate_cells(records),
                    Op::Call(id) => signatures[id].ret.aggregate_cells(records),
                    _ => 0,
                };
            }
            if let Exit::Try(sum, _) = block.exit {
                // Both compatible shallow families have the same residual
                // width as the source, even with a different success atom.
                cells += Ty::Sum(sum).aggregate_cells(records);
            }
            if cells > MAX_AGGREGATE_CELLS {
                return false;
            }
        }
        true
    }
}

fn lower_and_verify(
    function: &Function,
    ids: &BTreeMap<&str, Id>,
    signature: &Signature,
    signatures: &[Signature],
    records: &RecordTable<'_>,
    mode: Mode,
    budget: &mut VerifyBudget,
) -> VerifyResult<VerifiedFunction> {
    let graph = lower(function, ids, signatures, records, mode)?;
    let flow = verify(&graph, signature, signatures, records, mode, budget)?;
    Ok(VerifiedFunction {
        graph,
        block_stacks: flow.block_stacks,
        projected_cells: flow.projected_cells,
    })
}

struct Builder<'a> {
    ids: &'a BTreeMap<&'a str, Id>,
    signatures: &'a [Signature],
    g: Graph,
    scopes: Vec<BTreeMap<String, Id>>,
    records: &'a RecordTable<'a>,
    mode: Mode,
}
fn lower(
    f: &Function,
    ids: &BTreeMap<&str, Id>,
    signatures: &[Signature],
    records: &RecordTable<'_>,
    mode: Mode,
) -> R<Graph> {
    let mut b = Builder {
        ids,
        signatures,
        g: Graph {
            record_writes: RecordWrites::default(),
            blocks: Vec::new(),
            locals: Vec::new(),
        },
        scopes: vec![BTreeMap::new()],
        records,
        mode,
    };
    let entry = b.block();
    for (t, n) in &f.params {
        b.define(n, scalar(t, mode, records)?)?;
    }
    if let Some(tail) = b.body(&f.body, Some(entry), None)? {
        if f.ret == Type::Void {
            b.g.blocks[tail].ops.push(Op::Unit);
            b.g.blocks[tail].exit = Exit::Return;
        }
    }
    Ok(b.g)
}
fn compound_op(op: AssignOp) -> Option<Binary> {
    match op {
        AssignOp::Set => None,
        AssignOp::Add => Some(Binary::Add),
        AssignOp::Sub => Some(Binary::Sub),
        AssignOp::Mul => Some(Binary::Mul),
        AssignOp::Div => Some(Binary::Div),
        AssignOp::Rem => Some(Binary::Rem),
        AssignOp::BitAnd => Some(Binary::BitAnd),
        AssignOp::BitXor => Some(Binary::BitXor),
        AssignOp::BitOr => Some(Binary::BitOr),
        AssignOp::Shl => Some(Binary::Shl),
        AssignOp::Shr => Some(Binary::Shr),
    }
}

impl Builder<'_> {
    fn block(&mut self) -> Id {
        let id = self.g.blocks.len();
        self.g.blocks.push(Block {
            ops: Vec::new(),
            exit: Exit::End,
        });
        id
    }
    fn lookup(&self, n: &str) -> R<Id> {
        self.scopes
            .iter()
            .rev()
            .find_map(|s| s.get(n).copied())
            .ok_or_else(|| format!("unknown local {n}"))
    }
    fn define(&mut self, n: &str, t: Ty) -> R<Id> {
        let id = self.g.locals.len();
        self.g.locals.push(t);
        if self
            .scopes
            .last_mut()
            .expect("active scope")
            .insert(n.to_owned(), id)
            .is_some()
        {
            return Err(format!("duplicate local {n}"));
        }
        Ok(id)
    }
    fn record_place(&mut self, local: Id, path: &[String]) -> R<Id> {
        let fields = path
            .iter()
            .map(|name| {
                self.records
                    .field_ids
                    .get(name.as_str())
                    .copied()
                    .ok_or("unknown IR projected write field")
            })
            .collect::<Result<Box<[_]>, _>>()?;
        let place = self.g.record_writes.places.len();
        self.g
            .record_writes
            .places
            .push(RecordPlace { local, fields });
        Ok(place)
    }

    fn body(&mut self, stmts: &[Stmt], mut at: Option<Id>, loops: Loops) -> R<Option<Id>> {
        self.scopes.push(BTreeMap::new());
        for s in stmts {
            let Some(mut i) = at else { break }; // front end and effect scan still visit dead source.
            self.g.blocks[i].ops.push(Op::Tick); // Every executed source statement.
            match s {
                Stmt::Let {
                    mutable,
                    ty,
                    name,
                    value,
                    ..
                } => {
                    i = self.expr(i, value)?;
                    let kind = scalar(ty, self.mode, self.records)?;
                    let slot = self.define(name, kind)?;
                    if *mutable && matches!(kind, Ty::Record(_) | Ty::Array(..)) {
                        self.g.record_writes.writable.insert(slot);
                    }
                    self.g.blocks[i].ops.push(Op::Write(slot));
                }
                Stmt::Assign {
                    name, op, value, ..
                } => {
                    let slot = self.lookup(name)?;
                    let bin = compound_op(*op);
                    if bin.is_some() {
                        self.g.blocks[i].ops.push(Op::Read(slot))
                    }
                    i = self.expr(i, value)?;
                    if let Some(bin) = bin {
                        self.g.blocks[i].ops.push(Op::Binary(bin))
                    }
                    self.g.blocks[i].ops.push(Op::Write(slot));
                }
                Stmt::AssignField {
                    root,
                    path,
                    op,
                    value,
                    ..
                } => {
                    let local = self.lookup(root)?;
                    let place = self.record_place(local, path)?;
                    let bin = compound_op(*op);
                    if bin.is_some() {
                        self.g.blocks[i].ops.push(Op::CaptureField(place));
                    }
                    i = self.expr(i, value)?;
                    if let Some(bin) = bin {
                        self.g.blocks[i].ops.push(Op::Binary(bin));
                    }
                    self.g.blocks[i].ops.push(Op::WriteField {
                        place,
                        compound: bin.is_some(),
                    });
                }
                Stmt::AssignIndex {
                    name,
                    path,
                    index,
                    op,
                    value,
                    ..
                } => {
                    let slot = self.lookup(name)?;
                    let place = if path.is_empty() {
                        ArrayPlace::Local(slot)
                    } else {
                        ArrayPlace::Projected(self.record_place(slot, path)?)
                    };
                    i = self.expr(i, index)?;
                    self.g.blocks[i].ops.push(Op::CheckIndex(place));
                    let bin = compound_op(*op);
                    if bin.is_some() {
                        self.g.blocks[i].ops.push(Op::ReadIndexed(place));
                    }
                    i = self.expr(i, value)?;
                    if let Some(bin) = bin {
                        self.g.blocks[i].ops.push(Op::Binary(bin));
                    }
                    self.g.blocks[i]
                        .ops
                        .push(Op::WriteIndexed(place, bin.is_some()));
                }
                Stmt::CallStatement(call) => {
                    if let Expr::Call(name, args, _) = call {
                        if let Some(&callee) = self.ids.get(name.as_str()) {
                            if self.signatures[callee].ret == Ty::Never {
                                for arg in args {
                                    i = self.expr(i, arg)?;
                                }
                                self.g.blocks[i].exit = Exit::NeverCall(callee);
                                at = None;
                                continue;
                            }
                        }
                    }
                    i = self.expr(i, call)?;
                    self.g.blocks[i].ops.push(Op::DiscardUnit);
                }
                Stmt::Return(e, _) => {
                    i = self.expr(i, e)?;
                    self.g.blocks[i].exit = Exit::Return;
                    at = None;
                    continue;
                }
                Stmt::Block(ss) => {
                    at = self.body(ss, Some(i), loops)?;
                    continue;
                }
                Stmt::If { cond, yes, no, .. } => {
                    i = self.expr(i, cond)?;
                    let y = self.block();
                    let n = self.block();
                    self.g.blocks[i].exit = Exit::If(y, n);
                    let a = self.body(yes, Some(y), loops)?;
                    let b = self.body(no, Some(n), loops)?;
                    at = match (a, b) {
                        (Some(a), Some(b)) => {
                            let join = self.block();
                            self.g.blocks[a].exit = Exit::Jump(join);
                            self.g.blocks[b].exit = Exit::Jump(join);
                            Some(join)
                        }
                        (a, b) => a.or(b),
                    };
                    continue;
                }
                Stmt::Match { value, arms } => {
                    at = self.match_stmt(i, value, arms, loops)?;
                    continue;
                }
                Stmt::While { cond, body, .. } => {
                    let head = self.block();
                    self.g.blocks[i].exit = Exit::Jump(head);
                    self.g.blocks[head].ops.push(Op::Tick); // Every condition test, even false.
                    let pred = self.expr(head, cond)?;
                    let run = self.block();
                    let out = self.block();
                    self.g.blocks[pred].exit = Exit::If(run, out);
                    if let Some(tail) = self.body(body, Some(run), Some((out, head)))? {
                        self.g.blocks[tail].exit = Exit::Jump(head)
                    }
                    i = out;
                }
                Stmt::Loop(body) => {
                    let head = self.block();
                    self.g.blocks[i].exit = Exit::Jump(head);
                    self.g.blocks[head].ops.push(Op::Tick); // Every loop iteration.
                    if break_targets_current_loop(body) {
                        // Model an explicit true branch like a checked
                        // while(true). The false edge conservatively keeps
                        // the break target in the graph even when a syntactic
                        // break is in a tail discarded by lowering.
                        let run = self.block();
                        let out = self.block();
                        self.g.blocks[head].ops.push(Op::Bool(true));
                        self.g.blocks[head].exit = Exit::If(run, out);
                        if let Some(tail) = self.body(body, Some(run), Some((out, head)))? {
                            self.g.blocks[tail].exit = Exit::Jump(head);
                        }
                        i = out;
                    } else {
                        // No source break may use this loop's target. Keep a
                        // sole metered back edge for continue or fallthrough.
                        if let Some(tail) = self.body(body, Some(head), Some((head, head)))? {
                            self.g.blocks[tail].exit = Exit::Jump(head);
                        }
                        at = None;
                        continue;
                    }
                }
                Stmt::Break | Stmt::Continue => {
                    let (out, head) = loops.ok_or("loop exit outside loop")?;
                    self.g.blocks[i].exit =
                        Exit::Jump(if matches!(s, Stmt::Break) { out } else { head });
                    at = None;
                    continue;
                }
                _ => return Err("non-scalar statement".into()),
            }
            at = Some(i);
        }
        self.scopes.pop();
        Ok(at)
    }
    // Only these checked expression forms can produce a sum (or the
    // Record used as a projected base) in the admitted native subset.
    // Operation and edge types are still verified independently.
    fn tagged_expr_type(&self, value: &Expr) -> R<Ty> {
        match value {
            Expr::Name(name, _) => Ok(self.g.locals[self.lookup(name)?]),
            Expr::StdVariant(kind, ..) => scalar(kind, self.mode, self.records),
            Expr::Int(_) | Expr::ArrayLen(_) => Ok(Ty::Int),
            // A computed first element also fixes the array literal's type.
            // Recover only the result shape here: the stack verifier still
            // independently checks every operand and short-circuit edge.
            Expr::Unary(_, operand) => self.tagged_expr_type(operand),
            Expr::Binary(op, left, _) => match op {
                Binary::Eq | Binary::Ne | Binary::Lt | Binary::Le | Binary::Gt
                | Binary::Ge | Binary::And | Binary::Or => Ok(Ty::Bool),
                Binary::Add | Binary::Sub | Binary::Mul | Binary::Div | Binary::Rem
                | Binary::Shl | Binary::Shr | Binary::BitAnd | Binary::BitXor
                | Binary::BitOr => self.tagged_expr_type(left),
            },
            Expr::Bool(_) => Ok(Ty::Bool),
            Expr::Char(_) => Ok(Ty::Char),
            Expr::UInt(_) => Ok(Ty::UInt),
            Expr::Narrow(kind, _) => Ok(Ty::Narrow(*kind)),
            Expr::Wide(kind, _) => Ok(Ty::Wide(*kind)),
            Expr::Uint256(..) => Ok(Ty::Uint256),
            Expr::CastError => Ok(Ty::CastError),
            Expr::Cast(target, _) => {
                let target = Atom::from_type(target).ok_or("unsupported IR cast target")?;
                Ok(Ty::Sum(SumShape::Result(target, Atom::CastError)))
            }
            Expr::Float(_) => Ok(Ty::Float),
            Expr::Float32(_) => Ok(Ty::Float32),
            Expr::Array(items) => {
                let first = items.first().ok_or("IR array literal cannot be empty")?;
                let atom = self
                    .tagged_expr_type(first)?
                    .atom()
                    .ok_or("IR array literal requires a scalar item")?;
                Ok(Ty::Array(atom, items.len()))
            }
            // This helper recovers aggregate types for special operations.
            // A projection through an ordinary tuple may need checked-AST
            // aggregate semantics. Straight scalar tuple expressions use the
            // independently verified operand stack, not this helper.
            Expr::Tuple(_) | Expr::TupleIndex(..) => Err(TUPLE_AST_ONLY.into()),
            Expr::Try(operand) => {
                let Ty::Sum(sum) = self.tagged_expr_type(operand)? else {
                    return Err("IR propagation requires a standard scalar sum".into());
                };
                // On the success edge the expression is its unwrapped value;
                // Exit::Try independently checks the enclosing residual type.
                sum.payload(sum.success_case())
                    .ok_or_else(|| "IR propagation success requires a payload".into())
            }
            Expr::ArrayGet(array, _) => {
                let Ty::Array(atom, _) = self.tagged_expr_type(array)? else {
                    return Err("IR array_get requires a scalar array".into());
                };
                Ok(Ty::Sum(SumShape::Option(atom)))
            }
            Expr::Call(name, ..) => self
                .ids
                .get(name.as_str())
                .map(|&id| self.signatures[id].ret)
                .ok_or_else(|| format!("unknown function {name}")),
            Expr::Record(name, _) => self
                .records
                .ids
                .get(name.as_str())
                .copied()
                .map(Ty::Record)
                .ok_or_else(|| format!("unsupported IR record {name}")),
            Expr::Field(base, name, _) => {
                let Ty::Record(id) = self.tagged_expr_type(base)? else {
                    return Err("IR field projection requires a record".into());
                };
                let field = self
                    .records
                    .field_ids
                    .get(name.as_str())
                    .ok_or("unknown IR record field")?;
                self.records
                    .get(id)?
                    .fields
                    .iter()
                    .find_map(|&(id, kind)| (id == *field).then_some(kind))
                    .ok_or_else(|| "IR field not in named layout".into())
            }
            _ => Err("unsupported IR match operand".into()),
        }
    }

    fn match_stmt(
        &mut self,
        i: Id,
        value: &Expr,
        arms: &[MatchArm],
        loops: Loops,
    ) -> R<Option<Id>> {
        let Ty::Sum(sum) = self.tagged_expr_type(value)? else {
            return Err("IR match requires a standard scalar sum".into());
        };
        let i = self.expr(i, value)?;
        let mut matched = [None; 2];
        let mut tails = [None; 2];
        for (arm_index, arm) in arms.iter().enumerate() {
            if arm.wildcard() {
                if arm_index + 1 != arms.len() || !arm.bindings.is_empty() {
                    return Err("invalid IR wildcard position or binding".into());
                }
                // The profile requires a typed arm, so there is exactly one
                // residual case. Its real payload type comes from the sum.
                let [case] = Case::ALL
                    .into_iter()
                    .filter(|case| matched[*case as usize].is_none())
                    .collect::<Vec<_>>()
                    .try_into()
                    .map_err(|_| "IR wildcard must cover the one unmatched case")?;
                let index = case as usize;
                let target = self.block();
                matched[index] = Some(target);
                if let Some(payload) = sum.payload(case) {
                    let atom = payload.atom().ok_or("IR wildcard payload must be scalar")?;
                    self.g.blocks[target].ops.push(Op::DiscardAtom(atom));
                }
                tails[index] = self.body(&arm.body, Some(target), loops)?;
                continue;
            }
            if arm.enum_name != sum.name() {
                return Err("wrong sum family in IR match".into());
            }
            let case = sum.case(&arm.variant)?;
            let index = case as usize;
            if matched[index].is_some() {
                return Err("duplicate IR match arm".into());
            }
            let target = self.block();
            matched[index] = Some(target);
            self.scopes.push(BTreeMap::new());
            match (sum.payload(case), arm.bindings.as_slice()) {
                (Some(ty), [binding]) if binding == "_" => {
                    let atom = ty.atom().ok_or("IR wildcard payload must be scalar")?;
                    self.g.blocks[target].ops.push(Op::DiscardAtom(atom));
                }
                (Some(ty), [binding]) => {
                    let slot = self.define(binding, ty)?;
                    self.g.blocks[target].ops.push(Op::Write(slot));
                }
                (None, []) => {}
                _ => return Err("wrong payload binding count in IR match".into()),
            }
            tails[index] = self.body(&arm.body, Some(target), loops)?;
            self.scopes.pop();
        }
        let [Some(first), Some(second)] = matched else {
            return Err("non-exhaustive IR match".into());
        };
        self.g.blocks[i].exit = Exit::Match(sum, [first, second]);
        let [a, b] = tails;
        Ok(match (a, b) {
            (Some(a), Some(b)) => {
                let join = self.block();
                self.g.blocks[a].exit = Exit::Jump(join);
                self.g.blocks[b].exit = Exit::Jump(join);
                Some(join)
            }
            (a, b) => a.or(b),
        })
    }

    fn expr(&mut self, mut i: Id, e: &Expr) -> R<Id> {
        let op = match e {
            Expr::Int(value) => Op::Int(*value),
            Expr::Bool(value) => Op::Bool(*value),
            Expr::Char(c) => Op::Char(*c),
            Expr::UInt(value) => Op::UInt(*value),
            Expr::Narrow(kind, value) => Op::Narrow(*kind, *value),
            Expr::Wide(kind, bits) => Op::Wide(*kind, *bits),
            Expr::Uint256(hi, lo) => Op::Uint256(*hi, *lo),
            Expr::CastError => Op::CastError,
            Expr::Cast(target, operand) => {
                i = self.expr(i, operand)?;
                Op::Cast(Atom::from_type(target).ok_or("unsupported IR cast target")?)
            }
            Expr::Unit => Op::Unit,
            Expr::CodePoint(child) => {
                i = self.expr(i, child)?;
                Op::CodePoint
            }
            Expr::Float(value) => Op::Float(value.to_bits()),
            Expr::Float32(value) => Op::Float32(value.to_bits()),
            Expr::Name(n, _) => Op::Read(self.lookup(n)?),
            Expr::Array(items) => {
                for item in items {
                    i = self.expr(i, item)?;
                }
                Op::MakeArray(items.len())
            }
            Expr::Tuple(items) => {
                for item in items {
                    i = self.expr(i, item)?;
                }
                Op::MakeTuple(items.len())
            }
            Expr::TupleIndex(base, index) => {
                i = self.expr(i, base)?;
                Op::TupleIndex(*index)
            }
            Expr::Try(value) => {
                let Ty::Sum(sum) = self.tagged_expr_type(value)? else {
                    return Err("IR propagation requires a standard scalar sum".into());
                };
                i = self.expr(i, value)?;
                let success = self.block();
                self.g.blocks[i].exit = Exit::Try(sum, success);
                return Ok(success);
            }
            Expr::StdVariant(kind, tag, args) => {
                let Ty::Sum(sum) = scalar(kind, self.mode, self.records)? else {
                    return Err("non-sum IR constructor".into());
                };
                let case = sum.case(tag)?;
                match (sum.payload(case), args.as_slice()) {
                    (Some(_), [arg]) => i = self.expr(i, arg)?,
                    (None, []) => {}
                    _ => return Err("wrong IR constructor payload arity".into()),
                }
                Op::MakeSum(sum, case)
            }
            Expr::Record(name, fields) => {
                let records = self.records;
                let layout_id = *records
                    .ids
                    .get(name.as_str())
                    .ok_or("unsupported IR record")?;
                let layout = records.get(layout_id)?;
                let mut order = Vec::with_capacity(fields.len());
                for (field, value) in fields {
                    let field = *self
                        .records
                        .field_ids
                        .get(field.as_str())
                        .ok_or("unknown IR record field")?;
                    let index = layout
                        .fields
                        .iter()
                        .position(|&(id, _)| id == field)
                        .ok_or("IR field not in named layout")?;
                    i = self.expr(i, value)?;
                    order.push(index);
                }
                Op::MakeRecord(layout_id, order.into_boxed_slice())
            }
            Expr::Field(base, name, _) => {
                i = self.expr(i, base)?;
                Op::Field(
                    *self
                        .records
                        .field_ids
                        .get(name.as_str())
                        .ok_or("unknown IR field")?,
                )
            }
            Expr::ArrayLen(array) => {
                i = self.expr(i, array)?;
                Op::ArrayLen
            }
            Expr::Index(array, index) | Expr::ArrayGet(array, index) => {
                i = self.expr(i, array)?;
                i = self.expr(i, index)?;
                if matches!(e, Expr::ArrayGet(..)) {
                    Op::ArrayGet
                } else {
                    Op::Index
                }
            }
            Expr::Unary(op, x) => {
                i = self.expr(i, x)?;
                Op::Unary(*op)
            }
            Expr::Binary(op @ (Binary::And | Binary::Or), l, r) => {
                i = self.expr(i, l)?;
                let rhs = self.block();
                let skipped = self.block();
                let join = self.block();
                self.g.blocks[i].exit = if *op == Binary::And {
                    Exit::If(rhs, skipped)
                } else {
                    Exit::If(skipped, rhs)
                };
                self.g.blocks[skipped].ops.push(Op::Bool(*op == Binary::Or));
                self.g.blocks[skipped].exit = Exit::Jump(join);
                let end = self.expr(rhs, r)?;
                self.g.blocks[end].exit = Exit::Jump(join);
                return Ok(join);
            }
            Expr::Binary(op, l, r) => {
                i = self.expr(i, l)?;
                i = self.expr(i, r)?;
                Op::Binary(*op)
            }
            Expr::Call(n, args, _) => {
                for a in args {
                    i = self.expr(i, a)?
                }
                if let Some(operation) = Wrapping::for_name(n) {
                    if args.len() != 2 {
                        return Err("wrapping arithmetic requires two operands".into());
                    }
                    self.g.blocks[i].ops.push(Op::Wrapping(operation));
                    return Ok(i);
                }
                Op::Call(
                    *self
                        .ids
                        .get(n.as_str())
                        .ok_or_else(|| format!("unknown function {n}"))?,
                )
            }
            _ => return Err("non-scalar expression".into()),
        };
        self.g.blocks[i].ops.push(op);
        Ok(i)
    }
}

fn integer_operand(stack: &[Ty]) -> R<Ty> {
    match stack.last().copied() {
        Some(ty @ (Ty::Int | Ty::UInt | Ty::Narrow(_) | Ty::Wide(_) | Ty::Uint256)) => Ok(ty),
        _ => Err("expected signed or unsigned integer operand on stack".into()),
    }
}

fn numeric_operand(stack: &[Ty]) -> R<Ty> {
    match stack.last().copied() {
        Some(ty) if ty.numeric() => Ok(ty),
        _ => Err("expected numeric operand on stack".into()),
    }
}

fn pop(stack: &mut Vec<Ty>, ty: Ty) -> R<()> {
    match stack.pop() {
        Some(t) if t == ty => Ok(()),
        other => Err(format!("expected {ty:?} on stack, found {other:?}")),
    }
}

// Compile-time fixed-point accounting; independent of runtime fuel (ADR 0064).
const MAX_VERIFY_WORK: usize = 1 << 20;
struct VerifyBudget(usize);
impl VerifyBudget {
    fn charge(&mut self, units: usize) -> VerifyResult<()> {
        self.0 = self.0.checked_sub(units).ok_or(VerifyError::WorkLimit)?;
        Ok(())
    }
}

#[derive(Debug)]
enum VerifyError {
    WorkLimit,
    TupleNeedsAst,
    Invalid(String),
}

impl VerifyError {
    fn diagnostic(self) -> String {
        match self {
            Self::WorkLimit => format!("scalar verification work limit ({MAX_VERIFY_WORK})"),
            Self::TupleNeedsAst => TUPLE_AST_ONLY.into(),
            Self::Invalid(message) => message,
        }
    }
}

impl From<String> for VerifyError {
    fn from(message: String) -> Self {
        if message == TUPLE_AST_ONLY {
            Self::TupleNeedsAst
        } else {
            Self::Invalid(message)
        }
    }
}

impl From<&str> for VerifyError {
    fn from(message: &str) -> Self {
        Self::Invalid(message.to_owned())
    }
}

type VerifyResult<T> = Result<T, VerifyError>;

fn mutable_array_element(g: &Graph, init: &[u64], sig: &Signature, mode: Mode, id: Id) -> R<Ty> {
    if mode == Mode::Deterministic {
        return Err("indexed mutation is not allowed in deterministic IR".into());
    }
    let Some(Ty::Array(atom, _)) = g.locals.get(id).copied() else {
        return Err("IR indexed mutation requires an array local".into());
    };
    if id < sig.params.len() {
        return Err("cannot index-mutate an IR parameter slot".into());
    }
    if (init[id / 64] & (1u64 << (id % 64))) == 0 {
        return Err(format!("IR indexed mutation of uninitialized slot {id}"));
    }
    if !g.record_writes.writable.contains(&id) {
        return Err("IR indexed mutation requires a mutable array local".into());
    }
    Ok(Ty::from_atom(atom))
}

fn write_field_type(
    graph: &Graph,
    init: &[u64],
    signature: &Signature,
    records: &RecordTable<'_>,
    mode: Mode,
    place: Id,
    budget: &mut VerifyBudget,
) -> VerifyResult<Ty> {
    if mode == Mode::Deterministic {
        return Err("record writes are not allowed in deterministic IR".into());
    }
    let place = graph
        .record_writes
        .places
        .get(place)
        .ok_or("unknown IR record write place")?;
    let id = place.local;
    let Some(mut_ty @ Ty::Record(_)) = graph.locals.get(id).copied() else {
        return Err("IR record write requires a record local".into());
    };
    if id < signature.params.len() || !graph.record_writes.writable.contains(&id) {
        return Err("IR record write requires a mutable local, not a parameter".into());
    }
    if (init[id / 64] & (1u64 << (id % 64))) == 0 {
        return Err("IR record write to an uninitialized local".into());
    }
    if !(1..=MAX_RECORD_DEPTH).contains(&place.fields.len()) {
        return Err("invalid IR record write path length".into());
    }
    budget.charge(place.fields.len())?;
    let mut ty = mut_ty;
    for &field in &place.fields {
        let Ty::Record(layout) = ty else {
            return Err("IR projected write traverses a non-record field".into());
        };
        let layout = records.get(layout)?;
        budget.charge(layout.fields.len())?;
        ty = layout
            .fields
            .iter()
            .find(|&&(id, _)| id == field)
            .ok_or("IR projected write field is not in the nominal layout")?
            .1;
    }
    Ok(ty)
}

fn indexed_element(
    graph: &Graph,
    init: &[u64],
    signature: &Signature,
    records: &RecordTable<'_>,
    mode: Mode,
    place: ArrayPlace,
    budget: &mut VerifyBudget,
) -> VerifyResult<Ty> {
    match place {
        ArrayPlace::Local(id) => Ok(mutable_array_element(graph, init, signature, mode, id)?),
        ArrayPlace::Projected(id) => {
            let ty = write_field_type(graph, init, signature, records, mode, id, budget)?;
            let Ty::Array(atom, _) = ty else {
                return Err("IR indexed field mutation requires a fixed scalar array field".into());
            };
            Ok(Ty::from_atom(atom))
        }
    }
}

fn verify(
    g: &Graph,
    sig: &Signature,
    sigs: &[Signature],
    records: &RecordTable<'_>,
    mode: Mode,
    budget: &mut VerifyBudget,
) -> VerifyResult<VerifiedFlow> {
    let words = g.locals.len().div_ceil(64);
    budget.charge(g.blocks.len())?;
    budget.charge(words)?;
    budget.charge(sig.params.len())?;
    // The setup charge already counts the initialization words; scanning
    // scalar slot types costs at most 64 checks per word.
    sig.ret.check_mode(mode, "types", records)?;
    for &ty in &g.locals {
        if ty == Ty::Never {
            return Err("never cannot be an IR slot type".into());
        }
        ty.check_mode(mode, "types", records)?;
    }
    if !g.locals.starts_with(&sig.params) {
        return Err("parameter slot type mismatch".into());
    }
    // Incoming stacks must agree exactly; a local is initialized at a join
    // only if every incoming path initialized it. The bit set can only
    // shrink on revisits, so back-edges reach a finite fixed point.
    let mut entry_init = vec![0u64; words];
    for id in 0..sig.params.len() {
        entry_init[id / 64] |= 1u64 << (id % 64);
    }
    let mut incoming = vec![None; g.blocks.len()];
    *incoming.first_mut().ok_or("missing entry")? = Some((Vec::new(), entry_init));
    let mut queued = vec![false; g.blocks.len()];
    let mut visited = vec![false; g.blocks.len()];
    let mut projected_cells = 0;
    queued[0] = true;
    let mut work = VecDeque::from([0usize]);
    while let Some(i) = work.pop_front() {
        queued[i] = false;
        let first_visit = !std::mem::replace(&mut visited[i], true);
        let block = &g.blocks[i];
        let saved = incoming[i].as_ref().expect("queued block");
        budget.charge(1)?;
        budget.charge(saved.0.len())?;
        budget.charge(words)?;
        budget.charge(block.ops.len())?;
        let (mut stack, mut init) = saved.clone();
        for op in &block.ops {
            match *op {
                Op::Tick => {
                    // A checked offset is the bottom operand of its indexed
                    // assignment; it never survives to another statement.
                    match stack.first() {
                        Some(Ty::CheckedIndex(..)) => {
                            return Err("checked IR offset crosses a statement boundary".into());
                        }
                        Some(Ty::CapturedField(_)) => {
                            return Err("captured IR field crosses a statement boundary".into());
                        }
                        _ => {}
                    }
                }
                Op::Unit => {
                    Ty::Void.check_mode(mode, "values", records)?;
                    stack.push(Ty::Void);
                }
                Op::DiscardUnit => {
                    Ty::Void.check_mode(mode, "procedure calls", records)?;
                    pop(&mut stack, Ty::Void)?;
                }
                Op::DiscardAtom(atom) => {
                    if mode == Mode::Deterministic {
                        return Err("IR payload discard requires native mode".into());
                    }
                    pop(&mut stack, Ty::from_atom(atom))?;
                }
                Op::Int(_) => stack.push(Ty::Int),
                Op::Uint256(..) => {
                    Ty::Uint256.check_mode(mode, "literals", records)?;
                    stack.push(Ty::Uint256);
                }
                Op::Wide(kind, _) => {
                    let ty = Ty::Wide(kind);
                    ty.check_mode(mode, "literals", records)?;
                    stack.push(ty);
                }
                Op::Narrow(kind, value) => {
                    let ty = Ty::Narrow(kind);
                    ty.check_mode(mode, "literals", records)?;
                    if !kind.admits(value) {
                        return Err("narrow integer literal is outside its range".into());
                    }
                    stack.push(ty);
                }
                Op::UInt(_) => {
                    Ty::UInt.check_mode(mode, "literals", records)?;
                    stack.push(Ty::UInt);
                }
                Op::Bool(_) => stack.push(Ty::Bool),
                Op::Char(_) => {
                    Ty::Char.check_mode(mode, "constants", records)?;
                    stack.push(Ty::Char);
                }
                Op::CastError => {
                    Ty::CastError.check_mode(mode, "constants", records)?;
                    stack.push(Ty::CastError);
                }
                Op::Cast(target) => {
                    let result = Ty::Sum(SumShape::Result(target, Atom::CastError));
                    result.check_mode(mode, "casts", records)?;
                    let source = stack
                        .pop()
                        .and_then(Ty::atom)
                        .ok_or("IR cast requires a scalar operand")?;
                    if !target.scalar_cast_from(source) {
                        return Err("unsupported typed IR cast".into());
                    }
                    stack.push(result);
                }
                Op::CodePoint => {
                    Ty::Char.check_mode(mode, "conversions", records)?;
                    pop(&mut stack, Ty::Char)?;
                    stack.push(Ty::Int);
                }
                Op::Float32(bits) => {
                    Ty::Float32.check_mode(mode, "literals", records)?;
                    if !f32::from_bits(bits).is_finite() {
                        return Err("Float32 literal must be finite in IR".into());
                    }
                    stack.push(Ty::Float32);
                }
                Op::Float(bits) => {
                    if mode == Mode::Deterministic {
                        return Err("Float constants are not allowed in deterministic IR".into());
                    }
                    if !f64::from_bits(bits).is_finite() {
                        return Err("non-finite float64 constant in IR".into());
                    }
                    stack.push(Ty::Float);
                }
                Op::Read(id) => {
                    let ty = *g.locals.get(id).ok_or("unknown local slot")?;
                    if (init[id / 64] & (1u64 << (id % 64))) == 0 {
                        return Err(format!("read of uninitialized slot {id}").into());
                    }
                    stack.push(ty);
                }
                Op::Write(id) => {
                    match stack.first() {
                        Some(Ty::CheckedIndex(..)) => {
                            return Err("IR local write escapes live indexed assignment".into());
                        }
                        Some(Ty::CapturedField(_)) => {
                            return Err(
                                "IR local write escapes live compound field assignment".into()
                            );
                        }
                        _ => {}
                    }
                    if id < sig.params.len() {
                        return Err("cannot write parameter slot".into());
                    }
                    pop(&mut stack, *g.locals.get(id).ok_or("unknown local slot")?)?;
                    init[id / 64] |= 1u64 << (id % 64);
                }
                Op::Unary(u) => {
                    let ty = match u {
                        Unary::Neg => match numeric_operand(&stack)? {
                            Ty::UInt | Ty::Wide(WideInt::U128) | Ty::Uint256 => {
                                return Err("unsigned IR negation is not allowed".into())
                            }
                            Ty::Narrow(kind) if kind.unsigned() => {
                                return Err("unsigned IR negation is not allowed".into())
                            }
                            ty => ty,
                        },
                        Unary::Not => Ty::Bool,
                        Unary::BitNot => integer_operand(&stack)?,
                    };
                    pop(&mut stack, ty)?;
                    stack.push(ty)
                }
                Op::Binary(b) => {
                    use Binary::*;
                    let (input, output) = match b {
                        Add | Sub | Mul | Div | Rem => {
                            let ty = numeric_operand(&stack)?;
                            (ty, ty)
                        }
                        Shl | Shr | BitAnd | BitXor | BitOr => {
                            let ty = integer_operand(&stack)?;
                            (ty, ty)
                        }
                        Lt | Le | Gt | Ge => (numeric_operand(&stack)?, Ty::Bool),
                        Eq | Ne => {
                            let ty = *stack.last().ok_or("missing equality operands")?;
                            if ty.atom().is_none() {
                                return Err("non-scalar equality is not supported in IR".into());
                            }
                            (ty, Ty::Bool)
                        }
                        And | Or => return Err("logical short circuit must use branches".into()),
                    };
                    pop(&mut stack, input)?;
                    pop(&mut stack, input)?;
                    stack.push(output);
                }
                Op::Wrapping(operation) => {
                    let ty = if operation.unsigned { Ty::UInt } else { Ty::Int };
                    ty.check_mode(mode, "wrapping arithmetic", records)?;
                    pop(&mut stack, ty)?;
                    pop(&mut stack, ty)?;
                    stack.push(ty);
                }
                Op::MakeArray(len) => {
                    if mode == Mode::Deterministic {
                        return Err("array construction is not allowed in deterministic IR".into());
                    }
                    if !(1..=MAX_ARRAY_LEN).contains(&len) {
                        return Err("invalid IR array width".into());
                    }
                    budget.charge(len)?;
                    let item = *stack.last().ok_or("missing IR array elements")?;
                    let atom = item.atom().ok_or("IR arrays require scalar elements")?;
                    if atom == Atom::CastError {
                        return Err("CastError is not a fixed array element".into());
                    }
                    for _ in 0..len {
                        pop(&mut stack, item)?;
                    }
                    stack.push(Ty::Array(atom, len));
                }
                Op::MakeTuple(len) => {
                    if !(1..=MAX_TUPLE_ITEMS).contains(&len) {
                        return Err("invalid IR tuple width".into());
                    }
                    budget.charge(len)?;
                    let first = stack
                        .len()
                        .checked_sub(len)
                        .ok_or("missing IR tuple elements")?;
                    let shape = TupleShape::new(stack[first..].iter().copied().map(Ty::atom))
                        .ok_or(VerifyError::TupleNeedsAst)?;
                    Ty::Tuple(shape).check_mode(mode, "constructors", records)?;
                    stack.truncate(first);
                    stack.push(Ty::Tuple(shape));
                }
                Op::TupleIndex(index) => {
                    let Some(Ty::Tuple(shape)) = stack.pop() else {
                        return Err("IR positional projection requires a tuple".into());
                    };
                    let member = shape
                        .members()
                        .get(index)
                        .copied()
                        .ok_or("IR tuple projection out of bounds")?;
                    stack.push(Ty::from_atom(member));
                }
                Op::MakeSum(sum, case) => {
                    Ty::Sum(sum).check_mode(mode, "constructors", records)?;
                    if let Some(payload) = sum.payload(case) {
                        pop(&mut stack, payload)?;
                    }
                    stack.push(Ty::Sum(sum));
                }
                Op::MakeRecord(id, ref order) => {
                    Ty::Record(id).check_mode(mode, "constructors", records)?;
                    let layout = records.get(id)?;
                    if order.len() != layout.fields.len() {
                        return Err("IR record constructor has wrong field count".into());
                    }
                    budget.charge(order.len())?;
                    let mut seen = 0u32;
                    for &index in order.iter().rev() {
                        let &(_, ty) = layout
                            .fields
                            .get(index)
                            .ok_or("IR record field index out of bounds")?;
                        let bit = 1u32 << index;
                        if seen & bit != 0 {
                            return Err("duplicate field in IR record constructor".into());
                        }
                        seen |= bit;
                        pop(&mut stack, ty)?;
                    }
                    stack.push(Ty::Record(id));
                }
                Op::Field(field) => {
                    if mode == Mode::Deterministic {
                        return Err("record projection is not allowed in deterministic IR".into());
                    }
                    let Some(Ty::Record(layout)) = stack.pop() else {
                        return Err("IR field projection requires a record".into());
                    };
                    let layout = records.get(layout)?;
                    budget.charge(layout.fields.len())?;
                    let &(_, ty) = layout
                        .fields
                        .iter()
                        .find(|&&(id, _)| id == field)
                        .ok_or("IR field is not in the operand layout")?;
                    if first_visit {
                        // Only definite-init bits can change on revisit; the
                        // projected layout and result width are invariant.
                        projected_cells += ty.aggregate_cells(records);
                    }
                    stack.push(ty);
                }
                Op::ArrayLen => {
                    if mode == Mode::Deterministic {
                        return Err("array length is not allowed in deterministic IR".into());
                    }
                    if !matches!(stack.pop(), Some(Ty::Array(..))) {
                        return Err("IR array_len requires an array".into());
                    }
                    stack.push(Ty::Int);
                }
                Op::Index | Op::ArrayGet => {
                    if mode == Mode::Deterministic {
                        return Err("array indexing is not allowed in deterministic IR".into());
                    }
                    pop(&mut stack, Ty::Int)?;
                    let Some(Ty::Array(atom, _)) = stack.pop() else {
                        return Err("IR indexing requires an array".into());
                    };
                    stack.push(if matches!(op, Op::ArrayGet) {
                        Ty::Sum(SumShape::Option(atom))
                    } else {
                        Ty::from_atom(atom)
                    });
                }
                Op::CheckIndex(place) => {
                    indexed_element(g, &init, sig, records, mode, place, budget)?;
                    pop(&mut stack, Ty::Int)?;
                    if !stack.is_empty() {
                        return Err("indexed mutation must begin without live IR operands".into());
                    }
                    stack.push(Ty::CheckedIndex(place, false));
                }
                Op::ReadIndexed(place) => {
                    let element = indexed_element(g, &init, sig, records, mode, place, budget)?;
                    if stack.as_slice() != [Ty::CheckedIndex(place, false)] {
                        return Err(
                            "IR capture requires the uncaptured checked offset for its array place"
                                .into(),
                        );
                    }
                    if !element.numeric() {
                        return Err(
                            "IR indexed compound mutation requires a numeric element".into()
                        );
                    }
                    stack[0] = Ty::CheckedIndex(place, true);
                    stack.push(element);
                }
                Op::WriteIndexed(place, compound) => {
                    let element = indexed_element(g, &init, sig, records, mode, place, budget)?;
                    pop(&mut stack, element)?;
                    pop(&mut stack, Ty::CheckedIndex(place, compound))?;
                    if !stack.is_empty() {
                        return Err("indexed mutation left extra IR operands".into());
                    }
                }
                Op::CaptureField(place) => {
                    let ty = write_field_type(g, &init, sig, records, mode, place, budget)?;
                    if !ty.numeric() || !stack.is_empty() {
                        return Err(
                            "IR field capture requires a numeric field and empty operand stack"
                                .into(),
                        );
                    }
                    stack.push(Ty::CapturedField(place));
                    stack.push(ty);
                }
                Op::WriteField { place, compound } => {
                    let ty = write_field_type(g, &init, sig, records, mode, place, budget)?;
                    pop(&mut stack, ty)?;
                    if compound {
                        pop(&mut stack, Ty::CapturedField(place))?;
                    }
                    if !stack.is_empty() {
                        return Err("IR field write left extra operands".into());
                    }
                }
                Op::Call(id) => {
                    let f = sigs.get(id).ok_or("unknown callee")?;
                    if f.ret == Ty::Never {
                        return Err("never call must be a terminating IR edge".into());
                    }
                    budget.charge(f.params.len())?;
                    f.ret.check_mode(mode, "calls", records)?;
                    for &t in f.params.iter().rev() {
                        t.check_mode(mode, "calls", records)?;
                        pop(&mut stack, t)?
                    }
                    stack.push(f.ret);
                }
            }
        }
        let targets = match block.exit {
            Exit::End => return Err("control reaches function end without a value".into()),
            Exit::NeverCall(id) => {
                let function = sigs.get(id).ok_or("unknown never callee")?;
                if function.ret != Ty::Never {
                    return Err("terminating IR call must return never".into());
                }
                function.ret.check_mode(mode, "calls", records)?;
                budget.charge(function.params.len())?;
                for &arg in function.params.iter().rev() {
                    arg.check_mode(mode, "calls", records)?;
                    pop(&mut stack, arg)?;
                }
                if !stack.is_empty() {
                    return Err("unexpected operands at terminating IR call".into());
                }
                [None, None]
            }
            Exit::Return => {
                if sig.ret == Ty::Never {
                    return Err("never function cannot have an IR return edge".into());
                }
                pop(&mut stack, sig.ret)?;
                if !stack.is_empty() {
                    return Err("extra values at return".into());
                }
                continue;
            }
            Exit::Jump(j) => [Some((j, None)), None],
            Exit::If(t, f) => {
                pop(&mut stack, Ty::Bool)?;
                [Some((t, None)), Some((f, None))]
            }
            Exit::Try(sum, success) => {
                Ty::Sum(sum).check_mode(mode, "propagation operands", records)?;
                pop(&mut stack, Ty::Sum(sum))?;
                // Failure returns a checked compatible Copy residual
                // directly. Only success carries the preceding operands.
                stack.push(sum.propagation_payload(sig.ret)?);
                [Some((success, None)), None]
            }
            Exit::Match(sum, [first, second]) => {
                Ty::Sum(sum).check_mode(mode, "match operands", records)?;
                pop(&mut stack, Ty::Sum(sum))?;
                if !stack.is_empty() || first == second {
                    return Err("IR match requires one scrutinee and two distinct arms".into());
                }
                [
                    Some((first, sum.payload(Case::First))),
                    Some((second, sum.payload(Case::Second))),
                ]
            }
        };
        for (j, payload) in targets.into_iter().flatten() {
            let edge_stack = payload.as_slice();
            let edge_stack = if edge_stack.is_empty() {
                &stack
            } else {
                edge_stack
            };
            let slot = incoming
                .get_mut(j)
                .ok_or("branch target outside function")?;
            budget.charge(1)?;
            budget.charge(edge_stack.len())?;
            budget.charge(words)?;
            let changed = match slot {
                Some((prev, _)) if prev.as_slice() != edge_stack => {
                    return Err("unequal stack at control-flow join".into())
                }
                Some((_, prev_init)) => {
                    let mut changed = false;
                    for (prev, new) in prev_init.iter_mut().zip(&init) {
                        let intersection = *prev & *new;
                        changed |= intersection != *prev;
                        *prev = intersection;
                    }
                    changed
                }
                None => {
                    *slot = Some((edge_stack.to_vec(), init.clone()));
                    true
                }
            };
            if changed && !queued[j] {
                queued[j] = true;
                work.push_back(j);
            }
        }
    }
    let block_stacks = incoming
        .into_iter()
        .map(|state| {
            state
                .map(|(stack, _)| stack)
                .ok_or("unreachable block in scalar graph".into())
        })
        .collect::<R<_>>()?;
    verify_metering(g)?;
    Ok(VerifiedFlow {
        block_stacks,
        projected_cells,
    })
}

// Removing all metered blocks must leave an acyclic subgraph. This rules
// out any unchecked back-edge cycle even if a future lowering omits a tick.
fn verify_metering(g: &Graph) -> R<()> {
    let unmetered: Vec<_> = g
        .blocks
        .iter()
        .map(|b| !b.ops.iter().any(|op| matches!(op, Op::Tick)))
        .collect();
    let targets = |id: Id| match g.blocks[id].exit {
        Exit::Jump(j) | Exit::Try(_, j) => [Some(j), None],
        Exit::If(t, f) | Exit::Match(_, [t, f]) => [Some(t), Some(f)],
        Exit::End | Exit::Return | Exit::NeverCall(_) => [None, None],
    };
    let mut degree = vec![0usize; g.blocks.len()];
    let mut remaining = 0;
    for (i, clear) in unmetered.iter().copied().enumerate() {
        if clear {
            remaining += 1;
            for j in targets(i).into_iter().flatten().filter(|j| unmetered[*j]) {
                degree[j] += 1;
            }
        }
    }
    let mut pending = (0..g.blocks.len())
        .filter(|&i| unmetered[i] && degree[i] == 0)
        .collect::<Vec<_>>();
    while let Some(i) = pending.pop() {
        remaining -= 1;
        for j in targets(i).into_iter().flatten().filter(|j| unmetered[*j]) {
            degree[j] -= 1;
            if degree[j] == 0 {
                pending.push(j);
            }
        }
    }
    if remaining != 0 {
        return Err("unmetered control-flow cycle".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn block(ops: Vec<Op>, exit: Exit) -> Block {
        Block { ops, exit }
    }
    fn test_graph(blocks: Vec<Block>) -> R<()> {
        let sig = Signature {
            params: vec![],
            ret: Ty::Int,
        };
        verify(
            &Graph {
                record_writes: RecordWrites::default(),
                blocks,
                locals: vec![Ty::Int],
            },
            &sig,
            &[Signature {
                params: vec![Ty::Bool, Ty::Int],
                ret: Ty::Int,
            }],
            &RecordTable::default(),
            Mode::Deterministic,
            &mut VerifyBudget(MAX_VERIFY_WORK),
        )
        .map(|_| ())
        .map_err(VerifyError::diagnostic)
    }

    #[test]
    fn wrapping_verifier_uses_the_same_exact_word_type_for_both_operands_and_result() {
        let run = |op, mode, left, right, ret| {
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals: vec![],
                    blocks: vec![block(vec![Op::Tick, left, right, Op::Wrapping(op)], Exit::Return)],
                },
                &Signature { params: vec![], ret },
                &[],
                &RecordTable::default(),
                mode,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map(|_| ())
            .map_err(VerifyError::diagnostic)
        };
        for op in [WrappingOp::Add, WrappingOp::Sub, WrappingOp::Mul] {
            let unsigned = Wrapping { op, unsigned: true };
            let signed = Wrapping { op, unsigned: false };
            assert!(run(unsigned, Mode::Native, Op::UInt(u64::MAX), Op::UInt(1), Ty::UInt).is_ok());
            assert!(run(signed, Mode::Deterministic, Op::Int(i64::MAX), Op::Int(1), Ty::Int).is_ok());
            for (left, right) in [(Op::Int(0), Op::UInt(1)), (Op::UInt(0), Op::Int(1))] {
                assert!(run(unsigned, Mode::Native, left, right, Ty::UInt)
                    .unwrap_err().contains("expected UInt on stack"));
            }
            assert!(run(unsigned, Mode::Native, Op::UInt(0), Op::UInt(1), Ty::Int)
                .unwrap_err().contains("expected Int on stack"));
            assert!(run(unsigned, Mode::Deterministic, Op::Int(0), Op::Int(1), Ty::Int)
                .unwrap_err().contains("UInt wrapping arithmetic"));
        }
    }

    #[test]
    fn shallow_sum_verifier_checks_constructor_edges_and_profile() {
        let some = SumShape::Option(Atom::Bool);
        let wrong_sum = SumShape::Result(Atom::Bool, Atom::Int);
        let check = |mode, locals, blocks| {
            let sig = Signature {
                params: vec![],
                ret: Ty::Int,
            };
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    blocks,
                    locals,
                },
                &sig,
                &[],
                &RecordTable::default(),
                mode,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        let build = |payload, dispatch, targets, slot| {
            vec![
                block(
                    vec![Op::Tick, payload, Op::MakeSum(some, Case::Second)],
                    Exit::Match(dispatch, targets),
                ),
                block(vec![Op::Int(0)], Exit::Return),
                block(vec![Op::Write(slot), Op::Int(42)], Exit::Return),
            ]
        };
        let good = || build(Op::Bool(true), some, [1, 2], 0);
        let checked = check(Mode::Native, vec![Ty::Bool], good()).unwrap();
        assert_eq!(checked.block_stacks, vec![vec![], vec![], vec![Ty::Bool]]);
        assert!(check(Mode::Deterministic, vec![Ty::Bool], good())
            .unwrap_err()
            .contains("not allowed in deterministic IR"));
        for (body, reason) in [
            (build(Op::Int(42), some, [1, 2], 0), "expected Bool"),
            (build(Op::Bool(true), wrong_sum, [1, 2], 0), "expected Sum"),
            (build(Op::Bool(true), some, [2, 1], 0), "expected Bool"),
            (build(Op::Bool(true), some, [2, 2], 0), "two distinct arms"),
            (
                build(Op::Bool(true), some, [1, 3], 0),
                "branch target outside function",
            ),
        ] {
            assert!(
                check(Mode::Native, vec![Ty::Bool], body)
                    .unwrap_err()
                    .contains(reason),
                "{reason}"
            );
        }
        let escaped = vec![
            block(
                vec![Op::Tick, Op::MakeSum(some, Case::First)],
                Exit::Match(some, [1, 2]),
            ),
            block(vec![], Exit::Jump(3)),
            block(vec![Op::Write(0)], Exit::Jump(3)),
            block(vec![Op::Read(0), Op::Int(42)], Exit::Return),
        ];
        assert!(check(Mode::Native, vec![Ty::Bool], escaped)
            .unwrap_err()
            .contains("uninitialized slot"));
        let cycle = vec![
            block(vec![Op::Tick], Exit::Jump(1)),
            block(
                vec![Op::MakeSum(some, Case::First)],
                Exit::Match(some, [1, 2]),
            ),
            block(vec![Op::Write(0), Op::Int(42)], Exit::Return),
        ];
        assert!(check(Mode::Native, vec![Ty::Bool], cycle)
            .unwrap_err()
            .contains("unmetered control-flow cycle"));
    }

    #[test]
    fn propagation_verifier_checks_exact_residual_and_preserves_prefix_only_on_success() {
        let input = SumShape::Result(Atom::Int, Atom::Bool);
        let output = SumShape::Result(Atom::Bool, Atom::Bool);
        let result = |input_ty, branch, enclosing, continuation| {
            let sig = Signature {
                params: vec![Ty::Sum(input_ty)],
                ret: enclosing,
            };
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals: sig.params.clone(),
                    blocks: vec![
                        block(vec![Op::Tick, Op::Int(41), Op::Read(0)], branch),
                        continuation,
                    ],
                },
                &sig,
                &[],
                &RecordTable::default(),
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        let success = || {
            block(
                vec![
                    Op::Binary(Binary::Add),
                    Op::Int(42),
                    Op::Binary(Binary::Eq),
                    Op::MakeSum(output, Case::First),
                ],
                Exit::Return,
            )
        };
        let good = result(input, Exit::Try(input, 1), Ty::Sum(output), success()).unwrap();
        assert_eq!(good.block_stacks[1], vec![Ty::Int, Ty::Int]);
        for (enclosing, reason) in [
            (
                Ty::Sum(SumShape::Result(Atom::Bool, Atom::Int)),
                "exact error type",
            ),
            (Ty::Sum(SumShape::Option(Atom::Bool)), "same sum family"),
            (Ty::Bool, "same sum family"),
        ] {
            assert!(result(input, Exit::Try(input, 1), enclosing, success())
                .unwrap_err()
                .contains(reason));
        }
        assert!(result(
            input,
            Exit::Try(SumShape::Result(Atom::Bool, Atom::Bool), 1),
            Ty::Sum(output),
            success()
        )
        .unwrap_err()
        .contains("expected Sum"));
        assert!(
            result(input, Exit::Try(input, 2), Ty::Sum(output), success())
                .unwrap_err()
                .contains("branch target outside function")
        );
        let bad_stack = block(vec![Op::MakeSum(output, Case::Second)], Exit::Return);
        assert!(
            result(input, Exit::Try(input, 1), Ty::Sum(output), bad_stack)
                .unwrap_err()
                .contains("expected Bool")
        );

        // The success edge is part of the unmetered-cycle check, even
        // though failure would directly terminate this function.
        let option = SumShape::Option(Atom::Bool);
        let sig = Signature {
            params: vec![Ty::Sum(option)],
            ret: Ty::Sum(option),
        };
        let loop_graph = Graph {
            record_writes: RecordWrites::default(),
            locals: vec![Ty::Sum(option), Ty::Bool],
            blocks: vec![
                block(vec![Op::Tick, Op::Read(0)], Exit::Try(option, 1)),
                block(vec![Op::Write(1), Op::Read(0)], Exit::Try(option, 1)),
            ],
        };
        assert_eq!(
            verify(
                &loop_graph,
                &sig,
                &[],
                &RecordTable::default(),
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .unwrap_err()
            .diagnostic(),
            "unmetered control-flow cycle"
        );
    }

    #[test]
    fn general_budget_fallback_retains_verified_bodies_and_shared_call_symbols() {
        let p = super::super::parse::parse(
            "int first() {return last();} int last(){return 42;} int main(){return first();}",
        )
        .unwrap();
        // One block, one visit, and two ops consumes exactly four units.
        assert_eq!(
            plan_general_with_budget(&p, 4).unwrap(),
            vec![NativeDecision::Verified, NativeDecision::Work, NativeDecision::Work]
        );
        let scalars = compile_general_with_budget(&p, 4).unwrap();
        let mut out = String::new();
        assert!(scalars.emit_function(&mut out, "first"));
        assert!(!scalars.emit_function(&mut out, "last"));
        assert!(!scalars.emit_function(&mut out, "main"));
        assert!(out.contains("dur_fn_6c617374()")); // Call the AST-emitted last.
    }

    #[test]
    fn integer_bit_operators_reject_noninteger_verified_stacks() {
        let run = |op, input: Vec<Op>| {
            let mut ops = input;
            ops.push(op);
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals: vec![],
                    blocks: vec![block(ops, Exit::Return)],
                },
                &Signature {
                    params: vec![],
                    ret: Ty::Int,
                },
                &[],
                &RecordTable::default(),
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
        };
        for binary in [
            Binary::BitAnd,
            Binary::BitXor,
            Binary::BitOr,
            Binary::Shl,
            Binary::Shr,
        ] {
            assert!(run(Op::Binary(binary), vec![Op::Int(-1), Op::Int(63)]).is_ok());
            assert!(run(Op::Binary(binary), vec![Op::Float(0), Op::Int(0)]).is_err());
            assert!(run(Op::Binary(binary), vec![Op::Int(0), Op::Bool(true)]).is_err());
        }
        assert!(run(Op::Unary(Unary::BitNot), vec![Op::Int(-1)]).is_ok());
        assert!(run(Op::Unary(Unary::BitNot), vec![Op::Bool(true)]).is_err());
    }

    #[test]
    fn float_verifier_enforces_finiteness_same_type_and_deterministic_exclusion() {
        let verify_one = |mode, locals, ret, ops, sigs: &[Signature]| {
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals,
                    blocks: vec![block(ops, Exit::Return)],
                },
                &Signature {
                    params: vec![],
                    ret,
                },
                sigs,
                &RecordTable::default(),
                mode,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        let float = || Op::Float(1); // The smallest positive finite subnormal.
        let sum = vec![float(), float(), Op::Binary(Binary::Add)];
        assert!(verify_one(Mode::Native, vec![], Ty::Float, sum, &[]).is_ok());
        let rejects = |mode, locals, ret, ops, sigs, reason: &str| {
            let message = verify_one(mode, locals, ret, ops, sigs).unwrap_err();
            assert!(message.contains(reason), "{message:?} != {reason:?}");
        };
        for bits in [
            f64::NAN.to_bits(),
            f64::INFINITY.to_bits(),
            f64::NEG_INFINITY.to_bits(),
        ] {
            rejects(
                Mode::Native,
                vec![],
                Ty::Float,
                vec![Op::Float(bits)],
                &[],
                "non-finite",
            );
        }
        rejects(
            Mode::Native,
            vec![],
            Ty::Float,
            vec![Op::Int(1), float(), Op::Binary(Binary::Add)],
            &[],
            "expected Float",
        );
        rejects(
            Mode::Native,
            vec![],
            Ty::Bool,
            vec![float(), Op::Unary(Unary::Not)],
            &[],
            "expected Bool",
        );
        rejects(
            Mode::Deterministic,
            vec![],
            Ty::Int,
            vec![float()],
            &[],
            "Float constants",
        );
        rejects(
            Mode::Deterministic,
            vec![Ty::Float],
            Ty::Int,
            vec![Op::Int(1)],
            &[],
            "Float types",
        );
        rejects(
            Mode::Deterministic,
            vec![],
            Ty::Float,
            vec![Op::Int(1)],
            &[],
            "Float types",
        );
        let callees = [Signature {
            params: vec![],
            ret: Ty::Float,
        }];
        let message = verify_one(
            Mode::Deterministic,
            vec![],
            Ty::Int,
            vec![Op::Call(0)],
            &callees,
        )
        .unwrap_err();
        assert!(message.contains("Float calls"), "{message:?}");
    }

    #[test]
    fn tuple_verifier_rejects_bad_arity_shape_projection_and_mode() {
        let run = |mode, ops| {
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals: vec![],
                    blocks: vec![block(ops, Exit::Return)],
                },
                &Signature {
                    params: vec![],
                    ret: Ty::Int,
                },
                &[],
                &RecordTable::default(),
                mode,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        use Op::{Bool, Int, MakeArray, MakeTuple, TupleIndex};
        let valid = vec![Bool(true), Int(42), MakeTuple(2), TupleIndex(1)];
        assert!(run(Mode::Native, valid.clone()).is_ok());
        assert!(run(Mode::Deterministic, valid).is_err());
        for (ops, fragment) in [
            (vec![MakeTuple(0)], "invalid IR tuple width"),
            (
                vec![MakeTuple(MAX_TUPLE_ITEMS + 1)],
                "invalid IR tuple width",
            ),
            (vec![Int(1), MakeTuple(2)], "missing IR tuple elements"),
            (
                vec![Int(1), MakeArray(1), MakeTuple(1)],
                "needs scalar members",
            ),
            (vec![Int(1), MakeTuple(1), TupleIndex(1)], "out of bounds"),
            (vec![Int(1), TupleIndex(0)], "requires a tuple"),
            (
                vec![Int(1), Bool(true), MakeTuple(2), TupleIndex(1)],
                "expected Int",
            ),
        ] {
            let error = run(Mode::Native, ops).unwrap_err();
            assert!(error.contains(fragment), "{error:?} lacked {fragment:?}");
        }
    }

    #[test]
    fn verifies_array_shape_items_index_type_and_profile_at_ir_boundary() {
        let run = |mode, locals, ret, ops, sigs: &[Signature]| {
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals,
                    blocks: vec![block(ops, Exit::Return)],
                },
                &Signature {
                    params: vec![],
                    ret,
                },
                sigs,
                &RecordTable::default(),
                mode,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        use Op::{Bool, Call, Index, Int, MakeArray};
        let int2 = Ty::Array(Atom::Int, 2);
        let int1 = Ty::Array(Atom::Int, 1);
        let make = vec![Int(41), Int(42), MakeArray(2)];
        assert!(run(Mode::Native, vec![], int2, make.clone(), &[]).is_ok());
        assert!(run(
            Mode::Native,
            vec![],
            Ty::Int,
            [make.clone(), vec![Int(1), Index]].concat(),
            &[]
        )
        .is_ok());
        let length = [make.clone(), vec![Op::ArrayLen]].concat();
        assert!(run(Mode::Native, vec![], Ty::Int, length.clone(), &[]).is_ok());
        assert!(run(Mode::Native, vec![], Ty::Bool, length, &[])
            .unwrap_err().contains("expected Bool"));
        let wrong_operand = vec![Int(42), Op::ArrayLen];
        assert!(run(Mode::Native, vec![], Ty::Int, wrong_operand.clone(), &[])
            .unwrap_err().contains("array_len requires an array"));
        assert!(run(Mode::Deterministic, vec![], Ty::Int, wrong_operand, &[])
            .unwrap_err().contains("array length is not allowed"));
        let optional = Ty::Sum(SumShape::Option(Atom::Int));
        let other_option = Ty::Sum(SumShape::Option(Atom::Bool));
        let recovery = [make.clone(), vec![Int(-1), Op::ArrayGet]].concat();
        assert!(run(Mode::Native, vec![], optional, recovery.clone(), &[]).is_ok());
        assert!(run(Mode::Native, vec![], other_option, recovery, &[]).is_err());
        assert!(run(
            Mode::Native,
            vec![],
            optional,
            [make.clone(), vec![Bool(false), Op::ArrayGet]].concat(),
            &[]
        )
        .is_err());
        for (ret, ops, reason) in [
            (int2, vec![MakeArray(0)], "invalid IR array width"),
            (int2, vec![MakeArray(65)], "invalid IR array width"),
            (
                int2,
                vec![Int(1), Bool(false), MakeArray(2)],
                "expected Bool",
            ),
            (int1, make.clone(), "expected Array(Int, 1)"),
            (
                Ty::Int,
                [make.clone(), vec![Bool(false), Index]].concat(),
                "expected Int",
            ),
            (
                Ty::Int,
                vec![Int(0), Int(0), Index],
                "IR indexing requires an array",
            ),
            (
                Ty::Int,
                vec![Int(0), MakeArray(1), MakeArray(1)],
                "scalar elements",
            ),
        ] {
            let error = run(Mode::Native, vec![], ret, ops, &[]).unwrap_err();
            assert!(error.contains(reason), "{error:?} lacked {reason:?}");
        }
        let call = [Signature {
            params: vec![int1],
            ret: Ty::Int,
        }];
        let wrong_call = [make.clone(), vec![Call(0)]].concat();
        assert!(run(Mode::Native, vec![], Ty::Int, wrong_call, &call)
            .unwrap_err()
            .contains("expected Array(Int, 1)"));
        assert!(run(Mode::Deterministic, vec![], Ty::Int, make, &[])
            .unwrap_err()
            .contains("array construction"));
        assert!(
            run(Mode::Deterministic, vec![int1], Ty::Int, vec![Int(0)], &[])
                .unwrap_err()
                .contains("array types")
        );
        assert!(
            run(Mode::Deterministic, vec![], Ty::Int, vec![Call(0)], &call)
                .unwrap_err()
                .contains("array calls")
        );
    }

    #[test]
    fn checked_index_token_is_live_only_for_one_initialized_array_local() {
        use Op::{CheckIndex, Int, MakeArray, ReadIndexed, Tick, Write, WriteIndexed};
        let array = Ty::Array(Atom::Int, 1);
        let sig = Signature {
            params: vec![],
            ret: Ty::Int,
        };
        let init = [
            Int(11),
            MakeArray(1),
            Write(0),
            Int(22),
            MakeArray(1),
            Write(1),
        ];
        let valid = [
            Int(0),
            CheckIndex(ArrayPlace::Local(0)),
            ReadIndexed(ArrayPlace::Local(0)),
            WriteIndexed(ArrayPlace::Local(0), true),
            Int(42),
        ];
        let check_writes = |body: &[Op], writable| {
            verify(
                &Graph {
                    record_writes: RecordWrites {
                        writable,
                        ..RecordWrites::default()
                    },
                    locals: vec![array, array],
                    blocks: vec![block([init.as_slice(), body].concat(), Exit::Return)],
                },
                &sig,
                &[],
                &RecordTable::default(),
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        let check = |body: &[Op]| check_writes(body, BTreeSet::from([0, 1]));
        assert!(check(&valid).is_ok());
        // Slot 1 is mutable and has the same array type as slot 0. Its
        // capability cannot authorize a store or compound capture in slot 0.
        for write in [
            valid.to_vec(),
            vec![
                Int(0),
                CheckIndex(ArrayPlace::Local(0)),
                Int(2),
                WriteIndexed(ArrayPlace::Local(0), false),
                Int(42),
            ],
        ] {
            assert_eq!(
                check_writes(&write, BTreeSet::from([1])).unwrap_err(),
                "IR indexed mutation requires a mutable array local"
            );
        }
        for (body, reason) in [
            (
                vec![
                    Int(0),
                    Int(9),
                    WriteIndexed(ArrayPlace::Local(0), false),
                    Int(42),
                ],
                "expected CheckedIndex(Local(0), false)",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(ArrayPlace::Local(0)),
                    Int(9),
                    WriteIndexed(ArrayPlace::Local(1), false),
                    Int(42),
                ],
                "expected CheckedIndex(Local(1), false)",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(ArrayPlace::Local(0)),
                    ReadIndexed(ArrayPlace::Local(1)),
                ],
                "capture requires the uncaptured checked offset",
            ),
            (
                vec![Int(0), CheckIndex(ArrayPlace::Local(0)), Tick],
                "offset crosses a statement boundary",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(ArrayPlace::Local(0)),
                    Int(3),
                    MakeArray(1),
                    Write(0),
                ],
                "write escapes live indexed assignment",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(ArrayPlace::Local(0)),
                    Int(3),
                    Int(0),
                    CheckIndex(ArrayPlace::Local(1)),
                ],
                "without live IR operands",
            ),
            (
                vec![Int(0), CheckIndex(ArrayPlace::Local(0)), Int(42)],
                "extra values at return",
            ),
        ] {
            let error = check(&body).unwrap_err();
            assert!(error.contains(reason), "{error:?} lacked {reason:?}");
        }
        let forged = Graph {
            record_writes: RecordWrites::default(),
            locals: vec![array],
            blocks: vec![block(
                vec![
                    Int(0),
                    CheckIndex(ArrayPlace::Local(0)),
                    Int(1),
                    WriteIndexed(ArrayPlace::Local(0), false),
                    Int(42),
                ],
                Exit::Return,
            )],
        };
        for (signature, reason) in [
            (
                Signature {
                    params: vec![],
                    ret: Ty::Int,
                },
                "uninitialized slot 0",
            ),
            (
                Signature {
                    params: vec![array],
                    ret: Ty::Int,
                },
                "cannot index-mutate",
            ),
            (
                Signature {
                    params: vec![],
                    ret: Ty::CheckedIndex(ArrayPlace::Local(0), false),
                },
                "offset cannot appear",
            ),
        ] {
            let error = verify(
                &forged,
                &signature,
                &[],
                &RecordTable::default(),
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .unwrap_err()
            .diagnostic();
            assert!(error.contains(reason), "{error:?} lacked {reason:?}");
        }
        let wrong_join = Graph {
            record_writes: RecordWrites {
                writable: BTreeSet::from([0, 1]),
                ..RecordWrites::default()
            },
            locals: vec![array, array],
            blocks: vec![
                block(
                    [init.as_slice(), &[Op::Bool(true)]].concat(),
                    Exit::If(1, 2),
                ),
                block(
                    vec![Int(0), CheckIndex(ArrayPlace::Local(0))],
                    Exit::Jump(3),
                ),
                block(
                    vec![Int(0), CheckIndex(ArrayPlace::Local(1))],
                    Exit::Jump(3),
                ),
                block(
                    vec![Int(1), WriteIndexed(ArrayPlace::Local(0), false), Int(42)],
                    Exit::Return,
                ),
            ],
        };
        let error = verify(
            &wrong_join,
            &sig,
            &[],
            &RecordTable::default(),
            Mode::Native,
            &mut VerifyBudget(MAX_VERIFY_WORK),
        )
        .unwrap_err()
        .diagnostic();
        assert_eq!(error, "unequal stack at control-flow join");
    }

    #[test]
    fn record_ir_verifies_nominal_layout_permutation_projection_and_profile() {
        let p = super::super::parse::parse(
            "struct A { int x; bool y; } struct B { int x; bool z; } int main(){return 0;}",
        )
        .unwrap();
        let records = RecordTable::from_program(&p);
        let a = records.ids["A"];
        let b = records.ids["B"];
        let x = records.field_ids["x"];
        let z = records.field_ids["z"];
        let run = |mode, ret, ops: Vec<Op>, sigs: &[Signature]| {
            verify(
                &Graph {
                    record_writes: RecordWrites::default(),
                    locals: vec![],
                    blocks: vec![block(ops, Exit::Return)],
                },
                &Signature {
                    params: vec![],
                    ret,
                },
                sigs,
                &records,
                mode,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
            .map_err(VerifyError::diagnostic)
        };
        use Op::{Bool, Call, Field, Int, MakeRecord};
        let literal = vec![Bool(true), Int(42), MakeRecord(a, Box::new([1, 0]))];
        assert!(run(Mode::Native, Ty::Record(a), literal.clone(), &[]).is_ok());
        assert!(run(
            Mode::Native,
            Ty::Int,
            [literal.clone(), vec![Field(x)]].concat(),
            &[]
        )
        .is_ok());
        for (ops, reason) in [
            (
                vec![Int(42), MakeRecord(999, Box::new([0]))],
                "unknown IR record layout",
            ),
            (
                vec![Int(42), MakeRecord(a, Box::new([0]))],
                "wrong field count",
            ),
            (
                vec![Int(0), Int(42), MakeRecord(a, Box::new([0, 0]))],
                "duplicate field",
            ),
            (
                vec![Int(0), Int(42), MakeRecord(a, Box::new([0, 2]))],
                "field index out of bounds",
            ),
            (
                vec![Int(0), Int(42), MakeRecord(a, Box::new([1, 0]))],
                "expected Bool",
            ),
            (
                [literal.clone(), vec![Field(z)]].concat(),
                "field is not in the operand layout",
            ),
        ] {
            let error = run(Mode::Native, Ty::Int, ops, &[]).unwrap_err();
            assert!(error.contains(reason), "{error:?} lacked {reason:?}");
        }
        let callee = [Signature {
            params: vec![Ty::Record(b)],
            ret: Ty::Int,
        }];
        let bad_call = run(
            Mode::Native,
            Ty::Int,
            [literal.clone(), vec![Call(0)]].concat(),
            &callee,
        )
        .unwrap_err();
        assert!(bad_call.contains("expected Record(1)"), "{bad_call:?}");
        assert!(run(Mode::Deterministic, Ty::Int, literal.clone(), &[])
            .unwrap_err()
            .contains("record constructors"));
        let branch = Graph {
            record_writes: RecordWrites::default(),
            locals: vec![],
            blocks: vec![
                block(vec![Bool(true)], Exit::If(1, 2)),
                block(literal, Exit::Jump(3)),
                block(
                    vec![Int(42), Bool(true), MakeRecord(b, Box::new([0, 1]))],
                    Exit::Jump(3),
                ),
                block(vec![Field(x)], Exit::Return),
            ],
        };
        let error = verify(
            &branch,
            &Signature {
                params: vec![],
                ret: Ty::Int,
            },
            &[],
            &records,
            Mode::Native,
            &mut VerifyBudget(MAX_VERIFY_WORK),
        )
        .unwrap_err()
        .diagnostic();
        assert_eq!(error, "unequal stack at control-flow join");
    }

    #[test]
    fn nested_record_layout_checks_depth_leaf_count_and_nominal_child_types() {
        let mut source = String::new();
        for n in 0..MAX_RECORD_DEPTH {
            source.push_str(&format!("struct D{n} {{ D{} child; }} ", n + 1));
        }
        source.push_str(&format!("struct D{MAX_RECORD_DEPTH} {{ int leaf; }} "));
        source.push_str("struct Cycle { Cycle child; } struct A { int n; } struct B { int n; } struct Wrap { A child; } ");
        let fields = (0..32).map(|i| format!("int f{i};")).collect::<String>();
        source.push_str(&format!("struct Wide {{ {fields} }} "));
        let eight = (0..8).map(|i| format!("Wide w{i};")).collect::<String>();
        source.push_str(&format!(
            "struct Full {{ {eight} }} struct Over {{ {eight} int extra; }} "
        ));
        source.push_str("int main(){return 0;}");
        let p = super::super::parse::parse(&source).unwrap();
        let records = RecordTable::from_program(&p);
        assert!(!records.ids.contains_key("D0"));
        assert!(!records.ids.contains_key("Cycle"));
        assert!(!records.ids.contains_key("Over"));
        assert_eq!(records.layouts[records.ids["D1"]].depth, MAX_RECORD_DEPTH);
        assert_eq!(records.layouts[records.ids["Full"]].cells, MAX_RECORD_CELLS);
        let wrap = records.ids["Wrap"];
        let a = records.ids["A"];
        let b = records.ids["B"];
        let child = records.field_ids["child"];
        let n = records.field_ids["n"];
        let test = |id| {
            let graph = Graph {
                record_writes: RecordWrites::default(),
                locals: vec![],
                blocks: vec![block(
                    vec![
                        Op::Int(42),
                        Op::MakeRecord(id, Box::new([0])),
                        Op::MakeRecord(wrap, Box::new([0])),
                        Op::Field(child),
                        Op::Field(n),
                    ],
                    Exit::Return,
                )],
            };
            verify(
                &graph,
                &Signature {
                    params: vec![],
                    ret: Ty::Int,
                },
                &[],
                &records,
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
        };
        assert_eq!(test(a).unwrap().projected_cells, 1);
        assert!(test(b)
            .unwrap_err()
            .diagnostic()
            .contains("expected Record"));
    }

    #[test]
    fn repeated_verifier_visit_counting_keeps_one_projected_nested_value() {
        let p = super::super::parse::parse(
            "struct A { int n; } struct Wrap { A child; } int main(){return 0;}",
        )
        .unwrap();
        let records = RecordTable::from_program(&p);
        let wrap = records.ids["Wrap"];
        let child = records.field_ids["child"];
        let n = records.field_ids["n"];
        // Block 3 is processed first via path 1 with scratch slot 1 initialized.
        // Path 2 -> 4 then weakens initialization and forces a second visit.
        let locals = vec![Ty::Record(wrap), Ty::Int];
        let graph = Graph {
            record_writes: RecordWrites::default(),
            locals,
            blocks: vec![
                block(vec![Op::Bool(false)], Exit::If(1, 2)),
                block(vec![Op::Int(31), Op::Write(1)], Exit::Jump(3)),
                block(vec![], Exit::Jump(4)),
                block(
                    vec![Op::Read(0), Op::Field(child), Op::Field(n)],
                    Exit::Return,
                ),
                block(vec![], Exit::Jump(3)),
            ],
        };
        let verified = verify(
            &graph,
            &Signature {
                params: vec![Ty::Record(wrap)],
                ret: Ty::Int,
            },
            &[],
            &records,
            Mode::Native,
            &mut VerifyBudget(MAX_VERIFY_WORK),
        )
        .unwrap();
        assert_eq!(verified.projected_cells, 1);
    }

    #[test]
    fn projected_write_checks_nominal_path_mutability_initialization_and_matching_capture() {
        let p = super::super::parse::parse(
            "struct A { int n; } struct B { int absent; } struct Wrap { A child; } int main(){return 0;}"
        ).unwrap();
        let records = RecordTable::from_program(&p);
        let wrap = records.ids["Wrap"];
        let a = records.ids["A"];
        let child = records.field_ids["child"];
        let n = records.field_ids["n"];
        let absent = records.field_ids["absent"];
        let init = [
            Op::Int(41),
            Op::MakeRecord(a, Box::new([0])),
            Op::MakeRecord(wrap, Box::new([0])),
            Op::Write(0),
        ];
        let test = |writable, signature, ops: &[Op]| {
            let places = vec![
                RecordPlace {
                    local: 0,
                    fields: Box::new([child, n]),
                },
                RecordPlace {
                    local: 0,
                    fields: Box::new([child, n]),
                },
                RecordPlace {
                    local: 0,
                    fields: Box::new([child, absent]),
                },
                RecordPlace {
                    local: 0,
                    fields: Box::new([child, n, absent]),
                },
            ];
            let graph = Graph {
                record_writes: RecordWrites { places, writable },
                locals: vec![Ty::Record(wrap)],
                blocks: vec![block(ops.to_vec(), Exit::Return)],
            };
            verify(
                &graph,
                &signature,
                &[],
                &records,
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
        };
        let local = || Signature {
            params: vec![],
            ret: Ty::Int,
        };
        let fields = |ops: &[Op]| [init.as_slice(), ops].concat();
        let write = |place, compound| Op::WriteField { place, compound };
        let update = [
            Op::CaptureField(0),
            Op::Int(1),
            Op::Binary(Binary::Add),
            write(0, true),
            Op::Int(42),
        ];
        assert!(test(BTreeSet::from([0]), local(), &fields(&update)).is_ok());
        let errors = [
            (
                true,
                local(),
                fields(&[Op::CaptureField(0), write(1, true)]),
                "expected CapturedField(1)",
            ),
            (
                true,
                local(),
                fields(&[Op::Int(1), write(0, true)]),
                "expected CapturedField(0)",
            ),
            (
                true,
                local(),
                fields(&[Op::Int(1), write(2, false)]),
                "not in the nominal layout",
            ),
            (
                true,
                local(),
                fields(&[Op::Int(1), write(3, false)]),
                "non-record field",
            ),
            (
                true,
                local(),
                fields(&[Op::Bool(true), write(0, false)]),
                "expected Int",
            ),
            (
                true,
                local(),
                fields(&[Op::CaptureField(0), Op::Tick]),
                "crosses a statement boundary",
            ),
            (
                false,
                local(),
                fields(&[Op::Int(1), write(0, false)]),
                "requires a mutable local",
            ),
            (
                true,
                local(),
                vec![Op::Int(1), write(0, false)],
                "uninitialized local",
            ),
            (
                true,
                Signature {
                    params: vec![Ty::Record(wrap)],
                    ret: Ty::Int,
                },
                vec![Op::Int(1), write(0, false)],
                "requires a mutable local",
            ),
        ];
        for (writable, signature, ops, reason) in errors {
            let set = if writable {
                BTreeSet::from([0])
            } else {
                BTreeSet::new()
            };
            let error = test(set, signature, &ops).unwrap_err().diagnostic();
            assert!(error.contains(reason), "{error:?} lacked {reason:?}");
        }
    }

    #[test]
    fn record_array_fields_keep_type_and_count_transitive_leaves() {
        let p = super::super::parse::parse(
            "struct Leaf { int[2] data; } struct Max { int[64] a; int[64] b; bool[64] c; float64[64] d; } struct Extra { Max child; int[1] over; } int main(){return 0;}"
        ).unwrap();
        let table = RecordTable::from_program(&p);
        assert_eq!(table.layouts[table.ids["Leaf"]].cells, 2);
        assert_eq!(table.layouts[table.ids["Max"]].cells, 256);
        assert!(!table.ids.contains_key("Extra"));
        let leaf = table.ids["Leaf"];
        let data = table.field_ids["data"];
        let run = |values: Vec<Op>, len| {
            let graph = Graph {
                record_writes: RecordWrites::default(),
                locals: vec![],
                blocks: vec![block(
                    [
                        values,
                        vec![
                            Op::MakeArray(len),
                            Op::MakeRecord(leaf, Box::new([0])),
                            Op::Field(data),
                            Op::Int(1),
                            Op::Index,
                        ],
                    ]
                    .concat(),
                    Exit::Return,
                )],
            };
            verify(
                &graph,
                &Signature {
                    params: vec![],
                    ret: Ty::Int,
                },
                &[],
                &table,
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
        };
        let result = run(vec![Op::Int(8), Op::Int(42)], 2).unwrap();
        assert_eq!(result.projected_cells, 2);
        let wrong_width = run(vec![Op::Int(8)], 1).unwrap_err().diagnostic();
        assert!(
            wrong_width.contains("expected Array(Int, 2)"),
            "{wrong_width}"
        );
        let wrong_atom = run(vec![Op::Bool(true), Op::Bool(false)], 2)
            .unwrap_err()
            .diagnostic();
        assert!(
            wrong_atom.contains("expected Array(Int, 2)"),
            "{wrong_atom}"
        );
    }

    #[test]
    fn projected_offsets_cannot_change_roots_paths_or_capture_state() {
        let p = super::super::parse::parse(
            "struct Boxed { int[1] first; int[1] second; bool[1] flags; int plain; } int main(){return 0;}"
        ).unwrap();
        let records = RecordTable::from_program(&p);
        let id = records.ids["Boxed"];
        let fields = ["first", "second", "flags", "plain"];
        let projected = ArrayPlace::Projected(0);
        let other = ArrayPlace::Projected(1);
        let standalone = ArrayPlace::Local(1);
        use Op::{Bool, CheckIndex, Int, MakeArray, MakeRecord, ReadIndexed, Write, WriteIndexed};
        let init = [
            Int(1),
            MakeArray(1),
            Int(2),
            MakeArray(1),
            Bool(false),
            MakeArray(1),
            Int(3),
            MakeRecord(id, Box::new([0, 1, 2, 3])),
            Write(0),
            Int(4),
            MakeArray(1),
            Write(1),
        ];
        let run = |ops: &[Op]| {
            let graph = Graph {
                locals: vec![Ty::Record(id), Ty::Array(Atom::Int, 1)],
                record_writes: RecordWrites {
                    places: fields
                        .iter()
                        .map(|name| RecordPlace {
                            local: 0,
                            fields: Box::new([records.field_ids[*name]]),
                        })
                        .collect(),
                    writable: BTreeSet::from([0, 1]),
                },
                blocks: vec![block([init.as_slice(), ops].concat(), Exit::Return)],
            };
            verify(
                &graph,
                &Signature {
                    params: vec![],
                    ret: Ty::Int,
                },
                &[],
                &records,
                Mode::Native,
                &mut VerifyBudget(MAX_VERIFY_WORK),
            )
        };
        assert!(run(&[
            Int(0),
            CheckIndex(projected),
            Int(42),
            WriteIndexed(projected, false),
            Int(42),
        ])
        .is_ok());
        assert!(run(&[
            Int(0),
            CheckIndex(projected),
            ReadIndexed(projected),
            Int(41),
            Op::Binary(Binary::Add),
            WriteIndexed(projected, true),
            Int(42),
        ])
        .is_ok());
        for (ops, reason) in [
            (
                vec![
                    Int(0),
                    CheckIndex(projected),
                    Int(1),
                    WriteIndexed(other, false),
                ],
                "CheckedIndex(Projected(1), false)",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(projected),
                    Int(1),
                    WriteIndexed(standalone, false),
                ],
                "CheckedIndex(Local(1), false)",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(projected),
                    Int(1),
                    WriteIndexed(projected, true),
                ],
                "CheckedIndex(Projected(0), true)",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(projected),
                    ReadIndexed(projected),
                    WriteIndexed(projected, false),
                ],
                "CheckedIndex(Projected(0), false)",
            ),
            (
                vec![Int(0), CheckIndex(projected), ReadIndexed(other)],
                "uncaptured checked offset",
            ),
            (
                vec![
                    Int(0),
                    CheckIndex(ArrayPlace::Projected(2)),
                    ReadIndexed(ArrayPlace::Projected(2)),
                ],
                "requires a numeric element",
            ),
            (
                vec![Int(0), CheckIndex(ArrayPlace::Projected(3))],
                "requires a fixed scalar array field",
            ),
        ] {
            let error = run(&ops).unwrap_err().diagnostic();
            assert!(error.contains(reason), "{error:?} lacked {reason:?}");
        }
    }

    #[test]
    fn rejects_corrupted_graphs_before_emission() {
        use Exit::*;
        use Op::*;
        for (blocks, reason) in [
            (vec![], "missing entry"),
            (vec![block(vec![], End)], "without a value"),
            (vec![block(vec![], Jump(99))], "branch target"),
            (vec![block(vec![Int(1)], If(0, 0))], "expected Bool"),
            (vec![block(vec![Bool(false)], Return)], "expected Int"),
            (vec![block(vec![Int(1), Int(1)], Return)], "extra values"),
            (vec![block(vec![Read(37)], Return)], "unknown local"),
            (
                vec![block(vec![Bool(false), Write(0)], Return)],
                "expected Int",
            ),
            (vec![block(vec![Call(1)], Return)], "unknown callee"),
            (
                vec![block(vec![Int(1), Bool(false), Call(0)], Return)],
                "expected Int",
            ),
            (
                vec![block(vec![Binary(super::Binary::Add)], Return)],
                "expected numeric operand",
            ),
            (
                vec![block(vec![Int(1)], Return), block(vec![], End)],
                "unreachable",
            ),
        ] {
            let error = test_graph(blocks).unwrap_err();
            assert!(error.contains(reason), "{reason}: {error}")
        }
        assert!(test_graph(vec![block(vec![Bool(false), Int(1), Call(0)], Return)]).is_ok());
    }
    #[test]
    fn rejects_mismatched_join_and_loop_stack_shape() {
        use Exit::*;
        use Op::*;
        let err = test_graph(vec![
            block(vec![Bool(false)], If(1, 2)),
            block(vec![Bool(false)], Jump(3)),
            block(vec![Int(1)], Jump(3)),
            block(vec![], Jump(3)),
        ])
        .unwrap_err();
        assert!(err.contains("unequal stack"));
        let err =
            test_graph(vec![block(vec![], Jump(1)), block(vec![Int(1)], Jump(1))]).unwrap_err();
        assert!(err.contains("unequal stack"));
    }
    #[test]
    fn checks_definite_initialization_even_when_later_path_weakens_a_join() {
        use Exit::*;
        use Op::*;
        // FIFO reaches 3 via 1 before the longer path 2 -> 4 -> 3.
        // Revisiting 3 must invalidate its read when the latter path weakens it.
        let make = |late| {
            vec![
                block(vec![Bool(false)], If(1, 2)),
                block(vec![Int(1), Write(0)], Jump(3)),
                block(vec![], Jump(4)),
                block(vec![Read(0)], Return),
                block(late, Jump(3)),
            ]
        };
        assert!(test_graph(make(vec![]))
            .unwrap_err()
            .contains("uninitialized slot"));
        test_graph(make(vec![Int(1), Write(0)])).unwrap();
    }
    #[test]
    fn initialization_mask_preserves_adjacent_word_boundaries() {
        let sig = Signature {
            params: vec![Ty::Int; 64],
            ret: Ty::Int,
        };
        for (reads, error) in [
            (vec![Op::Read(63)], false),
            (vec![Op::Read(64)], true),
            (vec![Op::Int(1), Op::Write(64), Op::Read(64)], false),
            (vec![Op::Int(1), Op::Write(64), Op::Read(127)], true),
            (vec![Op::Int(1), Op::Write(127), Op::Read(127)], false),
        ] {
            let g = Graph {
                record_writes: RecordWrites::default(),
                locals: vec![Ty::Int; 128],
                blocks: vec![block(reads, Exit::Return)],
            };
            assert_eq!(
                verify(
                    &g,
                    &sig,
                    &[],
                    &RecordTable::default(),
                    Mode::Deterministic,
                    &mut VerifyBudget(MAX_VERIFY_WORK)
                )
                .is_err(),
                error
            );
        }
    }

    #[test]
    fn rejects_parameter_writes_at_the_ir_boundary() {
        let sig = Signature {
            params: vec![Ty::Int],
            ret: Ty::Int,
        };
        let graph = Graph {
            record_writes: RecordWrites::default(),
            locals: vec![Ty::Int],
            blocks: vec![block(
                vec![Op::Int(7), Op::Write(0), Op::Read(0)],
                Exit::Return,
            )],
        };
        assert_eq!(
            verify(
                &graph,
                &sig,
                &[],
                &RecordTable::default(),
                Mode::Deterministic,
                &mut VerifyBudget(MAX_VERIFY_WORK)
            )
            .unwrap_err()
            .diagnostic(),
            "cannot write parameter slot"
        );
    }

    #[test]
    fn rejects_unmetered_cycles_even_inside_a_metered_function() {
        assert!(test_graph(vec![
            block(vec![Op::Tick], Exit::Jump(1)),
            block(vec![], Exit::Jump(1)),
        ])
        .unwrap_err()
        .contains("unmetered control-flow cycle"));
        test_graph(vec![
            block(vec![], Exit::Jump(1)),
            block(vec![Op::Tick], Exit::Jump(1)),
        ])
        .unwrap();
    }
    #[test]
    fn short_circuit_has_a_real_diamond_with_rhs_call_on_one_side_only() {
        let p = super::super::parse::parse(
            "bool yes() {return true;} int main(){ if(false && yes()){return 1;} return 0;}",
        )
        .unwrap();
        let ids = p
            .functions
            .iter()
            .enumerate()
            .map(|(i, f)| (f.name.as_str(), i))
            .collect();
        let f = p.functions.iter().find(|f| f.name == "main").unwrap();
        let g = lower(f, &ids, &[], &RecordTable::default(), Mode::Deterministic).unwrap();
        let Exit::If(rhs, skip) = g.blocks[0].exit else {
            panic!("missing short-circuit edges")
        };
        assert!(matches!(g.blocks[rhs].ops.as_slice(), [Op::Call(_)]));
        assert!(matches!(g.blocks[skip].ops.as_slice(), [Op::Bool(false)]));
        assert!(
            matches!((g.blocks[rhs].exit,g.blocks[skip].exit),(Exit::Jump(a),Exit::Jump(b)) if a==b)
        );
        assert!(compile(&p).is_ok());
    }
}
