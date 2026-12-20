use std::sync::Arc;

/// Zero-based half-open UTF-8 offsets in the original source.
#[derive(Clone, Copy, Debug, Default)]
pub(super) struct TextRange {
    pub start: u32,
    pub end: u32,
}

impl TextRange {
    pub fn from_offsets(start: usize, end: usize) -> Self {
        // The source parser bounds a file to 65536 bytes.
        Self {
            start: start as u32,
            end: end as u32,
        }
    }

    pub fn is_known(self) -> bool {
        self.start < self.end
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Type {
    /// Source-only local placeholder; erased after normal type checking.
    Auto(usize),
    Void,
    Never,
    CastError,
    StorageReadCap,
    LoopbackTcpCap,
    Int,
    UInt,
    Narrow(NarrowInt),
    Wide(WideInt),
    Uint256,
    Float,
    Float32,
    IntVec,
    IntMap,
    Vector(VectorElement),
    IntResult,
    BytesResult,
    OwnBytes,
    RefBytes,
    MutRefBytes,
    ScalarRef(ScalarPlace, bool),
    RecordRef(String, bool),
    Param(String),
    Bool,
    Char,
    Bytes,
    Text,
    Json,
    Named(String),
    Array(Box<Type>, usize),
    Tuple(Vec<Type>),
    Option(Box<Type>),
    Result(Box<Type>, Box<Type>),
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum WideInt { I128, U128 }

impl WideInt {
    pub(super) fn from_source(name: &str) -> Option<Self> {
        match name {
            "int128" => Some(Self::I128),
            "uint128" => Some(Self::U128),
            _ => None,
        }
    }

    pub(super) fn rust_type(self) -> &'static str {
        match self { Self::I128 => "i128", Self::U128 => "u128" }
    }

    pub(super) fn source_type(self) -> &'static str {
        match self { Self::I128 => "int128", Self::U128 => "uint128" }
    }

    pub(super) fn format_value(self, bits: u128) -> String {
        match self {
            Self::I128 if bits == (1 << 127) => "i128::MIN".into(),
            Self::I128 => format!("{}i128", i128::from_ne_bytes(bits.to_ne_bytes())),
            Self::U128 => format!("{bits}u128"),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum NarrowInt {
    I8, U8, I16, U16, I32, U32,
}

impl NarrowInt {
    pub(super) fn from_source(name: &str) -> Option<Self> {
        Some(match name {
            "int8" => Self::I8,
            "byte" | "uint8" => Self::U8,
            "int16" => Self::I16,
            "uint16" => Self::U16,
            "int32" => Self::I32,
            "uint32" => Self::U32,
            _ => return None,
        })
    }

    pub(super) fn rust_type(self) -> &'static str {
        match self {
            Self::I8 => "i8", Self::U8 => "u8", Self::I16 => "i16",
            Self::U16 => "u16", Self::I32 => "i32", Self::U32 => "u32",
        }
    }

    pub(super) fn source_type(self) -> &'static str {
        match self {
            Self::I8 => "int8", Self::U8 => "uint8", Self::I16 => "int16",
            Self::U16 => "uint16", Self::I32 => "int32", Self::U32 => "uint32",
        }
    }

    pub(super) fn unsigned(self) -> bool {
        matches!(self, Self::U8 | Self::U16 | Self::U32)
    }

    pub(super) fn admits(self, value: i64) -> bool {
        match self {
            Self::I8 => i8::try_from(value).is_ok(), Self::U8 => u8::try_from(value).is_ok(),
            Self::I16 => i16::try_from(value).is_ok(), Self::U16 => u16::try_from(value).is_ok(),
            Self::I32 => i32::try_from(value).is_ok(), Self::U32 => u32::try_from(value).is_ok(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VectorElement {
    Int,
    UInt,
    Float,
    Float32,
    Narrow(NarrowInt),
    Bool,
    Char,
}

impl VectorElement {
    pub(super) fn value_type(self) -> Type {
        match self {
            Self::Int => Type::Int,
            Self::UInt => Type::UInt,
            Self::Float => Type::Float,
            Self::Float32 => Type::Float32,
            Self::Narrow(kind) => Type::Narrow(kind),
            Self::Bool => Type::Bool,
            Self::Char => Type::Char,
        }
    }

    pub(super) fn rust_type(self) -> &'static str {
        match self {
            Self::Int => "i64",
            Self::UInt => "u64",
            Self::Float => "f64",
            Self::Float32 => "f32",
            Self::Narrow(kind) => kind.rust_type(),
            Self::Bool => "bool",
            Self::Char => "char",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VectorOp {
    Len,
    Get,
    Push,
    Set,
    Truncate,
}

impl VectorOp {
    pub(super) fn name(self) -> &'static str {
        match self {
            Self::Len => "vector_len",
            Self::Get => "vector_get",
            Self::Push => "vector_push",
            Self::Set => "vector_set",
            Self::Truncate => "vector_truncate",
        }
    }

    pub(super) fn arity(self) -> usize {
        match self {
            Self::Len => 1,
            Self::Get | Self::Push | Self::Truncate => 2,
            Self::Set => 3,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum ScalarPlace {
    Int,
    Bool,
    UInt,
    Char,
    Float,
    Float32,
    Narrow(NarrowInt),
    Wide(WideInt),
    Uint256,
}
impl ScalarPlace {
    pub(super) const ALL: [Self; 15] = [
        Self::Int, Self::Bool, Self::UInt, Self::Char, Self::Float,
        Self::Float32, Self::Narrow(NarrowInt::I8), Self::Narrow(NarrowInt::U8),
        Self::Narrow(NarrowInt::I16), Self::Narrow(NarrowInt::U16),
        Self::Narrow(NarrowInt::I32), Self::Narrow(NarrowInt::U32),
        Self::Wide(WideInt::I128), Self::Wide(WideInt::U128), Self::Uint256,
    ];

    pub(super) fn from_canonical_source(name: &str) -> Option<Self> {
        Self::from_source(name).filter(|kind| kind.source_type() == name)
    }

    pub fn from_type(ty: &Type) -> Option<Self> {
        match ty {
            Type::Int => Some(Self::Int),
            Type::Bool => Some(Self::Bool),
            Type::UInt => Some(Self::UInt),
            Type::Char => Some(Self::Char),
            Type::Float => Some(Self::Float),
            Type::Float32 => Some(Self::Float32),
            Type::Narrow(kind) => Some(Self::Narrow(*kind)),
            Type::Wide(kind) => Some(Self::Wide(*kind)),
            Type::Uint256 => Some(Self::Uint256),
            _ => None,
        }
    }

    pub(super) fn trait_receiver(ty: &Type) -> Option<Self> {
        Self::from_type(ty).filter(|place| matches!(place, Self::Int | Self::Bool))
    }

    pub(super) fn from_source(name: &str) -> Option<Self> {
        Some(match name {
            "int" | "int64" => Self::Int,
            "bool" => Self::Bool,
            "uint" | "uint64" => Self::UInt,
            "char" => Self::Char,
            "float64" => Self::Float,
            "float32" => Self::Float32,
            "uint256" => Self::Uint256,
            name => match NarrowInt::from_source(name) {
                Some(kind) => Self::Narrow(kind),
                None => Self::Wide(WideInt::from_source(name)?),
            },
        })
    }

    pub(super) fn source_type(self) -> &'static str {
        match self {
            Self::Int => "int",
            Self::Bool => "bool",
            Self::UInt => "uint64",
            Self::Char => "char",
            Self::Float => "float64",
            Self::Float32 => "float32",
            Self::Narrow(kind) => kind.source_type(),
            Self::Wide(kind) => kind.source_type(),
            Self::Uint256 => "uint256",
        }
    }

    pub fn value_type(self) -> Type {
        match self {
            Self::Int => Type::Int,
            Self::Bool => Type::Bool,
            Self::UInt => Type::UInt,
            Self::Char => Type::Char,
            Self::Float => Type::Float,
            Self::Float32 => Type::Float32,
            Self::Narrow(kind) => Type::Narrow(kind),
            Self::Wide(kind) => Type::Wide(kind),
            Self::Uint256 => Type::Uint256,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Referent {
    Bytes,
    Scalar(ScalarPlace),
}

pub const MAX_STANDARD_TYPE_DEPTH: usize = 16;
pub const MAX_TUPLE_ITEMS: usize = 8;
pub const MAX_TUPLE_CELLS: usize = 64;
type StandardCases<'a> = (&'static str, [(&'static str, &'a [Type]); 2]);

#[derive(Clone, Copy)]
pub(super) struct ClosedValueLayout {
    pub cells: usize,
    pub owns_bytes: bool,
}

impl Type {
    pub(super) fn integer(&self) -> bool {
        matches!(self, Self::Int | Self::UInt | Self::Narrow(_) | Self::Wide(_) | Self::Uint256)
    }

    pub(super) fn unsigned_integer(&self) -> bool {
        matches!(self, Self::UInt | Self::Wide(WideInt::U128) | Self::Uint256) || matches!(self, Self::Narrow(tag) if tag.unsigned())
    }

    pub(super) fn admits_cast_from(&self, source: &Self) -> bool {
        if self.integer() && source.integer() {
            return true;
        }
        matches!(
            (self, source),
            (Self::Int, Self::Int | Self::UInt | Self::Float | Self::Float32 | Self::Char | Self::Bool)
                | (
                    Self::UInt | Self::Narrow(_) | Self::Wide(_) | Self::Uint256,
                    Self::Float | Self::Float32,
                )
                | (
                    Self::Float | Self::Float32,
                    Self::Int | Self::UInt | Self::Narrow(_) | Self::Wide(_) | Self::Uint256
                        | Self::Float | Self::Float32,
                )
                | (Self::Char, Self::Int | Self::Char)
                | (Self::Bool, Self::Int | Self::Bool)
        )
    }

    pub(super) fn is_affine_byte_wrapper(&self) -> bool {
        matches!(self, Self::Option(_) | Self::Result(..))
            && self
                .closed_value_layout(0)
                .is_some_and(|layout| layout.owns_bytes)
    }

    pub(super) fn is_copy_atom(&self) -> bool {
        matches!(
            self,
            Self::Int
                | Self::UInt
                | Self::Narrow(_)
                | Self::Wide(_)
                | Self::Uint256
                | Self::Float
                | Self::Float32
                | Self::Bool
                | Self::Char
                | Self::CastError
                | Self::StorageReadCap
                | Self::LoopbackTcpCap
                | Self::Bytes
                | Self::Text
                | Self::Json
                | Self::IntVec
                | Self::IntMap
                | Self::Vector(_)
                | Self::IntResult
                | Self::BytesResult
        )
    }

    /// Bounded metadata for the closed value family. Nominal, reference
    /// and array leaves are deliberately excluded instead of recursing into
    /// a type declaration or allowing ownership via a generic placeholder.
    pub(super) fn closed_value_layout(&self, depth: usize) -> Option<ClosedValueLayout> {
        let (cells, owns_bytes) = match self {
            t if t.is_copy_atom() => (1, false),
            Self::OwnBytes => (1, true),
            Self::Tuple(items) if depth < MAX_STANDARD_TYPE_DEPTH
                && (1..=MAX_TUPLE_ITEMS).contains(&items.len()) =>
            {
                let mut cells = 0;
                for item in items {
                    let child = item.closed_value_layout(depth + 1)?;
                    if child.owns_bytes {
                        return None;
                    }
                    cells += child.cells;
                    if cells > MAX_TUPLE_CELLS {
                        return None;
                    }
                }
                (cells, false)
            }
            Self::Option(item) if depth < MAX_STANDARD_TYPE_DEPTH => {
                let item = item.closed_value_layout(depth + 1)?;
                (1 + item.cells, item.owns_bytes)
            }
            Self::Result(ok, err) if depth < MAX_STANDARD_TYPE_DEPTH => {
                let ok = ok.closed_value_layout(depth + 1)?;
                let err = err.closed_value_layout(depth + 1)?;
                (1 + ok.cells.max(err.cells), ok.owns_bytes || err.owns_bytes)
            }
            _ => return None,
        };
        Some(ClosedValueLayout { cells, owns_bytes })
    }

    pub(super) fn aggregate_copy_cells(&self, depth: usize) -> Option<usize> {
        let layout = self.closed_value_layout(depth)?;
        (!layout.owns_bytes).then_some(layout.cells)
    }

    pub fn reference(&self) -> Option<(Referent, bool)> {
        match self {
            Self::RefBytes => Some((Referent::Bytes, false)),
            Self::MutRefBytes => Some((Referent::Bytes, true)),
            Self::ScalarRef(scalar, exclusive) => Some((Referent::Scalar(*scalar), *exclusive)),
            _ => None,
        }
    }

    pub(super) fn exclusive_loan(&self) -> bool {
        matches!(self, Self::RecordRef(_, true))
            || self.reference().is_some_and(|(_, exclusive)| exclusive)
    }

    pub fn reference_to(target: Referent, exclusive: bool) -> Self {
        match (target, exclusive) {
            (Referent::Bytes, false) => Self::RefBytes,
            (Referent::Bytes, true) => Self::MutRefBytes,
            (Referent::Scalar(scalar), exclusive) => Self::ScalarRef(scalar, exclusive),
        }
    }

    /// Built-in tag schema at this exact concrete instantiation.
    pub fn standard_cases(&self) -> Option<StandardCases<'_>> {
        use std::slice::from_ref;
        match self {
            Self::Option(item) => {
                Some(("Option", [("None", &[]), ("Some", from_ref(item.as_ref()))]))
            }
            Self::Result(ok, err) => Some((
                "Result",
                [
                    ("Ok", from_ref(ok.as_ref())),
                    ("Err", from_ref(err.as_ref())),
                ],
            )),
            _ => None,
        }
    }
}

#[derive(Debug, Clone)]
pub struct Program {
    pub(super) record_templates: Vec<String>,
    pub(super) enum_templates: Vec<String>,
    pub traits: Vec<String>,
    pub trait_parents: Vec<(String, String)>,
    pub static_methods: Vec<StaticSignature>,
    pub associated_types: Vec<AssociatedType>,
    pub impls: Vec<TraitImpl>,
    pub structs: Vec<StructDef>,
    pub enums: Vec<EnumDef>,
    pub functions: Vec<Function>,
}
#[derive(Debug, Clone)]
pub struct TraitImpl {
    pub trait_name: String,
    pub ty: Type,
    pub methods: Vec<String>,
    pub associated_types: Vec<(String, Type)>,
}
#[derive(Debug, Clone)]
pub struct StructDef {
    pub name: String,
    pub type_params: Vec<String>,
    pub(super) has_concrete_projections: bool,
    pub fields: Vec<(Type, String)>,
}
#[derive(Debug, Clone)]
pub struct EnumDef {
    pub name: String,
    pub type_params: Vec<String>,
    pub(super) has_concrete_projections: bool,
    pub variants: Vec<(String, Vec<Type>)>,
}
pub const MAX_DIRECT_TRAIT_OBLIGATIONS: usize = 8;
pub const MAX_RECORD_DEPTH: usize = 8;
pub const MAX_RECORD_FIELDS: usize = 32;
pub const MAX_RECORD_CELLS: usize = 256;
pub const MAX_VARIANTS: usize = 32;
pub const MAX_ENUM_CELLS: usize = 256;
pub const MAX_PAYLOADS: usize = 8;

#[derive(Debug, Clone)]
pub struct MatchArm {
    pub enum_name: String,
    pub variant: String,
    pub bindings: Vec<String>,
    pub body: Vec<Stmt>,
}

impl MatchArm {
    pub(super) fn wildcard(&self) -> bool {
        self.enum_name.is_empty()
    }

    pub(super) fn named_bindings(&self) -> impl Iterator<Item = &str> {
        self.bindings.iter().map(String::as_str).filter(|&name| name != "_")
    }
}

#[derive(Debug, Clone)]
pub struct Function {
    pub pure: bool,
    pub name: String,
    pub type_params: Vec<String>,
    pub type_bounds: Vec<(String, String)>,
    pub bound_equalities: Vec<BoundEquality>,
    /// Parser hint for the linked concrete-projection normalizer.
    pub(super) has_concrete_projections: bool,
    pub params: Vec<(Type, String)>,
    pub ret: Type,
    pub return_borrow: Option<String>,
    pub source_file: Option<Arc<str>>,
    pub body: Vec<Stmt>,
}
#[derive(Debug, Clone)]
pub struct BoundEquality {
    pub parameter: String,
    pub trait_name: String,
    pub member: String,
    pub ty: Type,
}
pub const MAX_ASSOC_EQUALITIES: usize = 8;

impl Function {
    pub fn return_borrow_parameter(&self) -> Option<usize> {
        let origin = self.return_borrow.as_deref()?;
        let root = origin.split_once('.').map_or(origin, |(root, _)| root);
        self.params.iter().position(|(_, name)| name == root)
    }

    pub fn return_borrow_projection(&self) -> Option<&str> {
        self.return_borrow
            .as_deref()?
            .split_once('.')
            .map(|(_, path)| path)
    }
}
#[derive(Debug, Clone)]
pub enum Stmt {
    Let {
        mutable: bool,
        ty: Type,
        name: String,
        value: Expr,
        initializer_range: TextRange,
        binding_range: TextRange,
    },
    /// A named mutable OwnBytes local whose first value is assigned later.
    UninitOwner {
        name: String,
        binding_range: TextRange,
    },
    Assign {
        name: String,
        range: TextRange,
        op: AssignOp,
        value: Expr,
    },
    AssignField {
        root: String,
        path: Vec<String>,
        range: TextRange,
        op: AssignOp,
        value: Expr,
    },
    AssignDeref {
        name: String,
        range: TextRange,
        value: Expr,
    },
    AssignIndex {
        name: String,
        path: Vec<String>,
        range: TextRange,
        index: Expr,
        op: AssignOp,
        value: Expr,
    },
    Return(Expr, TextRange),
    Drop(Expr),
    CallStatement(Expr),
    If {
        cond: Expr,
        cond_range: TextRange,
        yes: Vec<Stmt>,
        no: Vec<Stmt>,
    },
    Match {
        value: Expr,
        arms: Vec<MatchArm>,
    },
    While {
        cond: Expr,
        cond_range: TextRange,
        body: Vec<Stmt>,
    },
    Loop(Vec<Stmt>),
    Block(Vec<Stmt>),
    Break,
    Continue,
}
/// A break only targets this loop if it is not inside a nested loop.
/// Conservative on infeasible branches; type checking still visits them.
pub(super) fn break_targets_current_loop(body: &[Stmt]) -> bool {
    body.iter().any(|statement| match statement {
        Stmt::Break => true,
        Stmt::Block(nested) => break_targets_current_loop(nested),
        Stmt::If { yes, no, .. } => {
            break_targets_current_loop(yes) || break_targets_current_loop(no)
        }
        Stmt::Match { arms, .. } => arms.iter().any(|arm| break_targets_current_loop(&arm.body)),
        Stmt::While { .. } | Stmt::Loop(_) => false,
        _ => false,
    })
}

#[derive(Debug, Clone)]
pub enum Expr {
    Unit,
    Int(i64),
    UInt(u64),
    Narrow(NarrowInt, i64),
    Wide(WideInt, u128),
    Uint256(u128, u128),
    Float(f64),
    Float32(f32),
    Bool(bool),
    Char(char),
    Text(String),
    Name(String, TextRange),
    Move(String, TextRange),
    MoveField {
        root: String,
        path: Vec<String>,
        range: TextRange,
    },
    Borrow(String, TextRange),
    BorrowMut(String, TextRange),
    BorrowField {
        root: String,
        path: Vec<String>,
        exclusive: bool,
        range: TextRange,
    },
    Deref(String, TextRange),
    Unary(Unary, Box<Expr>),
    CodePoint(Box<Expr>),
    Cast(Type, Box<Expr>),
    CastError,
    Try(Box<Expr>),
    Binary(Binary, Box<Expr>, Box<Expr>),
    Call(String, Vec<Expr>, TextRange),
    Record(String, Vec<(String, Expr)>),
    Variant(String, String, Vec<Expr>),
    StdVariant(Type, String, Vec<Expr>),
    Field(Box<Expr>, String, TextRange),
    Array(Vec<Expr>),
    Tuple(Vec<Expr>),
    TupleIndex(Box<Expr>, usize),
    Index(Box<Expr>, Box<Expr>),
    ArrayGet(Box<Expr>, Box<Expr>),
    ArrayLen(Box<Expr>),
    VectorNew(VectorElement),
    VectorOp(VectorOp, Vec<Expr>),
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Unary {
    Neg,
    Not,
    BitNot,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Binary {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    Shl,
    Shr,
    BitAnd,
    BitXor,
    BitOr,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    And,
    Or,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AssignOp {
    Set,
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    BitAnd,
    BitXor,
    BitOr,
    Shl,
    Shr,
}

impl AssignOp {
    pub(super) fn integer_only(self) -> bool {
        matches!(
            self,
            Self::BitAnd | Self::BitXor | Self::BitOr | Self::Shl | Self::Shr
        )
    }
}

/// An associated type belongs to a trait, not to the ambient type namespace.
#[derive(Debug, Clone)]
pub struct AssociatedType {
    pub trait_name: String,
    pub name: String,
}

/// Trait-local signature types disappear when a concrete impl is resolved.
#[derive(Debug, Clone)]
pub enum StaticType {
    Concrete(Type),
    SelfType,
    SelfRef(bool),
    Associated(String),
}

/// Scalar method interfaces. Implementations lower to ordinary functions.
#[derive(Debug, Clone)]
pub struct StaticSignature {
    pub pure: bool,
    pub trait_name: String,
    pub method: String,
    pub ret: StaticType,
    pub params: Vec<(StaticType, String)>,
    pub default_body: Option<Vec<Stmt>>,
    pub source_file: Option<Arc<str>>,
}

pub fn scalar_tag(ty: &Type) -> Option<&'static str> {
    ScalarPlace::from_type(ty).map(ScalarPlace::source_type)
}

/// Separators are not valid DUR identifier characters; components are identifiers.
pub fn method_symbol(tr: &str, ty: &Type, method: &str) -> Option<String> {
    Some(format!("@{tr}::{}::{method}", scalar_tag(ty)?))
}

/// Internal spelling used for receiver-inferred calls. The ordinary scoped
/// resolver still resolves the owner, just as on explicit static calls.
pub(super) fn inferred_method(name: &str) -> Option<(&str, &str)> {
    name.strip_prefix('@')?.split_once("::auto::")
}
