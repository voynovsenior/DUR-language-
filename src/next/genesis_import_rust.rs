//! Strict metadata-free import of a source-only Rust i64 subset.
//! Only explicitly checked arithmetic is admitted; ordinary Rust signed
//! arithmetic has build-profile-dependent behavior and is not translated.
//! Ordinary i64 bitwise operations are total and admitted in Rust precedence.
use super::genesis;
use super::genesis_import_shift::safe_literal_shift;
use std::collections::BTreeSet;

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
        return Err("Rust import: source must be ASCII and <= 65536 bytes".into());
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
                    "Rust import at byte {start}: doc comments unsupported"
                ));
            }
            at += 2;
            while at < bytes.len() && bytes[at] != b'\n' {
                at += 1;
            }
            continue;
        } else if matches!(
            bytes.get(at..at + 2),
            Some(b"->" | b"==" | b"!=" | b"<=" | b">=" | b"&&" | b"||" | b"<<" | b">>")
        ) {
            at += 2;
        } else if b"(){}:,.;=<>-&|^!".contains(&ch) {
            at += 1;
        } else {
            return Err(format!("Rust import at byte {start}: unsupported token"));
        }
        if tokens.len() == MAX_TOKENS {
            return Err("Rust import: token limit exceeded".into());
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
        "yield", "i64",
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

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    at: usize,
    funcs: BTreeSet<&'a str>,
    bindings: BTreeSet<&'a str>,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.at].text
    }
    fn error(&self, msg: &str) -> String {
        format!("Rust import at byte {}: {msg}", self.tokens[self.at].offset)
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
    fn literal(&mut self, negative: bool) -> R<String> {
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
        Ok(value.to_string())
    }
    fn expression(&mut self, depth: usize) -> R<String> {
        self.bitwise(depth, 1)
    }

    /// Rust binding power (highest to lowest): postfix, unary, &, ^, |,
    /// comparison. Proven signed-literal shifts bind above &, ^, |.
    /// Comparisons/logical operators are separately admitted only in if
    /// conditions. Refs, dynamic shifts and unchecked arithmetic are rejected.
    fn bitwise(&mut self, depth: usize, minimum: u8) -> R<String> {
        if depth >= MAX_NESTING {
            return Err(self.error("expression nesting limit exceeded"));
        }
        let mut lhs = self.prefix(depth)?;
        loop {
            let op = self.peek();
            let priority = match op {
                "|" => 1,
                "^" => 2,
                "&" => 3,
                "<<" | ">>" => 4,
                _ => break,
            };
            if priority < minimum {
                break;
            }
            self.at += 1;
            // Each operator is left associative. RHS recursion is bounded by
            // this precedence ladder; parentheses separately consume depth.
            let rhs = self.bitwise(depth + 1, priority + 1)?;
            if matches!(op, "<<" | ">>") && !safe_literal_shift(&lhs, &rhs, op) {
                return Err(self.error(
                    "shift requires two signed i64 literals, valid count and signed result",
                ));
            }
            if lhs.len() + rhs.len() + 5 > MAX_SOURCE {
                return Err(self.error("translated expression exceeds limit"));
            }
            lhs = format!("({lhs} {op} {rhs})");
        }
        Ok(lhs)
    }

    fn prefix(&mut self, depth: usize) -> R<String> {
        if depth >= MAX_NESTING {
            return Err(self.error("expression nesting limit exceeded"));
        }
        if self.eat("!") {
            let child = self.prefix(depth + 1)?;
            if child.len() + 3 > MAX_SOURCE {
                return Err(self.error("translated expression exceeds limit"));
            }
            return Ok(format!("(~{child})"));
        }
        let negative = self.eat("-");
        let mut expr = if negative {
            // Rust method postfix binds before unary negation. Requiring
            // parentheses around negative receivers avoids changing semantics.
            let value = self.literal(true)?;
            if self.peek() == "." {
                return Err(self.error("parenthesize a negative method receiver"));
            }
            format!("({value})")
        } else if self.eat("(") {
            let e = self.expression(depth + 1)?;
            self.need(")")?;
            format!("({e})")
        } else if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_digit())
        {
            self.literal(false)?
        } else {
            let n = self.name()?;
            if self.eat("(") {
                let mut args = Vec::new();
                if !self.eat(")") {
                    loop {
                        if args.len() == 16 {
                            return Err(self.error("too many arguments"));
                        }
                        args.push(self.expression(depth + 1)?);
                        if self.eat(")") {
                            break;
                        }
                        self.need(",")?;
                        if self.eat(")") {
                            break;
                        }
                    }
                }
                format!("{n}({})", args.join(", "))
            } else {
                n.to_owned()
            }
        };
        let mut chain = 0;
        while self.eat(".") {
            chain += 1;
            if chain > MAX_NESTING {
                return Err(self.error("method chain limit exceeded"));
            }
            let (op, unary) = match self.peek() {
                "checked_add" => ("+", false),
                "checked_sub" => ("-", false),
                "checked_mul" => ("*", false),
                "checked_div" => ("/", false),
                "checked_rem" => ("%", false),
                "checked_neg" => ("-", true),
                _ => return Err(self.error("only checked_add/sub/mul/div/rem/neg are supported")),
            };
            self.at += 1;
            self.need("(")?;
            expr = if unary {
                format!("(-({expr}))")
            } else {
                let rhs = self.expression(depth + 1)?;
                format!("({expr} {op} {rhs})")
            };
            self.need(")")?;
            self.need(".")?;
            self.need("unwrap")?;
            self.need("(")?;
            self.need(")")?;
            if expr.len() > MAX_SOURCE {
                return Err(self.error("translated expression exceeds limit"));
            }
        }
        Ok(expr)
    }

    // Distinguish an integer parenthesized expression from a boolean
    // group without speculative parsing or accepting bool as an i64 value.
    // Comparisons/logical tokens are never legal inside admitted integer
    // arguments, so their presence in this matched group selects the
    // conditional parser. Malformed/unbalanced groups still fail in parsing.
    fn boolean_group(&self, at: usize) -> bool {
        if self.tokens.get(at).map(|t| t.text) != Some("(") {
            return false;
        }
        let mut depth = 0usize;
        let mut boolean = false;
        for token in &self.tokens[at..] {
            match token.text {
                "(" => depth += 1,
                ")" => {
                    depth -= 1;
                    if depth == 0 {
                        return boolean;
                    }
                }
                "==" | "!=" | "<" | "<=" | ">" | ">=" | "&&" | "||" | "true" | "false" => {
                    boolean = true
                }
                "" => break,
                _ => {}
            }
        }
        false
    }

    fn condition(&mut self, depth: usize, minimum: u8) -> R<String> {
        if depth >= MAX_NESTING {
            return Err(self.error("condition nesting limit exceeded"));
        }
        let mut left = self.condition_atom(depth)?;
        loop {
            let op = self.peek();
            let priority = match op {
                "||" => 1,
                "&&" => 2,
                _ => break,
            };
            if priority < minimum {
                break;
            }
            self.at += 1;
            let right = self.condition(depth + 1, priority + 1)?;
            if left.len() + right.len() + 8 > MAX_SOURCE {
                return Err(self.error("translated condition exceeds limit"));
            }
            left = format!("({left}) {op} ({right})");
        }
        Ok(left)
    }

    fn condition_atom(&mut self, depth: usize) -> R<String> {
        if depth >= MAX_NESTING {
            return Err(self.error("condition nesting limit exceeded"));
        }
        let mut group_at = self.at;
        while self.tokens.get(group_at).map(|t| t.text) == Some("!") {
            group_at += 1;
        }
        let bool_literal = matches!(
            self.tokens.get(group_at).map(|t| t.text),
            Some("true" | "false")
        );
        if group_at != self.at && (bool_literal || self.boolean_group(group_at)) {
            // Rust ! applied to a bool literal/group is logical; !x on an i64 is
            // still ordinary bitwise not in the existing integer parser.
            self.at += 1;
            let child = self.condition_atom(depth + 1)?;
            if child.len() + 3 > MAX_SOURCE {
                return Err(self.error("translated condition exceeds limit"));
            }
            return Ok(format!("!({child})"));
        }
        if matches!(self.peek(), "true" | "false") {
            let value = self.peek().to_owned();
            self.at += 1;
            return Ok(value);
        }
        if self.boolean_group(self.at) {
            self.need("(")?;
            let child = self.condition(depth + 1, 1)?;
            self.need(")")?;
            return Ok(format!("({child})"));
        }
        let left = self.bitwise(depth, 1)?;
        let cmp = self.peek();
        if !matches!(cmp, "==" | "!=" | "<" | "<=" | ">" | ">=") {
            return Err(self.error("condition requires an i64 comparison"));
        }
        self.at += 1;
        let right = self.bitwise(depth, 1)?;
        if left.len() + right.len() + 4 > MAX_SOURCE {
            return Err(self.error("translated condition exceeds limit"));
        }
        Ok(format!("{left} {cmp} {right}"))
    }

    fn result_expr(&mut self) -> R<String> {
        let explicit = self.eat("return");
        let value = self.expression(0)?;
        if explicit {
            self.need(";")?;
        }
        Ok(value)
    }

    fn terminal(&mut self, out: &mut String, depth: usize) -> R<()> {
        let indent = "    ".repeat(depth + 1);
        if self.eat("if") {
            if depth >= 16 {
                return Err(self.error("branch depth exceeds 16"));
            }
            let condition = self.condition(0, 1)?;
            self.need("{")?;
            out.push_str(&format!("{indent}if ({condition}) {{\n"));
            self.terminal(out, depth + 1)?;
            self.need("}")?;
            self.need("else")?;
            self.need("{")?;
            out.push_str(&format!("{indent}}} else {{\n"));
            self.terminal(out, depth + 1)?;
            self.need("}")?;
            out.push_str(&format!("{indent}}}\n"));
        } else {
            let e = self.result_expr()?;
            out.push_str(&format!("{indent}return {e};\n"));
        }
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    fn function(&mut self) -> R<String> {
        self.eat("pub");
        self.need("fn")?;
        let n = self.name()?;
        if self.funcs.len() == 128 || !self.funcs.insert(n) {
            return Err(self.error("duplicate or excessive functions"));
        }
        self.need("(")?;
        let mut decl = Vec::new();
        let mut scope = BTreeSet::new();
        if !self.eat(")") {
            loop {
                let p = self.name()?;
                if decl.len() == 16 || !scope.insert(p) {
                    return Err(self.error("duplicate or excessive parameters"));
                }
                self.bindings.insert(p);
                self.need(":")?;
                self.need("i64")?;
                decl.push(format!("int {p}"));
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
        self.need("i64")?;
        self.need("{")?;
        let mut out = format!("int {n}({}) {{\n", decl.join(", "));
        while self.eat("let") {
            let local = self.name()?;
            if !scope.insert(local) {
                return Err(self.error("shadowed or duplicate binding unsupported"));
            }
            self.bindings.insert(local);
            if self.eat(":") {
                self.need("i64")?;
            }
            self.need("=")?;
            let e = self.expression(0)?;
            self.need(";")?;
            out.push_str(&format!("    int {local} = {e};\n"));
            if out.len() > MAX_SOURCE {
                return Err(self.error("translated function exceeds limit"));
            }
        }
        self.terminal(&mut out, 0)?;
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
    };
    let mut out = String::new();
    while !p.peek().is_empty() {
        out.push_str(&p.function()?);
        if out.len() > MAX_SOURCE {
            return Err("Rust import: translated source exceeds limit".into());
        }
    }
    if p.funcs.iter().any(|f| p.bindings.contains(f)) {
        return Err("Rust import: local/parameter shadowing a function name unsupported".into());
    }
    // A chain nested inside other chains may grow the rendered tree faster
    // than source parentheses. Bound exact rendered nesting as well.
    let mut rendered_depth = 0usize;
    for b in out.bytes() {
        match b {
            b'(' => {
                rendered_depth += 1;
                if rendered_depth > MAX_TRANSLATED_DEPTH {
                    return Err("Rust import: translated expression nesting limit exceeded".into());
                }
            }
            b')' => {
                rendered_depth = rendered_depth
                    .checked_sub(1)
                    .ok_or("Rust import: invalid rendered expression balance")?;
            }
            _ => {}
        }
    }
    if rendered_depth != 0 {
        return Err("Rust import: invalid rendered expression balance".into());
    }
    genesis::lower(&out)
        .map_err(|why| format!("Rust import: DUR subset rejected translation: {why}"))?;
    Ok(out)
}
