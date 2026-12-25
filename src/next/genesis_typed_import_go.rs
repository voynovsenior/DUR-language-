//! Strict source-only Go Bool/signed-i64 fragment; a nullary int64 main is a
//! fragment entry, not a valid native entry signature. No input is executed.
//! The admitted lexer implements Go semicolon insertion for its token set;
//! comments/directives and all other Go forms are intentionally excluded.
//! Dynamic signed arithmetic is refused because Go wraps where IR8 traps.
//! Each arithmetic intermediate must be statically known and representable.
//! Explicitly typed locals may carry known i64 witnesses, updated on root
//! writes and erased when unknown; only actually assigned locals become DUR
//! mutable slots, preserving previous immutable translations. The
//! translated expression still evaluates every original local and operation.
//! Bounded nonterminal root if/else writes use independent incoming
//! witnesses and retain only equal known i64 values in the continuation.
//! Bounded canonical for headers use explicit int64 signed literal bounds
//! and a fresh scoped induction. Each selected iteration has its own exact
//! witness; unsafe wrapping arithmetic is refused before DUR lowering.
//! Division/remainder must also match IR8 signed trap boundaries; shifts
//! require a known count in 0..63 and exact representable left result.
use super::genesis_typed::{self, ScalarType};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 8192;
const MAX_DEPTH: usize = 32;
const MAX_RENDERED_DEPTH: usize = 48;
type R<T> = Result<T, String>;

const KEYWORDS: &[&str] = &[
    "break",
    "default",
    "func",
    "interface",
    "select",
    "case",
    "defer",
    "go",
    "map",
    "struct",
    "chan",
    "else",
    "goto",
    "package",
    "switch",
    "const",
    "fallthrough",
    "if",
    "range",
    "type",
    "continue",
    "for",
    "import",
    "return",
    "var",
];
const PREDECLARED: &[&str] = &[
    "_",
    "main",
    "init",
    "any",
    "bool",
    "byte",
    "comparable",
    "complex64",
    "complex128",
    "error",
    "float32",
    "float64",
    "int",
    "int8",
    "int16",
    "int32",
    "int64",
    "rune",
    "string",
    "uint",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "uintptr",
    "true",
    "false",
    "iota",
    "nil",
    "append",
    "cap",
    "clear",
    "close",
    "complex",
    "copy",
    "delete",
    "imag",
    "len",
    "make",
    "max",
    "min",
    "new",
    "panic",
    "print",
    "println",
    "real",
    "recover",
];

#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}

fn ident_start(byte: u8) -> bool {
    byte.is_ascii_alphabetic() || byte == b'_'
}

fn word(byte: u8) -> bool {
    ident_start(byte) || byte.is_ascii_digit()
}

fn name_ok(name: &str) -> bool {
    name.len() <= 128
        && name.as_bytes().first().is_some_and(|&b| ident_start(b))
        && name.bytes().all(word)
        && !KEYWORDS.contains(&name)
        && !PREDECLARED.contains(&name)
}

fn inserts_semicolon(text: &str) -> bool {
    matches!(
        text,
        ")" | "}" | "++" | "return" | "break" | "continue" | "fallthrough"
    ) || (text.as_bytes().first().is_some_and(|&b| word(b)) && !KEYWORDS.contains(&text))
}

fn push<'a>(tokens: &mut Vec<Token<'a>>, text: &'a str, offset: usize) -> R<()> {
    if tokens.len() == MAX_TOKENS {
        return Err("Typed Go import: token limit exceeded".into());
    }
    tokens.push(Token { text, offset });
    Ok(())
}

fn line_end(tokens: &mut Vec<Token<'_>>, offset: usize) -> R<()> {
    if tokens.last().is_some_and(|t| inserts_semicolon(t.text)) {
        push(tokens, ";", offset)?;
    }
    Ok(())
}

fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > MAX_SOURCE || !source.is_ascii() {
        return Err("Typed Go import: source must be ASCII and <= 65536 bytes".into());
    }
    let bytes = source.as_bytes();
    let mut at = 0;
    let mut tokens = Vec::new();
    while at < bytes.len() {
        let start = at;
        match bytes[at] {
            b' ' | b'\t' => {
                at += 1;
                continue;
            }
            b'\n' => {
                line_end(&mut tokens, at)?;
                at += 1;
                continue;
            }
            b'\r' if bytes.get(at + 1) == Some(&b'\n') => {
                line_end(&mut tokens, at)?;
                at += 2;
                continue;
            }
            b if word(b) => {
                at += 1;
                while at < bytes.len() && word(bytes[at]) {
                    at += 1;
                }
            }
            _ if matches!(bytes.get(at..at + 2), Some(b"--" | b"//" | b"/*")) => {
                return Err(format!(
                    "Typed Go import at byte {start}: decrement/comments unsupported"
                ));
            }
            _ if matches!(bytes.get(at..at + 3), Some(b"<<=" | b">>=" | b"&^=")) => {
                at += 3;
            }
            _ if matches!(
                bytes.get(at..at + 2),
                Some(
                    b":="
                        | b"++"
                        | b"=="
                        | b"!="
                        | b"&&"
                        | b"||"
                        | b"<="
                        | b">="
                        | b"&^"
                        | b"<<"
                        | b">>"
                        | b"+="
                        | b"-="
                        | b"*="
                        | b"/="
                        | b"%="
                        | b"&="
                        | b"|="
                        | b"^="
                )
            ) =>
            {
                at += 2;
            }
            b if b"(){};,=!-+*&|^<>/%".contains(&b) => {
                at += 1;
            }
            _ => {
                return Err(format!(
                    "Typed Go import at byte {start}: unsupported token"
                ));
            }
        }
        push(&mut tokens, &source[start..at], start)?;
    }
    line_end(&mut tokens, source.len())?;
    tokens.push(Token {
        text: "",
        offset: source.len(),
    });
    Ok(tokens)
}

