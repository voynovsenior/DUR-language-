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
    Int,
    Float,
    IntVec,
    IntResult,
    BytesResult,
    OwnBytes,
    RefBytes,
    MutRefBytes,
    ScalarRef(ScalarPlace, bool),
    Param(String),
    Bool,
    Bytes,
    Text,
    Json,
    Named(String),
    Array(Box<Type>, usize),
    Option(Box<Type>),
    Result(Box<Type>, Box<Type>),
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScalarPlace {
    Int,
    Bool,
}
impl ScalarPlace {
    pub fn from_type(ty: &Type) -> Option<Self> {
        match ty {
            Type::Int => Some(Self::Int),
            Type::Bool => Some(Self::Bool),
            _ => None,
        }
    }

    pub fn value_type(self) -> Type {
        match self {
            Self::Int => Type::Int,
            Self::Bool => Type::Bool,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Referent {
    Bytes,
    Scalar(ScalarPlace),
}

pub const MAX_STANDARD_TYPE_DEPTH: usize = 16;
type StandardCases<'a> = (&'static str, [(&'static str, &'a [Type]); 2]);

impl Type {
    pub(super) fn is_affine_byte_wrapper(&self) -> bool {
        match self {
            Self::Option(item) => **item == Self::OwnBytes,
            Self::Result(ok, err) => {
                matches!(
                    (ok.as_ref(), err.as_ref()),
                    (Self::OwnBytes, Self::OwnBytes)
                ) || (**ok == Self::OwnBytes && err.is_copy_atom())
                    || (**err == Self::OwnBytes && ok.is_copy_atom())
            }
            _ => false,
        }
    }

    pub(super) fn is_copy_atom(&self) -> bool {
        matches!(
            self,
            Self::Int
                | Self::Float
                | Self::Bool
                | Self::Bytes
                | Self::Text
                | Self::Json
                | Self::IntVec
                | Self::IntResult
                | Self::BytesResult
        )
    }

    /// The closed Copy layout shared by aggregate fields and payloads.
    /// No nominal leaf, explicit owner, or reference can enter this shape.
    pub(super) fn aggregate_copy_cells(&self, depth: usize) -> Option<usize> {
        match self {
            t if t.is_copy_atom() => Some(1),
            Self::Option(item) if depth < MAX_STANDARD_TYPE_DEPTH => {
                Some(1 + item.aggregate_copy_cells(depth + 1)?)
            }
            Self::Result(ok, err) if depth < MAX_STANDARD_TYPE_DEPTH => Some(
                1 + ok
                    .aggregate_copy_cells(depth + 1)?
                    .max(err.aggregate_copy_cells(depth + 1)?),
            ),
            _ => None,
        }
    }

    pub fn reference(&self) -> Option<(Referent, bool)> {
        match self {
            Self::RefBytes => Some((Referent::Bytes, false)),
            Self::MutRefBytes => Some((Referent::Bytes, true)),
            Self::ScalarRef(scalar, exclusive) => Some((Referent::Scalar(*scalar), *exclusive)),
            _ => None,
        }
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

#[derive(Debug)]
pub struct Program {
    pub traits: Vec<String>,
    pub trait_parents: Vec<(String, String)>,
    pub static_methods: Vec<StaticSignature>,
    pub associated_types: Vec<AssociatedType>,
    pub impls: Vec<TraitImpl>,
    pub structs: Vec<StructDef>,
    pub enums: Vec<EnumDef>,
    pub functions: Vec<Function>,
}
#[derive(Debug)]
pub struct TraitImpl {
    pub trait_name: String,
    pub ty: Type,
    pub methods: Vec<String>,
    pub associated_types: Vec<(String, Type)>,
}
#[derive(Debug)]
pub struct StructDef {
    pub name: String,
    pub type_params: Vec<String>,
    pub fields: Vec<(Type, String)>,
}
#[derive(Debug)]
pub struct EnumDef {
    pub name: String,
    pub type_params: Vec<String>,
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

#[derive(Debug)]
pub struct Function {
    pub pure: bool,
    pub name: String,
    pub type_params: Vec<String>,
    pub type_bounds: Vec<(String, String)>,
    pub params: Vec<(Type, String)>,
    pub ret: Type,
    pub return_borrow: Option<String>,
    pub source_file: Option<Arc<str>>,
    pub body: Vec<Stmt>,
}
impl Function {
    pub fn return_borrow_parameter(&self) -> Option<usize> {
        let origin = self.return_borrow.as_ref()?;
        self.params.iter().position(|(_, name)| name == origin)
    }
}
#[derive(Debug, Clone)]
pub enum Stmt {
    Let {
        mutable: bool,
        ty: Type,
        name: String,
        value: Expr,
    },
    /// A named mutable OwnBytes local whose first value is assigned later.
    UninitOwner {
        name: String,
    },
    Assign {
        name: String,
        range: TextRange,
        op: AssignOp,
        value: Expr,
    },
    AssignOwnerField {
        root: String,
        path: Vec<String>,
        range: TextRange,
        value: Expr,
    },
    AssignDeref {
        name: String,
        range: TextRange,
        value: Expr,
    },
    AssignIndex {
        name: String,
        index: Expr,
        op: AssignOp,
        value: Expr,
    },
    Return(Expr),
    If {
        cond: Expr,
        yes: Vec<Stmt>,
        no: Vec<Stmt>,
    },
    Match {
        value: Expr,
        arms: Vec<MatchArm>,
    },
    While {
        cond: Expr,
        body: Vec<Stmt>,
    },
    Block(Vec<Stmt>),
    Break,
    Continue,
}
#[derive(Debug, Clone)]
pub enum Expr {
    Int(i64),
    Float(f64),
    Bool(bool),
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
    Try(Box<Expr>),
    Binary(Binary, Box<Expr>, Box<Expr>),
    Call(String, Vec<Expr>),
    Record(String, Vec<(String, Expr)>),
    Variant(String, String, Vec<Expr>),
    StdVariant(Type, String, Vec<Expr>),
    Field(Box<Expr>, String, TextRange),
    Array(Vec<Expr>),
    Index(Box<Expr>, Box<Expr>),
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Unary {
    Neg,
    Not,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Binary {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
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
}

/// An associated type belongs to a trait, not to the ambient type namespace.
#[derive(Debug)]
pub struct AssociatedType {
    pub trait_name: String,
    pub name: String,
}

/// Trait-local signature types disappear when a concrete impl is resolved.
#[derive(Debug)]
pub enum StaticType {
    Concrete(Type),
    SelfType,
    Associated(String),
}

/// Scalar method interfaces. Implementations lower to ordinary functions.
#[derive(Debug)]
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
    match ty {
        Type::Int => Some("int"),
        Type::Float => Some("float64"),
        Type::Bool => Some("bool"),
        _ => None,
    }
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
