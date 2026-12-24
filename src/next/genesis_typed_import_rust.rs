//! Strict source-only Rust Bool/i64 fragment. No execution of input.
//! The fragment entrypoint is not a Rust executable main signature.
use super::genesis_typed;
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
        } else if matches!(
            bytes.get(at..at + 2),
            Some(b"->" | b"==" | b"!=" | b"&&" | b"||")
        ) {
            at += 2;
        } else if b"(){}:,;=-!".contains(&ch) {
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
    fn ty(&mut self) -> R<&'static str> {
        if self.eat("i64") {
            Ok("int")
        } else if self.eat("bool") {
            Ok("bool")
        } else {
            Err(self.error("expected explicit i64 or bool type"))
        }
    }

    // Rust precedence: prefix !, equality, lazy &&, lazy ||. Only
    // terminal conditions/returns can opt in to a logical tree.
    // These output strings contain no comments, strings or source-controlled
    // punctuation except grammar tokens, so lazy token detection is exact.
    fn has_lazy(expression: &str) -> bool {
        expression.contains("&&") || expression.contains("||")
    }

    fn expression(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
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
            lhs = format!("({lhs} || {rhs})");
        }
        Ok(lhs)
    }

    fn logical_and(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        let mut lhs = self.comparison(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("&&") {
            count += 1;
            if depth + count >= MAX_NESTING {
                return Err(self.error("logical chain limit exceeded"));
            }
            let rhs = self.comparison(depth, allow_lazy)?;
            lhs = format!("({lhs} && {rhs})");
        }
        Ok(lhs)
    }

    fn comparison(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        let lhs = self.prefix(depth, allow_lazy)?;
        if matches!(self.peek(), "==" | "!=") {
            let op = self.peek();
            self.at += 1;
            let rhs = self.prefix(depth, allow_lazy)?;
            if matches!(self.peek(), "==" | "!=") {
                return Err(self.error("unparenthesized comparison chain unsupported"));
            }
            if Self::has_lazy(&lhs) || Self::has_lazy(&rhs) {
                return Err(self.error("lazy logical expression cannot be a comparison operand"));
            }
            return Ok(format!("({lhs} {op} {rhs})"));
        }
        Ok(lhs)
    }

    fn prefix(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        if depth >= MAX_NESTING {
            return Err(self.error("expression nesting limit exceeded"));
        }
        if self.eat("!") {
            let child = self.prefix(depth + 1, allow_lazy)?;
            return Ok(format!("(!{child})"));
        }
        if self.eat("-") {
            return self.literal(true).map(|value| format!("({value})"));
        }
        if self.eat("(") {
            let e = self.expression(depth + 1, allow_lazy)?;
            self.need(")")?;
            return Ok(format!("({e})"));
        }
        if self.eat("true") {
            return Ok("true".into());
        }
        if self.eat("false") {
            return Ok("false".into());
        }
        if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_digit())
        {
            return self.literal(false);
        }
        let n = self.name()?;
        if !self.eat("(") {
            return Ok(n.to_owned());
        }
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() == 16 {
                    return Err(self.error("too many arguments"));
                }
                args.push(self.expression(depth + 1, false)?);
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
                if self.eat(")") {
                    break;
                }
            }
        }
        Ok(format!("{n}({})", args.join(", ")))
    }

    fn result_expr(&mut self, ret: &str) -> R<String> {
        let explicit = self.eat("return");
        let value = self.expression(0, ret == "bool")?;
        if explicit {
            self.need(";")?;
        }
        Ok(value)
    }

    fn terminal(&mut self, out: &mut String, depth: usize, ret: &str) -> R<()> {
        let indent = "    ".repeat(depth + 1);
        if self.eat("if") {
            if depth >= 16 {
                return Err(self.error("branch depth exceeds 16"));
            }
            let condition = self.expression(0, true)?;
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

    fn function(&mut self) -> R<String> {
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
                let ty = self.ty()?;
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
        while self.eat("let") {
            let local = self.name()?;
            if !scope.insert(local) {
                return Err(self.error("shadowed or duplicate binding unsupported"));
            }
            self.bindings.insert(local);
            self.need(":")?;
            let ty = self.ty()?;
            self.need("=")?;
            let e = self.expression(0, false)?;
            self.need(";")?;
            out.push_str(&format!("    {ty} {local} = {e};\n"));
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
    };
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
