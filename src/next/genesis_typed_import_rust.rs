//! Strict source-only Rust Bool/i64 fragment. No execution of input.
//! Explicit signed i64 bitwise and statically representable arithmetic only.
//! Explicit immutable root fixed arrays and scalar literal-index projection.
//! Explicit mutable root scalar declarations and linear root writes, with
//! each known i64 witness updated or forgotten after assignment.
//! Bounded nonterminal root if/else writes: analyze both arms independently,
//! retain only identical exact i64 witnesses in the continuation.
//! Canonical signed literal root ranges, with selected iteration witnesses.
//! The fragment entrypoint is not a Rust executable main signature.
use super::genesis_typed;
use std::collections::{BTreeMap, BTreeSet};

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 8192;
const MAX_NESTING: usize = 32;
const MAX_NAME: usize = 128;
const MAX_TRANSLATED_DEPTH: usize = 48;
type R<T> = Result<T, String>;

#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}

fn tokenize(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > MAX_SOURCE || !source.is_ascii() {
        return Err("Typed Rust import: source must be ASCII and <= 65536 bytes".into());
    }
    let bytes = source.as_bytes();
    let mut at = 0;
    let mut tokens = Vec::new();
    while at < bytes.len() {
        if bytes[at].is_ascii_whitespace() {
            at += 1;
            continue;
        }
        let start = at;
        let ch = bytes[at];
        if ch.is_ascii_alphabetic() || ch == b'_' || ch.is_ascii_digit() {
            at += 1;
            while at < bytes.len() && (bytes[at].is_ascii_alphanumeric() || bytes[at] == b'_') {
                at += 1;
            }
        } else if bytes.get(at..at + 2) == Some(b"//") {
            // Ordinary line comments only. Reject doc comments and block comments.
            if matches!(bytes.get(at + 2), Some(b'/' | b'!')) {
                return Err(format!(
                    "Typed Rust import at byte {start}: doc comments unsupported"
                ));
            }
            at += 2;
            while at < bytes.len() && bytes[at] != b'\n' {
                at += 1;
            }
            continue;
        } else if matches!(bytes.get(at..at + 3), Some(b"<<=" | b">>=")) {
            at += 3;
        } else if matches!(
            bytes.get(at..at + 2),
            Some(
                b"->"
                    | b".."
                    | b"=="
                    | b"!="
                    | b"&&"
                    | b"||"
                    | b"<="
                    | b">="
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
        ) {
            at += 2;
        } else if b"(){}[]:,;=-!+*/%&|^<>".contains(&ch) {
            at += 1;
        } else {
            return Err(format!(
                "Typed Rust import at byte {start}: unsupported token"
            ));
        }
        if tokens.len() == MAX_TOKENS {
            return Err("Typed Rust import: token limit exceeded".into());
        }
        tokens.push(Token {
            text: &source[start..at],
            offset: start,
        });
    }
    tokens.push(Token {
        text: "",
        offset: source.len(),
    });
    Ok(tokens)
}

fn rust_name(name: &str) -> bool {
    const KEYWORDS: &[&str] = &[
        "_", "as", "async", "await", "break", "const", "continue", "crate", "dyn", "else", "enum",
        "extern", "false", "fn", "for", "if", "impl", "in", "let", "loop", "match", "mod", "move",
        "mut", "pub", "ref", "return", "self", "Self", "static", "struct", "super", "trait",
        "true", "type", "union", "unsafe", "use", "where", "while", "abstract", "become", "box",
        "do", "final", "gen", "macro", "override", "priv", "try", "typeof", "unsized", "virtual",
        "yield", "i64", "bool",
    ];
    !name.is_empty()
        && name.len() <= MAX_NAME
        && !KEYWORDS.contains(&name)
        && name
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_alphabetic() || *b == b'_')
        && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

struct ValueExpr {
    text: String,
    ty: &'static str,
    known: Option<i64>,
}
impl ValueExpr {
    fn simple(text: impl Into<String>, ty: &'static str) -> Self {
        Self {
            text: text.into(),
            ty,
            known: None,
        }
    }
}

struct ArrayBinding {
    ty: &'static str,
    values: Vec<Option<i64>>,
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    at: usize,
    funcs: BTreeSet<&'a str>,
    bindings: BTreeSet<&'a str>,
    returns: BTreeMap<&'a str, &'static str>,
    scope_types: BTreeMap<&'a str, &'static str>,
    known_locals: BTreeMap<&'a str, i64>,
    arrays: BTreeMap<&'a str, ArrayBinding>,
    mutable_locals: BTreeSet<&'a str>,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.at].text
    }
    fn error(&self, msg: &str) -> String {
        format!(
            "Typed Rust import at byte {}: {msg}",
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
        let n = self.peek();
        if !rust_name(n) {
            return Err(self.error("expected a simple Rust identifier"));
        }
        self.at += 1;
        Ok(n)
    }
    fn literal(&mut self, negative: bool) -> R<ValueExpr> {
        let digits = self
            .peek()
            .strip_suffix("i64")
            .ok_or_else(|| self.error("integer literals require an explicit i64 suffix"))?;
        if digits.is_empty()
            || digits.len() > 19
            || !digits.bytes().all(|b| b.is_ascii_digit())
            || (digits.len() > 1 && digits.starts_with('0'))
        {
            return Err(self.error("expected decimal i64 literal"));
        }
        let value: i64 = format!("{}{digits}", if negative { "-" } else { "" })
            .parse()
            .map_err(|_| self.error("literal is outside i64 range"))?;
        self.at += 1;
        Ok(ValueExpr {
            text: value.to_string(),
            ty: "int",
            known: Some(value),
        })
    }
    fn ty(&mut self) -> R<&'static str> {
        if self.eat("i64") {
            Ok("int")
        } else if self.eat("bool") {
            Ok("bool")
        } else {
            Err(self.error("expected explicit i64 or bool type"))
        }
    }

    fn array_index(&mut self) -> R<usize> {
        let digits = self.peek();
        if digits.is_empty()
            || digits.len() > 2
            || !digits.bytes().all(|b| b.is_ascii_digit())
            || (digits.len() > 1 && digits.starts_with('0'))
        {
            return Err(self
                .error("array length/index must be canonical nonnegative decimal usize literal"));
        }
        let value = digits
            .parse()
            .map_err(|_| self.error("invalid array length/index"))?;
        self.at += 1;
        Ok(value)
    }

    // First pass only reads explicit function signatures and skips balanced
    // tokenized bodies. This preserves existing acyclic forward calls while
    // enabling overload resolution for Rust's !. The second pass and actual
    // typed DUR frontend still validate all syntax, arity, scope and cycles.
    fn scan_signatures(&mut self) -> R<()> {
        while !self.peek().is_empty() {
            self.need("fn")?;
            let name = self.name()?;
            self.need("(")?;
            if !self.eat(")") {
                loop {
                    self.name()?;
                    self.need(":")?;
                    self.ty()?;
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                    if self.eat(")") {
                        break;
                    }
                }
            }
            self.need("->")?;
            let ty = self.ty()?;
            if self.returns.len() >= 128 || self.returns.insert(name, ty).is_some() {
                return Err(self.error("duplicate or excessive functions"));
            }
            self.need("{")?;
            let mut depth = 1;
            while depth > 0 {
                match self.peek() {
                    "" => return Err(self.error("unterminated function")),
                    "{" => depth += 1,
                    "}" => depth -= 1,
                    _ => (),
                }
                if depth > MAX_NESTING {
                    return Err(self.error("function nesting limit exceeded"));
                }
                self.at += 1;
            }
        }
        self.at = 0;
        Ok(())
    }

    // Rust precedence: prefix !/-, multiplicative, additive, shifts, &, ^, |,
    // comparison, lazy &&, lazy ||. Only terminal conditions/returns can
    // opt in to a logical tree. No bool bitwise promotion/implicit casts.
    fn has_lazy(expression: &str) -> bool {
        expression.contains("&&") || expression.contains("||")
    }
    fn require_type(&self, expr: &ValueExpr, ty: &str) -> R<()> {
        if expr.ty == ty {
            Ok(())
        } else {
            Err(self.error("explicit scalar type mismatch"))
        }
    }
    fn expression(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        if depth >= MAX_NESTING {
            return Err(self.error("expression nesting limit exceeded"));
        }
        let mut lhs = self.logical_and(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("||") {
            count += 1;
            if depth + count >= MAX_NESTING {
                return Err(self.error("logical chain limit exceeded"));
            }
            let rhs = self.logical_and(depth, allow_lazy)?;
            self.require_type(&lhs, "bool")?;
            self.require_type(&rhs, "bool")?;
            lhs = ValueExpr::simple(format!("({} || {})", lhs.text, rhs.text), "bool");
        }
        Ok(lhs)
    }
    fn logical_and(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.comparison(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("&&") {
            count += 1;
            if depth + count >= MAX_NESTING {
                return Err(self.error("logical chain limit exceeded"));
            }
            let rhs = self.comparison(depth, allow_lazy)?;
            self.require_type(&lhs, "bool")?;
            self.require_type(&rhs, "bool")?;
            lhs = ValueExpr::simple(format!("({} && {})", lhs.text, rhs.text), "bool");
        }
        Ok(lhs)
    }
    fn comparison(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let lhs = self.binary_level(depth, allow_lazy, 0)?;
        if matches!(self.peek(), "==" | "!=" | "<" | "<=" | ">" | ">=") {
            let op = self.peek();
            self.at += 1;
            let rhs = self.binary_level(depth, allow_lazy, 0)?;
            if matches!(self.peek(), "==" | "!=" | "<" | "<=" | ">" | ">=") {
                return Err(self.error("unparenthesized comparison chain unsupported"));
            }
            if Self::has_lazy(&lhs.text) || Self::has_lazy(&rhs.text) {
                return Err(self.error("lazy logical expression cannot be a comparison operand"));
            }
            self.require_type(&rhs, lhs.ty)?;
            if !matches!(op, "==" | "!=") {
                self.require_type(&lhs, "int")?;
            }
            return Ok(ValueExpr::simple(
                format!("({} {op} {})", lhs.text, rhs.text),
                "bool",
            ));
        }
        Ok(lhs)
    }
    fn binary_int(&self, l: ValueExpr, op: &str, r: ValueExpr) -> R<ValueExpr> {
        self.require_type(&l, "int")?;
        self.require_type(&r, "int")?;
        // Rust release wraps ordinary overflow-prone arithmetic, while IR8
        // traps. Only statically representable arithmetic expressions coincide
        // across debug, release and DUR. Bitwise signed i64 is always total.
        let known = match op {
            "+" | "-" | "*" | "/" | "%" | "<<" | ">>" => {
                let a = l
                    .known
                    .ok_or_else(|| self.error("dynamic Rust arithmetic refused"))?;
                let b = r
                    .known
                    .ok_or_else(|| self.error("dynamic Rust arithmetic refused"))?;
                Some(
                    match op {
                        "+" => a.checked_add(b),
                        "-" => a.checked_sub(b),
                        "*" => a.checked_mul(b),
                        "/" => a.checked_div(b),
                        "%" => a.checked_rem(b),
                        // Rust's left shift can discard high bits without an
                        // overflow panic even with overflow checks enabled.
                        // The i128 intermediate is exact for every i64 and
                        // count 0..63: require representability in i64.
                        "<<" if (0..64).contains(&b) => i64::try_from(i128::from(a) << b).ok(),
                        ">>" if (0..64).contains(&b) => a.checked_shr(b as u32),
                        _ => None,
                    }
                    .ok_or_else(|| {
                        self.error("Rust literal arithmetic would trap or discard bits")
                    })?,
                )
            }
            "&" | "^" | "|" => l.known.zip(r.known).map(|(a, b)| match op {
                "&" => a & b,
                "^" => a ^ b,
                _ => a | b,
            }),
            _ => return Err(self.error("unsupported integer operator")),
        };
        Ok(ValueExpr {
            text: format!("({} {op} {})", l.text, r.text),
            ty: "int",
            known,
        })
    }
    fn binary_level(&mut self, depth: usize, allow_lazy: bool, level: usize) -> R<ValueExpr> {
        let ops: &[&str] = match level {
            0 => &["|"],
            1 => &["^"],
            2 => &["&"],
            3 => &["<<", ">>"],
            4 => &["+", "-"],
            5 => &["*", "/", "%"],
            _ => return self.prefix(depth, allow_lazy),
        };
        let mut lhs = self.binary_level(depth, allow_lazy, level + 1)?;
        let mut count = 0;
        while ops.contains(&self.peek()) {
            let op = self.peek();
            self.at += 1;
            count += 1;
            if depth + count >= MAX_NESTING {
                return Err(self.error("integer operator chain limit exceeded"));
            }
            let rhs = self.binary_level(depth + count, allow_lazy, level + 1)?;
            lhs = self.binary_int(lhs, op, rhs)?;
        }
        Ok(lhs)
    }
    fn prefix(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        if depth >= MAX_NESTING {
            return Err(self.error("expression nesting limit exceeded"));
        }
        if self.eat("!") {
            let child = self.prefix(depth + 1, allow_lazy)?;
            if child.ty == "bool" {
                return Ok(ValueExpr::simple(format!("(!{})", child.text), "bool"));
            }
            return Ok(ValueExpr {
                text: format!("(~{})", child.text),
                ty: "int",
                known: child.known.map(|v| !v),
            });
        }
        if self.eat("-") {
            if self
                .peek()
                .as_bytes()
                .first()
                .is_some_and(u8::is_ascii_digit)
            {
                let mut v = self.literal(true)?;
                v.text = format!("({})", v.text);
                return Ok(v);
            }
            let child = self.prefix(depth + 1, allow_lazy)?;
            self.require_type(&child, "int")?;
            let known = child
                .known
                .and_then(i64::checked_neg)
                .ok_or_else(|| self.error("dynamic or overflowing Rust negation refused"))?;
            return Ok(ValueExpr {
                text: format!("(-{})", child.text),
                ty: "int",
                known: Some(known),
            });
        }
        if self.eat("(") {
            let mut e = self.expression(depth + 1, allow_lazy)?;
            self.need(")")?;
            e.text = format!("({})", e.text);
            return Ok(e);
        }
        if self.eat("true") {
            return Ok(ValueExpr::simple("true", "bool"));
        }
        if self.eat("false") {
            return Ok(ValueExpr::simple("false", "bool"));
        }
        if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(u8::is_ascii_digit)
        {
            return self.literal(false);
        }
        let n = self.name()?;
        if self.eat("[") {
            let at = self.array_index()?;
            self.need("]")?;
            let binding = self.arrays.get(n).ok_or_else(|| {
                self.error("array projection requires an initialized immutable root array")
            })?;
            let known = *binding
                .values
                .get(at)
                .ok_or_else(|| self.error("array literal index out of bounds"))?;
            return Ok(ValueExpr {
                text: format!("{n}[{at}]"),
                ty: binding.ty,
                known,
            });
        }
        if !self.eat("(") {
            let ty = *self
                .scope_types
                .get(n)
                .ok_or_else(|| self.error("unknown scalar binding"))?;
            // Keep the local reference in emitted text/IR. The known value is
            // only a proof witness for admission of later checked arithmetic.
            return Ok(ValueExpr {
                text: n.to_owned(),
                ty,
                known: self.known_locals.get(n).copied(),
            });
        }
        let ty = *self
            .returns
            .get(n)
            .ok_or_else(|| self.error("unknown scalar function"))?;
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() == 16 {
                    return Err(self.error("too many arguments"));
                }
                args.push(self.expression(depth + 1, false)?.text);
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
                if self.eat(")") {
                    break;
                }
            }
        }
        Ok(ValueExpr::simple(format!("{n}({})", args.join(", ")), ty))
    }

    fn result_expr(&mut self, ret: &str) -> R<String> {
        let explicit = self.eat("return");
        let value = self.expression(0, ret == "bool")?;
        if explicit {
            self.need(";")?;
        }
        Ok(value.text)
    }

    fn terminal(&mut self, out: &mut String, depth: usize, ret: &str) -> R<()> {
        let indent = "    ".repeat(depth + 1);
        if self.eat("if") {
            if depth >= 16 {
                return Err(self.error("branch depth exceeds 16"));
            }
            let condition = self.expression(0, true)?.text;
            self.need("{")?;
            out.push_str(&format!("{indent}if ({condition}) {{\n"));
            self.terminal(out, depth + 1, ret)?;
            self.need("}")?;
            self.need("else")?;
            self.need("{")?;
            out.push_str(&format!("{indent}}} else {{\n"));
            self.terminal(out, depth + 1, ret)?;
            self.need("}")?;
            out.push_str(&format!("{indent}}}\n"));
        } else {
            let e = self.result_expr(ret)?;
            out.push_str(&format!("{indent}return {e};\n"));
        }
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    fn is_assignment(&self) -> bool {
        rust_name(self.peek())
            && self.tokens.get(self.at + 1).is_some_and(|t| {
                matches!(
                    t.text,
                    "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^=" | "<<=" | ">>="
                )
            })
    }

    fn assignment(&mut self, out: &mut String, indent: &str) -> R<()> {
        let local = self.name()?;
        if !self.mutable_locals.contains(local) {
            return Err(
                self.error("assignment requires an initialized explicit mutable scalar root")
            );
        }
        let ty = *self
            .scope_types
            .get(local)
            .ok_or_else(|| self.error("unknown mutable binding"))?;
        let op = self.peek();
        self.at += 1;
        let rhs = self.expression(0, false)?;
        self.need(";")?;
        self.require_type(&rhs, ty)?;
        let rendered = rhs.text.clone();
        let known = if op == "=" {
            rhs.known
        } else {
            // Rust builtin integer compound operations read the old slot
            // and a pure RHS. This subset has no reference/effect that
            // could distinguish operand order. Preserve the operation in
            // DUR; only admit checked arithmetic with exact witnesses.
            let old = ValueExpr {
                text: local.to_owned(),
                ty,
                known: self.known_locals.get(local).copied(),
            };
            self.binary_int(old, &op[..op.len() - 1], rhs)?.known
        };
        if let Some(value) = known {
            self.known_locals.insert(local, value);
        } else {
            self.known_locals.remove(local);
        }
        out.push_str(&format!("{indent}{local} {op} {rendered};\n"));
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    // Distinguish an assignment-only if statement from the existing terminal
    // if expression without altering the latter's rendering or wire format.
    // Expressions only read the current environment; speculative parsing does
    // not modify witnesses or bindings.
    fn root_join(&mut self, out: &mut String) -> R<bool> {
        let start = self.at;
        if !self.eat("if") {
            return Ok(false);
        }
        let condition = self.expression(0, true)?;
        self.require_type(&condition, "bool")?;
        self.need("{")?;
        if !self.is_assignment() {
            self.at = start;
            return Ok(false);
        }
        let incoming = self.known_locals.clone();
        out.push_str(&format!("    if ({}) {{\n", condition.text));
        self.join_arm(out)?;
        let then_known = std::mem::replace(&mut self.known_locals, incoming);
        self.need("else")?;
        self.need("{")?;
        out.push_str("    } else {\n");
        self.join_arm(out)?;
        // Both arms are analyzed even if the condition appears constant.
        // Never leak one branch's witness into the other or the continuation.
        self.known_locals
            .retain(|name, value| then_known.get(name) == Some(value));
        self.eat(";");
        out.push_str("    }\n");
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(true)
    }

    fn join_arm(&mut self, out: &mut String) -> R<()> {
        let mut statements = 0;
        while self.is_assignment() {
            statements += 1;
            if statements > 32 {
                return Err(self.error("conditional assignment arm exceeds 32 statements"));
            }
            self.assignment(out, "        ")?;
        }
        if statements == 0 {
            return Err(self.error("conditional arm must contain root assignments"));
        }
        self.need("}")
    }

    fn range_literal(&mut self) -> R<i64> {
        let negative = self.eat("-");
        self.literal(negative)?
            .known
            .ok_or_else(|| self.error("missing range bound"))
    }

    fn root_range(&mut self, out: &mut String) -> R<()> {
        self.need("for")?;
        let index = self.name()?;
        if self.scope_types.contains_key(index)
            || self.arrays.contains_key(index)
            || self.returns.contains_key(index)
        {
            return Err(self.error("range requires a fresh scoped induction name"));
        }
        self.need("in")?;
        let start = self.range_literal()?;
        self.need("..")?;
        let end = self.range_literal()?;
        self.need("{")?;
        let count = (i128::from(end) - i128::from(start)).max(0);
        if count > 32 {
            return Err(self.error("range iteration count exceeds 32"));
        }
        self.bindings.insert(index);
        self.scope_types.insert(index, "int");
        let incoming = self.known_locals.clone();
        let body_start = self.at;
        out.push_str(&format!("    for(int {index} in {start}..{end}) {{\n"));
        let out_start = out.len();
        let mut first = None;
        for offset in 0..count.max(1) {
            if count != 0 {
                let v = i64::try_from(i128::from(start) + offset)
                    .map_err(|_| self.error("range induction overflow"))?;
                self.known_locals.insert(index, v);
            }
            self.at = body_start;
            out.truncate(out_start);
            let mut statements = 0;
            while self.is_assignment() {
                statements += 1;
                if statements > 16 {
                    return Err(self.error("range body exceeds 16 scalar assignments"));
                }
                self.assignment(out, "        ")?;
            }
            if statements == 0 {
                return Err(self.error("range body requires assignments to scalar roots"));
            }
            self.need("}")?;
            let text = &out[out_start..];
            if first.as_deref().is_some_and(|s| s != text) {
                return Err(self.error("range body rendering differs by iteration"));
            }
            if first.is_none() {
                first = Some(text.to_owned());
            }
        }
        self.scope_types.remove(index);
        self.known_locals.remove(index);
        if count == 0 {
            self.known_locals = incoming;
        }
        out.push_str("    }\n");
        self.eat(";");
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated range exceeds limit"));
        }
        Ok(())
    }

    fn function(&mut self) -> R<String> {
        self.need("fn")?;
        let n = self.name()?;
        if self.funcs.len() == 128 || !self.funcs.insert(n) {
            return Err(self.error("duplicate or excessive functions"));
        }
        self.need("(")?;
        let mut decl = Vec::new();
        let mut scope = BTreeSet::new();
        self.scope_types.clear();
        self.known_locals.clear();
        self.arrays.clear();
        self.mutable_locals.clear();
        if !self.eat(")") {
            loop {
                let p = self.name()?;
                if decl.len() == 16 || !scope.insert(p) {
                    return Err(self.error("duplicate or excessive parameters"));
                }
                self.bindings.insert(p);
                self.need(":")?;
                let ty = self.ty()?;
                self.scope_types.insert(p, ty);
                decl.push(format!("{ty} {p}"));
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
                if self.eat(")") {
                    break;
                }
            }
        }
        self.need("->")?;
        let ret = self.ty()?;
        self.need("{")?;
        let mut out = format!("{ret} {n}({}) {{\n", decl.join(", "));
        loop {
            if !self.eat("let") {
                if self.peek() == "for" {
                    self.root_range(&mut out)?;
                    continue;
                }
                if self.root_join(&mut out)? {
                    continue;
                }
                if !self.is_assignment() {
                    break;
                }
                self.assignment(&mut out, "    ")?;
                continue;
            }
            let mutable = self.eat("mut");
            let local = self.name()?;
            if !scope.insert(local) {
                return Err(self.error("shadowed or duplicate binding unsupported"));
            }
            self.bindings.insert(local);
            self.need(":")?;
            if self.eat("[") {
                if mutable {
                    return Err(self.error("mutable arrays are unsupported"));
                }
                let ty = self.ty()?;
                self.need(";")?;
                let count = self.array_index()?;
                if !(1..=64).contains(&count) {
                    return Err(self.error("array length outside 1..64"));
                }
                self.need("]")?;
                self.need("=")?;
                self.need("[")?;
                let mut values = Vec::with_capacity(count);
                let mut rendered = Vec::with_capacity(count);
                for i in 0..count {
                    if i != 0 {
                        self.need(",")?;
                    }
                    let e = self.expression(0, false)?;
                    self.require_type(&e, ty)?;
                    values.push(e.known);
                    rendered.push(e.text);
                }
                self.eat(",");
                self.need("]")?;
                self.need(";")?;
                self.arrays.insert(local, ArrayBinding { ty, values });
                out.push_str(&format!(
                    "    {ty}[{count}] {local} = [{}];\n",
                    rendered.join(", ")
                ));
            } else {
                let ty = self.ty()?;
                self.need("=")?;
                let e = self.expression(0, false)?;
                self.need(";")?;
                self.require_type(&e, ty)?;
                self.scope_types.insert(local, ty);
                if mutable {
                    self.mutable_locals.insert(local);
                }
                // Every declaration is evaluated once in source order before
                // the terminal tree. Propagate only known i64
                // values, never arguments, function results or Bool coercions.
                if ty == "int" {
                    if let Some(value) = e.known {
                        self.known_locals.insert(local, value);
                    }
                }
                let prefix = if mutable { "mut " } else { "" };
                out.push_str(&format!("    {prefix}{ty} {local} = {};\n", e.text));
            }
            if out.len() > MAX_SOURCE {
                return Err(self.error("translated function exceeds limit"));
            }
        }
        self.terminal(&mut out, 0, ret)?;
        self.need("}")?;
        out.push_str("}\n");
        Ok(out)
    }
}

/// Import only the explicitly typed, checked scalar fragment. The output is
/// checked by the actual Genesis frontend. No Rust code is executed.
pub fn import_rust(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: tokenize(source)?,
        at: 0,
        funcs: BTreeSet::new(),
        bindings: BTreeSet::new(),
        returns: BTreeMap::new(),
        scope_types: BTreeMap::new(),
        known_locals: BTreeMap::new(),
        arrays: BTreeMap::new(),
        mutable_locals: BTreeSet::new(),
    };
    p.scan_signatures()?;
    let mut out = String::new();
    while !p.peek().is_empty() {
        out.push_str(&p.function()?);
        if out.len() > MAX_SOURCE {
            return Err("Typed Rust import: translated source exceeds limit".into());
        }
    }
    if p.funcs.iter().any(|f| p.bindings.contains(f)) {
        return Err(
            "Typed Rust import: local/parameter shadowing a function name unsupported".into(),
        );
    }
    // A chain nested inside other chains may grow the rendered tree faster
    // than source parentheses. Bound exact rendered nesting as well.
    let mut rendered_depth = 0usize;
    for b in out.bytes() {
        match b {
            b'(' => {
                rendered_depth += 1;
                if rendered_depth > MAX_TRANSLATED_DEPTH {
                    return Err(
                        "Typed Rust import: translated expression nesting limit exceeded".into(),
                    );
                }
            }
            b')' => {
                rendered_depth = rendered_depth
                    .checked_sub(1)
                    .ok_or("Typed Rust import: invalid rendered expression balance")?;
            }
            _ => {}
        }
    }
    if rendered_depth != 0 {
        return Err("Typed Rust import: invalid rendered expression balance".into());
    }
    genesis_typed::lower(&out)
        .map_err(|why| format!("Typed Rust import: DUR subset rejected translation: {why}"))?;
    Ok(out)
}

