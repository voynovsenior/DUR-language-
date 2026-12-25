//! Strict annotated JavaScript BigInt/Bool source-only fragment. Never executes input.
//! Parse JavaScript precedence before handing exact parenthesized expressions to
//! the existing checked witness/type admission. JS truthiness/coercion is refused.
use super::genesis_typed_import_rust;
type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}
fn lex(s: &str) -> R<Vec<Token<'_>>> {
    if s.len() > LIMIT || !s.is_ascii() {
        return Err("Typed JS import: ASCII source <=65536 bytes required".into());
    }
    let b = s.as_bytes();
    let mut i = 0;
    let mut v = Vec::new();
    let mut in_doc = false;
    const OPS: &[&str] = &[
        ">>>=", "===", "!==", "**=", "<<=", ">>=", ">>>", "&&=", "||=", "??=", "/**", "*/", "==",
        "!=", "++", "--", "**", "=>", "??", "?.", "&&", "||", "<=", ">=", "<<", ">>", "+=", "-=",
        "*=", "/=", "%=", "&=", "|=", "^=", "(", ")", "{", "}", ",", ";", "@", "=", "!", "~", "-",
        "+", "*", "/", "%", "&", "|", "^", "<", ">",
    ];
    while i < b.len() {
        if matches!(b[i], b' ' | b'\t' | b'\r' | b'\n') {
            i += 1;
            continue;
        }
        if s[i..].starts_with("//") {
            if in_doc {
                return Err(format!(
                    "Typed JS import at byte {i}: line comment inside canonical JSDoc unsupported"
                ));
            }
            while i < b.len() && !matches!(b[i], b'\r' | b'\n') {
                i += 1;
            }
            continue;
        }
        let at = i;
        if s[i..].starts_with("/**") {
            if in_doc {
                return Err(format!(
                    "Typed JS import at byte {i}: nested JSDoc unsupported"
                ));
            }
            in_doc = true;
        } else if s[i..].starts_with("*/") {
            if !in_doc {
                return Err(format!("Typed JS import at byte {i}: stray comment end"));
            }
            in_doc = false;
        } else if s[i..].starts_with("/*") {
            return Err(format!(
                "Typed JS import at byte {i}: noncanonical block comment unsupported"
            ));
        }
        if b[i].is_ascii_alphanumeric() || b[i] == b'_' {
            i += 1;
            while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') {
                i += 1;
            }
        } else if let Some(op) = OPS.iter().find(|op| s[i..].starts_with(**op)) {
            i += op.len();
        } else {
            return Err(format!("Typed JS import at byte {at}: unsupported token"));
        }
        if v.len() >= 8192 {
            return Err("Typed JS import: token count exceeds 8192".into());
        }
        v.push(Token {
            text: &s[at..i],
            offset: at,
        });
    }
    if in_doc {
        return Err("Typed JS import: unterminated JSDoc".into());
    }
    v.push(Token {
        text: "",
        offset: s.len(),
    });
    Ok(v)
}
fn name_ok(s: &str) -> bool {
    const RESERVED: &[&str] = &[
        "arguments",
        "eval",
        "await",
        "break",
        "case",
        "catch",
        "class",
        "const",
        "continue",
        "debugger",
        "default",
        "delete",
        "do",
        "else",
        "enum",
        "export",
        "extends",
        "false",
        "finally",
        "for",
        "function",
        "if",
        "implements",
        "import",
        "in",
        "instanceof",
        "interface",
        "let",
        "new",
        "null",
        "package",
        "private",
        "protected",
        "public",
        "return",
        "static",
        "super",
        "switch",
        "this",
        "throw",
        "true",
        "try",
        "typeof",
        "var",
        "void",
        "while",
        "with",
        "yield",
        "undefined",
        "NaN",
        "Infinity",
        "bigint",
        "boolean",
        "i64",
        "bool",
        "fn",
        "mut",
    ];
    !s.is_empty()
        && s.len() <= 128
        && !RESERVED.contains(&s)
        && s.as_bytes()[0].is_ascii_alphabetic()
        && s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
}
struct Parser<'a> {
    s: &'a str,
    t: Vec<Token<'a>>,
    i: usize,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.t[self.i].text
    }
    fn err(&self, s: &str) -> String {
        format!("Typed JS import at byte {}: {s}", self.t[self.i].offset)
    }
    fn eat(&mut self, s: &str) -> bool {
        if self.peek() == s {
            self.i += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, s: &str) -> R<()> {
        if self.eat(s) {
            Ok(())
        } else {
            Err(self.err(&format!("expected {s:?}")))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        let n = self.peek();
        if !name_ok(n) {
            return Err(self.err("expected nonreserved simple identifier"));
        }
        self.i += 1;
        Ok(n)
    }
    fn ty(&mut self) -> R<&'static str> {
        self.need("{")?;
        let k = if self.eat("bigint") {
            "i64"
        } else if self.eat("boolean") {
            "bool"
        } else {
            return Err(self.err("JSDoc scalar type must be bigint or boolean"));
        };
        self.need("}")?;
        Ok(k)
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting exceeds 24"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut n = 0;
        loop {
            let op = self.peek();
            let (p, r) = match op {
                "||" => (1, "||"),
                "&&" => (2, "&&"),
                "|" => (3, "|"),
                "^" => (4, "^"),
                "&" => (5, "&"),
                "===" => (6, "=="),
                "!==" => (6, "!="),
                "<" => (7, "<"),
                "<=" => (7, "<="),
                ">" => (7, ">"),
                ">=" => (7, ">="),
                "<<" => (8, "<<"),
                ">>" => (8, ">>"),
                "+" => (9, "+"),
                "-" => (9, "-"),
                "*" => (10, "*"),
                "/" => (10, "/"),
                "%" => (10, "%"),
                _ => break,
            };
            if p < min {
                break;
            }
            self.i += 1;
            n += 1;
            if n + depth >= 24 {
                return Err(self.err("expression chain exceeds 24"));
            }
            let b = self.expression(p + 1, depth + 1)?;
            a = format!("({a} {r} {b})");
            if a.len() > LIMIT {
                return Err(self.err("translated expression too large"));
            }
        }
        Ok(a)
    }
    fn prefix(&mut self, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("prefix nesting exceeds 24"));
        }
        // Force JS operand type rather than Rust's overloaded unary !.
        if self.eat("!") {
            return Ok(format!("({} == false)", self.prefix(depth + 1)?));
        }
        if self.eat("~") {
            return Ok(format!("({} ^ -1i64)", self.prefix(depth + 1)?));
        }
        if self.eat("-") {
            if self
                .peek()
                .as_bytes()
                .first()
                .is_some_and(u8::is_ascii_digit)
            {
                return Ok(format!("-{}", self.literal()?));
            }
            return Ok(format!("(-{})", self.prefix(depth + 1)?));
        }
        if self.eat("(") {
            let a = self.expression(1, depth + 1)?;
            self.need(")")?;
            return Ok(format!("({a})"));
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
            .is_some_and(u8::is_ascii_digit)
        {
            return self.literal();
        }
        let name = self.name()?;
        if !self.eat("(") {
            return Ok(name.into());
        }
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() >= 16 {
                    return Err(self.err("too many arguments"));
                }
                args.push(self.expression(1, depth + 1)?);
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        Ok(format!("{name}({})", args.join(",")))
    }
    fn literal(&mut self) -> R<String> {
        let tok = self.peek();
        let d = tok
            .strip_suffix('n')
            .ok_or_else(|| self.err("only decimal BigInt literals with n suffix supported"))?;
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|b| b.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
        {
            return Err(self.err("noncanonical decimal BigInt literal"));
        }
        self.i += 1;
        Ok(format!("{d}i64"))
    }
    fn block(&mut self, out: &mut String, depth: usize) -> R<()> {
        if depth > 16 {
            return Err(self.err("block nesting exceeds 16"));
        }
        self.need("{")?;
        out.push_str("{\n");
        while !self.eat("}") {
            if self.peek().is_empty() {
                return Err(self.err("unterminated block"));
            }
            if self.eat("/**") {
                if depth != 0 {
                    return Err(self.err("only root local declarations supported"));
                }
                self.need("@")?;
                self.need("type")?;
                let ty = self.ty()?;
                self.need("*/")?;
                let m = if self.eat("let") {
                    "mut "
                } else {
                    self.need("const")?;
                    ""
                };
                let n = self.name()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("let {m}{n}:{ty}={e};\n"));
            } else if self.eat("return") {
                let prev = self.t[self.i - 1];
                let gap = &self.s[prev.offset + prev.text.len()..self.t[self.i].offset];
                if gap.contains(['\n', '\r']) {
                    return Err(
                        self.err("line terminator after return would alter JS ASI semantics")
                    );
                }
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("return {e};\n"));
            } else if self.eat("if") {
                self.need("(")?;
                let e = self.expression(1, 0)?;
                self.need(")")?;
                out.push_str(&format!("if ({e}) "));
                self.block(out, depth + 1)?;
                self.need("else")?;
                out.push_str("else ");
                self.block(out, depth + 1)?;
            } else {
                let n = self.name()?;
                let op = self.peek();
                if !matches!(
                    op,
                    "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^=" | "<<=" | ">>="
                ) {
                    return Err(self.err("only explicit root scalar assignment allowed"));
                }
                self.i += 1;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("{n} {op} {e};\n"));
            }
            if out.len() > LIMIT {
                return Err(self.err("translated source exceeds limit"));
            }
        }
        out.push_str("}\n");
        Ok(())
    }
    fn function(&mut self, out: &mut String) -> R<()> {
        self.need("/**")?;
        let mut params = Vec::new();
        self.need("@")?;
        while self.eat("param") {
            if params.len() >= 16 {
                return Err(self.err("too many parameters"));
            }
            let t = self.ty()?;
            let n = self.name()?;
            params.push((n, t));
            self.need("@")?;
        }
        self.need("returns")?;
        let ret = self.ty()?;
        self.need("*/")?;
        self.need("function")?;
        let name = self.name()?;
        self.need("(")?;
        let mut p = Vec::new();
        for (i, (n, t)) in params.iter().enumerate() {
            if i > 0 {
                self.need(",")?;
            }
            if self.name()? != *n {
                return Err(self.err("parameter names/order must match JSDoc"));
            }
            p.push(format!("{n}:{t}"));
        }
        self.need(")")?;
        out.push_str(&format!("fn {name}({})->{ret} ", p.join(",")));
        self.block(out, 0)
    }
}
/// Accept only canonical annotations and checked, explicit scalar code. All
/// arguments and returns are in the declared i64/Bool domain, not arbitrary JS.
pub fn import_js(source: &str) -> R<String> {
    let mut p = Parser {
        s: source,
        t: lex(source)?,
        i: 0,
    };
    let mut rust = String::new();
    while !p.peek().is_empty() {
        p.function(&mut rust)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source too large"));
        }
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed JS import: checked scalar subset rejected normalized program: {why}")
    })
}
