pub type ExprId = usize;
#[derive(Debug)]
pub enum Expr { Int(i64), Name(String), Neg(ExprId), Binary(u8, ExprId, ExprId), Call(String, Vec<ExprId>) }
#[derive(Debug)]
pub struct Node { pub expr: Expr, pub offset: usize }
#[derive(Debug)]
pub struct Local { pub name: String, pub value: ExprId, pub offset: usize }
#[derive(Debug)]
pub struct Program { pub nodes: Vec<Node>, pub locals: Vec<Local>, pub result: ExprId }