/// Only project units may expose public scalar functions. Strip the exact
/// top-level visibility token after independently tokenizing each unit; do
/// not remove arbitrary inner tokens or synthesize missing declarations.
fn public_project_tokens(source: &str) -> R<Vec<Token<'_>>> {
    if source
        .as_bytes()
        .iter()
        .enumerate()
        .any(|(i, b)| *b == b'\r' && source.as_bytes().get(i + 1) != Some(&b'\n'))
    {
        return Err("Typed Rust project import: bare CR unsupported".into());
    }
    let tokens = tokenize(source)?;
    let mut out = Vec::new();
    let mut i = 0;
    while !tokens[i].text.is_empty() {
        if tokens[i].text != "pub" || tokens.get(i + 1).map(|t| t.text) != Some("fn") {
            return Err(
                "Typed Rust project import: each declaration requires explicit pub fn".into(),
            );
        }
        i += 1;
        loop {
            let t = tokens[i];
            if t.text.is_empty() || t.text == "}" {
                return Err("Typed Rust project import: unterminated function signature".into());
            }
            out.push(t);
            i += 1;
            if t.text == "{" {
                break;
            }
        }
        let mut depth = 1usize;
        while depth > 0 {
            let t = tokens[i];
            match t.text {
                "" => return Err("Typed Rust project import: unterminated function body".into()),
                "{" => depth += 1,
                "}" => depth -= 1,
                _ => {}
            }
            if depth > MAX_NESTING {
                return Err("Typed Rust project import: nested body limit".into());
            }
            out.push(t);
            i += 1;
        }
    }
    if out.is_empty() {
        return Err("Typed Rust project import: empty declaration unit".into());
    }
    out.push(tokens[i]);
    Ok(out)
}

