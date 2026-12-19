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
    Param(String),
    Bool,
    Bytes,
    Text,
    Json,
    Named(String),
    Array(Box<Type>, usize),
}
#[derive(Debug)]
pub struct Program {
    pub traits: Vec<String>,
    pub static_methods: Vec<StaticSignature>,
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
}
#[derive(Debug)]
pub struct StructDef {
    pub name: String,
    pub fields: Vec<(Type, String)>,
}
#[derive(Debug)]
pub struct EnumDef {
    pub name: String,
    pub variants: Vec<(String, Vec<Type>)>,
}
pub const MAX_VARIANTS: usize = 32;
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
    pub name: String,
    pub type_params: Vec<String>,
    pub type_bounds: Vec<(String, String)>,
    pub params: Vec<(Type, String)>,
    pub ret: Type,
    pub body: Vec<Stmt>,
}
#[derive(Debug, Clone)]
pub enum Stmt {
    Let {
        mutable: bool,
        ty: Type,
        name: String,
        value: Expr,
    },
    Assign {
        name: String,
        op: AssignOp,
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
    Name(String),
    Move(String),
    Borrow(String),
    BorrowMut(String),
    Unary(Unary, Box<Expr>),
    Binary(Binary, Box<Expr>, Box<Expr>),
    Call(String, Vec<Expr>),
    Record(String, Vec<(String, Expr)>),
    Variant(String, String, Vec<Expr>),
    Field(Box<Expr>, String),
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

/// 2.1.4-dev: scalar method interfaces. Implementations lower to ordinary functions.
#[derive(Debug)]
pub struct StaticSignature {
    pub trait_name: String,
    pub method: String,
    pub ret: Type,
    pub params: Vec<(Type, String)>,
    pub default_body: Option<Vec<Stmt>>,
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