#[derive(Clone)]
struct Signature {
    params: Vec<ScalarType>,
    ret: ScalarType,
}
struct ValueExpr {
    text: String,
    ty: ScalarType,
    lazy: bool,
    known: Option<i64>,
    // True only for Go untyped integer constant expressions, not known
    // runtime values. This distinction matters for nonconstant shifts.
    constant: bool,
}
impl ValueExpr {
    fn simple(text: impl Into<String>, ty: ScalarType) -> Self {
        Self {
            text: text.into(),
            ty,
            lazy: false,
            known: None,
            constant: false,
        }
    }
    fn literal(n: i64) -> Self {
        Self {
            text: n.to_string(),
            ty: ScalarType::Int,
            lazy: false,
            known: Some(n),
            constant: true,
        }
    }
}
fn type_name(ty: ScalarType) -> &'static str {
    match ty {
        ScalarType::Bool => "bool",
        ScalarType::Int => "int",
    }
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    at: usize,
    funcs: BTreeMap<&'a str, Signature>,
    scope: BTreeMap<&'a str, ScalarType>,
    known_locals: BTreeMap<&'a str, i64>,
    local_names: BTreeSet<&'a str>,
    used: BTreeSet<&'a str>,
    all_names: BTreeSet<&'a str>,
    main: bool,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.at].text
    }
    fn error(&self, msg: &str) -> String {
        format!(
            "Typed Go import at byte {}: {msg}",
            self.tokens[self.at].offset
        )
    }
    fn eat(&mut self, text: &str) -> bool {
        if self.peek() == text {
            self.at += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, text: &str) -> R<()> {
        if self.eat(text) {
            Ok(())
        } else {
            Err(self.error(&format!("expected {text:?}")))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        let text = self.peek();
        if !name_ok(text) {
            return Err(self.error("expected a safe ordinary Go identifier"));
        }
        self.at += 1;
        Ok(text)
    }
    fn depth(&self, depth: usize) -> R<()> {
        if depth >= MAX_DEPTH {
            Err(self.error("expression nesting limit exceeded"))
        } else {
            Ok(())
        }
    }
    fn ty(&mut self) -> R<ScalarType> {
        if self.eat("bool") {
            Ok(ScalarType::Bool)
        } else if self.eat("int64") {
            Ok(ScalarType::Int)
        } else {
            Err(self.error("expected exact bool or int64"))
        }
    }
    fn expect_type(&self, value: &ValueExpr, ty: ScalarType) -> R<()> {
        if value.ty == ty {
            Ok(())
        } else {
            Err(self.error("explicit scalar type mismatch; no Go truthiness/coercion"))
        }
    }
    fn decimal(&mut self, neg: bool) -> R<ValueExpr> {
        let digits = self.peek();
        if digits.is_empty()
            || digits.len() > 19
            || !digits.bytes().all(|b| b.is_ascii_digit())
            || (digits.len() > 1 && digits.starts_with('0'))
        {
            return Err(self.error("expected canonical signed decimal i64 literal"));
        }
        let value: i64 = format!("{}{digits}", if neg { "-" } else { "" })
            .parse()
            .map_err(|_| self.error("literal outside i64 range"))?;
        self.at += 1;
        Ok(ValueExpr::literal(value))
    }
    fn binary_int(&self, lhs: ValueExpr, op: &str, rhs: ValueExpr) -> R<ValueExpr> {
        self.expect_type(&lhs, ScalarType::Int)?;
        self.expect_type(&rhs, ScalarType::Int)?;
        let constant = lhs.constant && rhs.constant;
        let known = match op {
            "+" | "-" | "*" => {
                let a = lhs
                    .known
                    .ok_or_else(|| self.error("dynamic Go signed arithmetic refused"))?;
                let b = rhs
                    .known
                    .ok_or_else(|| self.error("dynamic Go signed arithmetic refused"))?;
                Some(
                    match op {
                        "+" => a.checked_add(b),
                        "-" => a.checked_sub(b),
                        _ => a.checked_mul(b),
                    }
                    .ok_or_else(|| self.error("Go literal arithmetic exceeds i64"))?,
                )
            }
            "/" | "%" => {
                let a = lhs
                    .known
                    .ok_or_else(|| self.error("dynamic Go signed division/remainder refused"))?;
                let b = rhs
                    .known
                    .ok_or_else(|| self.error("dynamic Go signed division/remainder refused"))?;
                if b == 0 {
                    return Err(self.error("Go literal division/remainder by zero"));
                }
                // Go signed runtime MIN/-1 wraps (and remainder is zero),
                // whereas typed IR8 traps for both operations. Do not assign
                // IR8 semantics silently, even when the foreign expression
                // would be a successfully evaluated untyped constant.
                if a == i64::MIN && b == -1 {
                    return Err(self.error("Go MIN/-1 division/remainder differs from checked i64"));
                }
                Some(
                    if op == "/" {
                        a.checked_div(b)
                    } else {
                        a.checked_rem(b)
                    }
                    .ok_or_else(|| self.error("Go literal division/remainder outside i64"))?,
                )
            }
            "<<" | ">>" => {
                // A nonconstant Go shift whose left operand is untyped
                // acquires a type from its use context (possibly int).
                // Refuse rather than assume int64 or host word size.
                if lhs.constant && !rhs.constant {
                    return Err(
                        self.error("Go nonconstant shift requires explicitly typed left value")
                    );
                }
                let a = lhs
                    .known
                    .ok_or_else(|| self.error("dynamic Go signed shift refused"))?;
                let b = rhs
                    .known
                    .ok_or_else(|| self.error("dynamic Go signed shift refused"))?;
                if !(0..64).contains(&b) {
                    return Err(self.error("Go literal shift count outside checked i64 0..63"));
                }
                let count = b as u32;
                // Go permits larger counts and wraps typed left shifts; the
                // admitted subset instead proves mathematical representability.
                // For i64 a and count <=63, this exact signed i128 product
                // cannot overflow i128. Right shift sign-extends in both Go
                // and IR8, including negative values at count 63.
                Some(if op == "<<" {
                    i64::try_from(i128::from(a) << count)
                        .map_err(|_| self.error("Go literal left shift exceeds checked i64"))?
                } else {
                    a >> count
                })
            }
            "&" => lhs.known.zip(rhs.known).map(|(a, b)| a & b),
            "|" => lhs.known.zip(rhs.known).map(|(a, b)| a | b),
            "^" => lhs.known.zip(rhs.known).map(|(a, b)| a ^ b),
            "&^" => lhs.known.zip(rhs.known).map(|(a, b)| a & !b),
            _ => return Err(self.error("unsupported integer operator")),
        };
        // Go &^ has multiplicative precedence and is bit-clear. Explicitly
        // parenthesize its translation to the already admitted Int bitwise IR.
        let text = if op == "&^" {
            format!("({} & (~{}))", lhs.text, rhs.text)
        } else {
            format!("({} {op} {})", lhs.text, rhs.text)
        };
        Ok(ValueExpr {
            text,
            ty: ScalarType::Int,
            lazy: false,
            known,
            constant,
        })
    }
    fn expression(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        self.depth(depth)?;
        let mut lhs = self.and(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("||") {
            count += 1;
            self.depth(depth + count)?;
            let rhs = self.and(depth, allow_lazy)?;
            self.expect_type(&lhs, ScalarType::Bool)?;
            self.expect_type(&rhs, ScalarType::Bool)?;
            lhs = ValueExpr {
                text: format!("({} || {})", lhs.text, rhs.text),
                ty: ScalarType::Bool,
                lazy: true,
                known: None,
                constant: false,
            };
        }
        Ok(lhs)
    }
    fn and(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.comparison(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("&&") {
            count += 1;
            self.depth(depth + count)?;
            let rhs = self.comparison(depth, allow_lazy)?;
            self.expect_type(&lhs, ScalarType::Bool)?;
            self.expect_type(&rhs, ScalarType::Bool)?;
            lhs = ValueExpr {
                text: format!("({} && {})", lhs.text, rhs.text),
                ty: ScalarType::Bool,
                lazy: true,
                known: None,
                constant: false,
            };
        }
        Ok(lhs)
    }
    fn comparison(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let lhs = self.additive(depth, allow_lazy)?;
        const OPS: &[&str] = &["==", "!=", "<", "<=", ">", ">="];
        if OPS.contains(&self.peek()) {
            let op = self.peek();
            self.at += 1;
            let rhs = self.additive(depth, allow_lazy)?;
            if OPS.contains(&self.peek()) {
                return Err(self.error("parenthesize chained comparisons"));
            }
            if lhs.lazy || rhs.lazy {
                return Err(self.error("lazy logical expression cannot be a comparison operand"));
            }
            if matches!(op, "==" | "!=") {
                self.expect_type(&rhs, lhs.ty)?;
            } else {
                self.expect_type(&lhs, ScalarType::Int)?;
                self.expect_type(&rhs, ScalarType::Int)?;
            }
            Ok(ValueExpr::simple(
                format!("({} {op} {})", lhs.text, rhs.text),
                ScalarType::Bool,
            ))
        } else {
            Ok(lhs)
        }
    }
    // Go has bitwise OR/XOR at additive precedence, AND/AND-NOT at
    // multiplicative precedence, unlike the usual C-derived grammar.
    fn additive(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.multiplicative(depth, allow_lazy)?;
        let mut count = 0;
        while matches!(self.peek(), "+" | "-" | "|" | "^") {
            count += 1;
            self.depth(depth + count)?;
            let op = self.peek();
            self.at += 1;
            let rhs = self.multiplicative(depth, allow_lazy)?;
            lhs = self.binary_int(lhs, op, rhs)?;
        }
        Ok(lhs)
    }
    fn multiplicative(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.prefix(depth, allow_lazy)?;
        let mut count = 0;
        while matches!(self.peek(), "*" | "/" | "%" | "<<" | ">>" | "&" | "&^") {
            count += 1;
            self.depth(depth + count)?;
            let op = self.peek();
            self.at += 1;
            let rhs = self.prefix(depth, allow_lazy)?;
            lhs = self.binary_int(lhs, op, rhs)?;
        }
        Ok(lhs)
    }
    fn prefix(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        self.depth(depth)?;
        if self.eat("!") {
            let e = self.prefix(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Bool)?;
            return Ok(ValueExpr {
                text: format!("(!{})", e.text),
                ty: ScalarType::Bool,
                lazy: e.lazy,
                known: None,
                constant: false,
            });
        }
        if self.eat("^") {
            let e = self.prefix(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Int)?;
            return Ok(ValueExpr {
                text: format!("(~{})", e.text),
                ty: ScalarType::Int,
                lazy: false,
                known: e.known.map(|v| !v),
                constant: e.constant,
            });
        }
        if self.eat("-") {
            if self
                .peek()
                .as_bytes()
                .first()
                .is_some_and(u8::is_ascii_digit)
            {
                return self.decimal(true);
            }
            let e = self.prefix(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Int)?;
            let known = e
                .known
                .and_then(i64::checked_neg)
                .ok_or_else(|| self.error("dynamic or overflowing Go signed negation refused"))?;
            return Ok(ValueExpr {
                text: format!("(-({}))", e.text),
                ty: ScalarType::Int,
                lazy: false,
                known: Some(known),
                constant: e.constant,
            });
        }
        if self.eat("+") {
            let e = self.prefix(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Int)?;
            if e.known.is_none() {
                return Err(self.error("dynamic Go unary arithmetic refused"));
            }
            // Unary positive is identity for a proved constant.
            return Ok(e);
        }
        if self.eat("(") {
            let mut expression = self.expression(depth + 1, allow_lazy)?;
            self.need(")")?;
            expression.text = format!("({})", expression.text);
            return Ok(expression);
        }
        if self.eat("true") {
            return Ok(ValueExpr::simple("true", ScalarType::Bool));
        }
        if self.eat("false") {
            return Ok(ValueExpr::simple("false", ScalarType::Bool));
        }
        if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(u8::is_ascii_digit)
        {
            return self.decimal(false);
        }
        let name = self.name()?;
        if self.eat("(") {
            if self.scope.contains_key(name) {
                return Err(self.error("cannot call a scalar binding"));
            }
            let sig = self
                .funcs
                .get(name)
                .cloned()
                .ok_or_else(|| self.error("expected an earlier pure scalar function"))?;
            let mut args = Vec::new();
            if !self.eat(")") {
                loop {
                    let ty = *sig
                        .params
                        .get(args.len())
                        .ok_or_else(|| self.error("call arity mismatch"))?;
                    let arg = self.expression(depth + 1, false)?;
                    self.expect_type(&arg, ty)?;
                    args.push(arg.text);
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                    if self.eat(")") {
                        break;
                    }
                }
            }
            if args.len() != sig.params.len() {
                return Err(self.error("call arity mismatch"));
            }
            Ok(ValueExpr::simple(
                format!("{name}({})", args.join(", ")),
                sig.ret,
            ))
        } else if let Some(&ty) = self.scope.get(name) {
            self.used.insert(name);
            let mut value = ValueExpr::simple(name, ty);
            if ty == ScalarType::Int {
                value.known = self.known_locals.get(name).copied();
            }
            Ok(value)
        } else {
            Err(self.error("unbound scalar identifier"))
        }
    }

    // Before '}', Go permits omitted statement semicolons on the same line.
    // Every other missing semicolon is refused, including before 'else'.
    fn statement_end(&mut self) -> R<()> {
        if self.eat(";") || self.peek() == "}" {
            Ok(())
        } else {
            Err(self.error("expected statement terminator"))
        }
    }

    fn terminal(&mut self, out: &mut String, depth: usize, ret: ScalarType) -> R<()> {
        let indent = "    ".repeat(depth + 1);
        if self.eat("if") {
            if depth >= 16 {
                return Err(self.error("branch depth exceeds 16"));
            }
            let condition = self.expression(0, true)?;
            self.expect_type(&condition, ScalarType::Bool)?;
            self.need("{")?;
            writeln!(out, "{indent}if ({}) {{", condition.text).unwrap();
            self.terminal(out, depth + 1, ret)?;
            self.need("}")?;
            self.need("else")?;
            self.need("{")?;
            writeln!(out, "{indent}}} else {{").unwrap();
            self.terminal(out, depth + 1, ret)?;
            self.need("}")?;
            writeln!(out, "{indent}}}").unwrap();
            self.statement_end()?;
        } else {
            self.need("return")?;
            let expr = self.expression(0, ret == ScalarType::Bool)?;
            self.expect_type(&expr, ret)?;
            self.statement_end()?;
            writeln!(out, "{indent}return {};", expr.text).unwrap();
        }
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    fn is_assignment(&self) -> bool {
        name_ok(self.peek())
            && self.tokens.get(self.at + 1).is_some_and(|t| {
                matches!(
                    t.text,
                    "=" | "+="
                        | "-="
                        | "*="
                        | "/="
                        | "%="
                        | "&="
                        | "|="
                        | "^="
                        | "<<="
                        | ">>="
                        | "&^="
                )
            })
    }

    fn assignment(
        &mut self,
        out: &mut String,
        indent: &str,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        let local = self.name()?;
        if !self.local_names.contains(local) {
            return Err(self.error("assignment requires an initialized explicit scalar root local"));
        }
        let ty = *self
            .scope
            .get(local)
            .ok_or_else(|| self.error("unknown scalar local"))?;
        let op = self.peek();
        self.at += 1;
        let rhs = self.expression(0, false)?;
        self.statement_end()?;
        self.expect_type(&rhs, ty)?;
        let rendered = rhs.text.clone();
        let known = if op == "=" {
            rhs.known
        } else {
            // A declared int64 is typed even if its value is statically
            // known: a compound shift therefore cannot accidentally
            // infer Go's host-sized int for its left operand.
            let old = ValueExpr {
                text: local.to_owned(),
                ty,
                lazy: false,
                known: self.known_locals.get(local).copied(),
                constant: false,
            };
            let known = self.binary_int(old, &op[..op.len() - 1], rhs)?.known;
            // Go compound assignment reads the local; it is now used.
            self.used.insert(local);
            known
        };
        if let Some(value) = known {
            self.known_locals.insert(local, value);
        } else {
            self.known_locals.remove(local);
        }
        assigned.insert(local);
        if op == "&^=" {
            writeln!(out, "{indent}{local} &= (~{rendered});").unwrap();
        } else {
            writeln!(out, "{indent}{local} {op} {rendered};").unwrap();
        }
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    // Distinguish an assignment-only if statement from the existing terminal
    // returns. Go requires a statement terminator after the closed else arm
    // and does not permit a newline semicolon between the two arms. The lexer
    // enforces both rules in the admitted token subset.
    fn root_join(&mut self, out: &mut String, assigned: &mut BTreeSet<&'a str>) -> R<bool> {
        let start = self.at;
        if !self.eat("if") {
            return Ok(false);
        }
        let prior_used = self.used.clone();
        let condition = self.expression(0, true)?;
        self.expect_type(&condition, ScalarType::Bool)?;
        self.need("{")?;
        if !self.is_assignment() {
            self.at = start;
            self.used = prior_used;
            return Ok(false);
        }
        let incoming = self.known_locals.clone();
        writeln!(out, "    if ({}) {{", condition.text).unwrap();
        self.join_arm(out, assigned)?;
        let then_known = std::mem::replace(&mut self.known_locals, incoming);
        self.need("else")?;
        self.need("{")?;
        writeln!(out, "    }} else {{").unwrap();
        self.join_arm(out, assigned)?;
        // Mutability and usage are syntactic unions across the arms; exact
        // arithmetic witnesses are semantic facts and must instead intersect.
        self.known_locals
            .retain(|name, value| then_known.get(name) == Some(value));
        self.statement_end()?;
        writeln!(out, "    }}").unwrap();
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(true)
    }

    fn join_arm(&mut self, out: &mut String, assigned: &mut BTreeSet<&'a str>) -> R<()> {
        let mut statements = 0;
        while self.is_assignment() {
            statements += 1;
            if statements > 32 {
                return Err(self.error("conditional assignment arm exceeds 32 statements"));
            }
            self.assignment(out, "        ", assigned)?;
        }
        if statements == 0 {
            return Err(self.error("conditional arm must contain root assignments"));
        }
        self.need("}")
    }

    fn typed_range_literal(&mut self) -> R<i64> {
        self.need("int64")?;
        self.need("(")?;
        let negative = self.eat("-");
        let value = self
            .decimal(negative)?
            .known
            .ok_or_else(|| self.error("range literal witness missing"))?;
        self.need(")")?;
        Ok(value)
    }

    fn root_range(&mut self, out: &mut String, assigned: &mut BTreeSet<&'a str>) -> R<()> {
        self.need("for")?;
        let index = self.name()?;
        if self.scope.contains_key(index) || self.funcs.contains_key(index) {
            return Err(self.error("range requires a fresh scoped induction name"));
        }
        self.need(":=")?;
        let start = self.typed_range_literal()?;
        self.need(";")?;
        self.need(index)?;
        self.need("<")?;
        let end = self.typed_range_literal()?;
        self.need(";")?;
        self.need(index)?;
        self.need("++")?;
        self.need("{")?;
        let count = (i128::from(end) - i128::from(start)).max(0);
        if count > 32 {
            return Err(self.error("range iteration count exceeds 32"));
        }
        // Every selected Go post-increment begins below end<=i64::MAX,
        // so the canonical i++ cannot wrap. No other write to index is
        // admitted by assignment, since index is not a root local.
        self.scope.insert(index, ScalarType::Int);
        self.all_names.insert(index);
        let incoming = self.known_locals.clone();
        let body_start = self.at;
        writeln!(out, "    for(int {index} in {start}..{end}) {{").unwrap();
        let body_out = out.len();
        let mut body_text = None;
        let mut body_end = None;
        for offset in 0..count.max(1) {
            if count == 0 {
                self.known_locals.remove(index);
            } else {
                let value = i64::try_from(i128::from(start) + offset)
                    .map_err(|_| self.error("range induction overflow"))?;
                self.known_locals.insert(index, value);
            }
            self.at = body_start;
            out.truncate(body_out);
            let mut statements = 0;
            while self.is_assignment() {
                statements += 1;
                if statements > 16 {
                    return Err(self.error("range body exceeds 16 assignments"));
                }
                self.assignment(out, "        ", assigned)?;
            }
            if statements == 0 {
                return Err(self.error("range body requires root scalar assignments"));
            }
            self.need("}")?;
            if body_end.is_some_and(|end| end != self.at) {
                return Err(self.error("inconsistent range body token boundary"));
            }
            body_end = Some(self.at);
            let emitted = &out[body_out..];
            if body_text.as_deref().is_some_and(|text| text != emitted) {
                return Err(self.error("inconsistent range body rendering"));
            }
            if body_text.is_none() {
                body_text = Some(emitted.to_owned());
            }
        }
        self.scope.remove(index);
        self.known_locals.remove(index);
        // Go requires lexical usage of declared locals. The scoped
        // induction's reads must not falsely count as usage of a later
        // same-named root declaration.
        self.used.remove(index);
        if count == 0 {
            self.known_locals = incoming;
        }
        self.statement_end()?;
        writeln!(out, "    }}").unwrap();
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    fn function(&mut self) -> R<String> {
        self.need("func")?;
        self.scope.clear();
        self.known_locals.clear();
        self.local_names.clear();
        self.used.clear();
        let main = self.eat("main");
        let name = if main {
            if self.main {
                return Err(self.error("duplicate main"));
            }
            self.main = true;
            "main"
        } else {
            let n = self.name()?;
            if self.funcs.len() >= 127 || self.funcs.contains_key(n) {
                return Err(self.error("duplicate or excessive functions"));
            }
            n
        };
        self.need("(")?;
        let mut decl = Vec::new();
        let mut params = Vec::new();
        let ret = if main {
            self.need(")")?;
            self.need("int64")?;
            ScalarType::Int
        } else {
            if !self.eat(")") {
                loop {
                    let p = self.name()?;
                    if decl.len() == 16
                        || p == name
                        || self.funcs.contains_key(p)
                        || self.scope.contains_key(p)
                    {
                        return Err(self.error("shadowed/duplicate parameter or parameter limit"));
                    }
                    self.all_names.insert(p);
                    let ty = self.ty()?;
                    self.scope.insert(p, ty);
                    params.push(ty);
                    decl.push(format!("{} {p}", type_name(ty)));
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                    if self.eat(")") {
                        break;
                    }
                }
            }
            self.ty()?
        };
        self.need("{")?;
        let mut out = format!("{} {name}({}) {{\n", type_name(ret), decl.join(", "));
        let mut declarations = Vec::new();
        let mut assigned = BTreeSet::new();
        loop {
            if self.peek() == "for" {
                self.root_range(&mut out, &mut assigned)?;
                continue;
            }
            if !self.eat("var") {
                if self.root_join(&mut out, &mut assigned)? {
                    continue;
                }
                if !self.is_assignment() {
                    break;
                }
                self.assignment(&mut out, "    ", &mut assigned)?;
                continue;
            }
            let local = self.name()?;
            if local == name || self.scope.contains_key(local) || self.funcs.contains_key(local) {
                return Err(self.error("shadowed or duplicate binding unsupported"));
            }
            let ty = self.ty()?;
            self.need("=")?;
            let expr = self.expression(0, false)?;
            self.expect_type(&expr, ty)?;
            self.need(";")?;
            self.scope.insert(local, ty);
            if ty == ScalarType::Int {
                if let Some(value) = expr.known {
                    self.known_locals.insert(local, value);
                }
            }
            self.local_names.insert(local);
            self.all_names.insert(local);
            declarations.push((out.len() + 4, local));
            writeln!(out, "    {} {local} = {};", type_name(ty), expr.text).unwrap();
            if out.len() > MAX_SOURCE {
                return Err(self.error("translated function exceeds limit"));
            }
        }
        self.terminal(&mut out, 0, ret)?;
        // Reverse insertion preserves every recorded byte offset. A formerly
        // accepted no-write program receives no additional text or wire ops.
        for (offset, local) in declarations.into_iter().rev() {
            if assigned.contains(local) {
                out.insert_str(offset, "mut ");
            }
        }
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        if self
            .local_names
            .iter()
            .any(|local| !self.used.contains(local))
        {
            return Err(self.error("unused local declaration is invalid Go"));
        }
        self.need("}")?;
        self.need(";")?;
        out.push_str("}\n");
        if !main {
            self.funcs.insert(name, Signature { params, ret });
        }
        Ok(out)
    }
}

pub fn import_go(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: lex(source)?,
        at: 0,
        funcs: BTreeMap::new(),
        scope: BTreeMap::new(),
        known_locals: BTreeMap::new(),
        local_names: BTreeSet::new(),
        used: BTreeSet::new(),
        all_names: BTreeSet::new(),
        main: false,
    };
    p.need("package")?;
    p.need("main")?;
    p.need(";")?;
    let mut out = String::new();
    while !p.peek().is_empty() {
        out.push_str(&p.function()?);
        if out.len() > MAX_SOURCE {
            return Err("Typed Go import: translated source exceeds limit".into());
        }
    }
    if !p.main {
        return Err("Typed Go import: requires nullary int64 main fragment".into());
    }
    if p.funcs.keys().any(|name| p.all_names.contains(name)) {
        return Err(
            "Typed Go import: local/parameter shadowing package function unsupported".into(),
        );
    }
    let mut depth = 0usize;
    for byte in out.bytes() {
        match byte {
            b'(' => {
                depth += 1;
                if depth > MAX_RENDERED_DEPTH {
                    return Err("Typed Go import: translated nesting limit exceeded".into());
                }
            }
            b')' => {
                depth = depth
                    .checked_sub(1)
                    .ok_or("Typed Go import: unbalanced rendered expression")?;
            }
            _ => {}
        }
    }
    if depth != 0 {
        return Err("Typed Go import: unbalanced rendered expression".into());
    }
    let module = genesis_typed::lower(&out)
        .map_err(|why| format!("Typed Go import: DUR subset rejected translation: {why}"))?;
    module.validate()?;
    Ok(out)
}

/// Import separately lexed files from one explicitly named non-executable Go
/// package. Order is the manifest's sorted modules followed by the entry.
/// Keeping the parser's package symbol table across units permits checked
/// calls to earlier declarations while preventing cross-file token splicing.
pub(super) fn import_go_project_units(sources: &[&str]) -> R<Vec<String>> {
    if !(2..=8).contains(&sources.len()) {
        return Err("Typed Go project import: requires 2..8 declaration units".into());
    }
    let mut total_source = 0usize;
    let mut total_tokens = 0usize;
    let mut total_rendered = 0usize;
    let mut p = Parser {
        tokens: Vec::new(),
        at: 0,
        funcs: BTreeMap::new(),
        scope: BTreeMap::new(),
        known_locals: BTreeMap::new(),
        local_names: BTreeSet::new(),
        used: BTreeSet::new(),
        all_names: BTreeSet::new(),
        main: false,
    };
    let mut units = Vec::new();
    for (index, source) in sources.iter().enumerate() {
        total_source += source.len();
        if total_source > MAX_SOURCE {
            return Err("Typed Go project import: aggregate source limit".into());
        }
        p.tokens = lex(source)?;
        p.at = 0;
        total_tokens += p.tokens.len();
        if total_tokens > MAX_TOKENS {
            return Err("Typed Go project import: aggregate token limit".into());
        }
        p.need("package")?;
        p.need("durproject")?;
        p.need(";")?;
        let mut unit = String::new();
        while !p.peek().is_empty() {
            let fun = p.function()?;
            total_rendered += fun.len();
            if total_rendered > MAX_SOURCE {
                return Err("Typed Go project import: aggregate rendered limit".into());
            }
            unit.push_str(&fun);
        }
        if unit.is_empty() || p.main != (index + 1 == sources.len()) {
            return Err(
                "Typed Go project import: nonempty modules, main only in final entry required"
                    .into(),
            );
        }
        let mut depth = 0usize;
        for byte in unit.bytes() {
            match byte {
                b'(' => {
                    depth += 1;
                    if depth > MAX_RENDERED_DEPTH {
                        return Err("Typed Go project import: rendered nesting limit".into());
                    }
                }
                b')' => {
                    depth = depth
                        .checked_sub(1)
                        .ok_or("Typed Go project import: unbalanced rendered expression")?;
                }
                _ => {}
            }
        }
        if depth != 0 {
            return Err("Typed Go project import: unbalanced rendered expression".into());
        }
        units.push(unit);
    }
    if p.funcs.keys().any(|name| p.all_names.contains(name)) {
        return Err(
            "Typed Go project import: local/parameter shadowing package function unsupported"
                .into(),
        );
    }
    // Reuse the normal DPM3 checked frontend; final project entry ordering is
    // different from Go's conservative parser admission order.
    Ok(units)
}