/// Separate flat Rust library units. Native include! order is canonical and
/// independently checked by the project manifest importer before this call.
/// Collect actual signatures across every unit first (Rust allows forward
/// calls), then normalize each body independently; the final project frontend
/// validates combined arity/types, main and call-graph semantics.
pub(super) fn import_rust_project_units(sources: &[&str]) -> R<Vec<String>> {
    if !(2..=8).contains(&sources.len()) {
        return Err("Typed Rust project import: requires 2..8 declaration units".into());
    }
    let mut total_source = 0usize;
    let mut total_tokens = 0usize;
    let mut total_rendered = 0usize;
    let mut p = Parser {
        tokens: Vec::new(),
        at: 0,
        funcs: BTreeSet::new(),
        bindings: BTreeSet::new(),
        returns: BTreeMap::new(),
        scope_types: BTreeMap::new(),
        known_locals: BTreeMap::new(),
        arrays: BTreeMap::new(),
        mutable_locals: BTreeSet::new(),
    };
    let mut units = Vec::new();
    for source in sources {
        total_source += source.len();
        if total_source > MAX_SOURCE {
            return Err("Typed Rust project import: aggregate source limit".into());
        }
        let tokens = public_project_tokens(source)?;
        total_tokens += tokens.len();
        if total_tokens > MAX_TOKENS {
            return Err("Typed Rust project import: aggregate token limit".into());
        }
        units.push(tokens);
    }
    for tokens in &units {
        p.tokens = tokens.clone();
        p.at = 0;
        p.scan_signatures()?;
    }
    let mut outputs = Vec::new();
    for (index, tokens) in units.into_iter().enumerate() {
        p.tokens = tokens;
        p.at = 0;
        let mut out = String::new();
        while !p.peek().is_empty() {
            let f = p.function()?;
            total_rendered += f.len();
            if total_rendered > MAX_SOURCE {
                return Err("Typed Rust project import: aggregate rendered limit".into());
            }
            out.push_str(&f);
        }
        // Exactly the canonical entry unit last contains main.
        if p.funcs.contains("main") != (index + 1 == sources.len()) {
            return Err("Typed Rust project import: main only in final entry unit required".into());
        }
        let mut depth = 0usize;
        for b in out.bytes() {
            match b {
                b'(' => {
                    depth += 1;
                    if depth > MAX_TRANSLATED_DEPTH {
                        return Err(
                            "Typed Rust project import: rendered expression nesting limit".into(),
                        );
                    }
                }
                b')' => {
                    depth = depth
                        .checked_sub(1)
                        .ok_or("Typed Rust project import: unbalanced rendered expression")?
                }
                _ => {}
            }
        }
        if depth != 0 {
            return Err("Typed Rust project import: unbalanced rendered expression".into());
        }
        outputs.push(out);
    }
    if p.funcs.iter().any(|f| p.bindings.contains(f)) {
        return Err(
            "Typed Rust project import: local/parameter shadowing project function unsupported"
                .into(),
        );
    }
    Ok(outputs)
}
