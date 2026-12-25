//! Strict Kotlin top-level Long/Boolean source-only fragment. Never executes
//! source or admits Kotlin wrapping arithmetic without static witnesses.
use super::genesis_typed_import_rust;
type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}
fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > LIMIT || !source.is_ascii() {
        return Err("Typed Kotlin import: bounded ASCII source required".into());
    }
    let b = source.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();
    const OPS: &[&str] = &[
        "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "(", ")", "{", "}", ",",
        ":", ";", "=", "!", "-", "+", "*", "/", "%", "<", ">",
    ];
    while i < b.len() {
        if matches!(b[i], b' ' | b'\t' | b'\r' | b'\n') {
            i += 1;
            continue;
        }
        let at = i;
        let rest = &source[i..];
        if ["//", "/*", "*/", "++", "--", "===", "!=="]
            .iter()
            .any(|op| rest.starts_with(*op))
        {
            return Err(format!(
                "Typed Kotlin import at byte {i}: unsupported comment or operator"
            ));
        }
        if b[i].is_ascii_alphanumeric() || b[i] == b'_' {
            i += 1;
            while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') {
                i += 1;
            }
        } else if let Some(op) = OPS.iter().find(|op| rest.starts_with(**op)) {
            i += op.len();
        } else {
            return Err(format!(
                "Typed Kotlin import at byte {at}: unsupported token"
            ));
        }
        if tokens.len() >= 8192 {
            return Err("Typed Kotlin import: token count exceeds 8192".into());
        }
        tokens.push(Token {
            text: &source[at..i],
            offset: at,
        });
    }
    tokens.push(Token {
        text: "",
        offset: source.len(),
    });
    Ok(tokens)
}
fn name_ok(n: &str) -> bool {
    const RESERVED: &[&str] = &[
        "as",
        "break",
        "class",
        "continue",
        "do",
        "else",
        "false",
        "for",
        "fun",
        "if",
        "in",
        "interface",
        "is",
        "null",
        "object",
        "package",
        "return",
        "super",
        "this",
        "throw",
        "true",
        "try",
        "typealias",
        "typeof",
        "val",
        "var",
        "when",
        "while",
        "by",
        "catch",
        "constructor",
        "delegate",
        "dynamic",
        "field",
        "file",
        "finally",
        "get",
        "import",
        "init",
        "param",
        "property",
        "receiver",
        "set",
        "setparam",
        "where",
        "actual",
        "abstract",
        "annotation",
        "companion",
        "crossinline",
        "data",
        "enum",
        "expect",
        "external",
        "final",
        "infix",
        "inline",
        "inner",
        "internal",
        "lateinit",
        "noinline",
        "open",
        "operator",
        "out",
        "override",
        "private",
        "protected",
        "public",
        "reified",
        "sealed",
        "suspend",
        "tailrec",
        "vararg",
        "value",
        "context",
        "Long",
        "Boolean",
        "Int",
        "Unit",
        "Any",
        "Nothing",
        "String",
        "Char",
        "Number",
        "and",
        "or",
        "xor",
        "shl",
        "shr",
        "ushr",
        "inv",
    ];
    !n.is_empty()
        && n.len() <= 128
        && n.as_bytes()[0].is_ascii_alphabetic()
        && n.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        && !RESERVED.contains(&n)
}
struct Parser<'a> {
    source: &'a str,
    tokens: Vec<Token<'a>>,
    i: usize,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.i].text
    }
    fn err(&self, s: &str) -> String {
        format!(
            "Typed Kotlin import at byte {}: {s}",
            self.tokens[self.i].offset
        )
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
            return Err(self.err("expected nonreserved identifier"));
        }
        self.i += 1;
        Ok(n)
    }
    fn ty(&mut self) -> R<&'static str> {
        if self.eat("Long") {
            Ok("i64")
        } else if self.eat("Boolean") {
            Ok("bool")
        } else {
            Err(self.err("explicit Long or Boolean required"))
        }
    }
    // Kotlin line breaks can end an expression even before a following
    // operator. Refuse rather than flatten a potentially different parse.
    fn one_line(&self, start: usize) -> R<()> {
        let end = self.tokens[self.i - 1];
        if self.source[self.tokens[start].offset..end.offset + end.text.len()]
            .contains(['\n', '\r'])
        {
            Err(self.err(
                "same-line header, condition or semicolon-terminated simple statement required",
            ))
        } else {
            Ok(())
        }
    }
    // Kotlin requires a separator between a closing block and following
    // statement on the same line. A block as the final statement
    // before its enclosing brace needs none. Do not consume a separator
    // between an if's then block and its required else.
    fn block_separator(&mut self) -> R<()> {
        if self.peek().is_empty() || self.peek() == "}" || self.eat(";") {
            return Ok(());
        }
        let prev = self.tokens[self.i - 1];
        let gap = &self.source[prev.offset + prev.text.len()..self.tokens[self.i].offset];
        if gap.contains(['\n', '\r']) {
            Ok(())
        } else {
            Err(self.err("Kotlin requires newline or ; after block before continuation"))
        }
    }
    fn literal(&mut self) -> R<String> {
        let s = self.peek();
        let d = s
            .strip_suffix('L')
            .ok_or_else(|| self.err("only decimal uppercase-L Long literals"))?;
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|c| c.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
            || d.parse::<i64>().is_err()
        {
            return Err(
                self.err("Long literal magnitude must fit i64; form MIN by checked subtraction")
            );
        }
        self.i += 1;
        Ok(format!("{d}i64"))
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting limit"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut count = 0;
        loop {
            // Kotlin infix functions have one precedence level; preserve
            // left associativity, not Rust's separate &,^,| precedence.
            let (prec, op) = match self.peek() {
                "||" => (1, "||"),
                "&&" => (2, "&&"),
                "==" => (3, "=="),
                "!=" => (3, "!="),
                "<" => (4, "<"),
                "<=" => (4, "<="),
                ">" => (4, ">"),
                ">=" => (4, ">="),
                "and" => (5, "&"),
                "or" => (5, "|"),
                "xor" => (5, "^"),
                "+" => (6, "+"),
                "-" => (6, "-"),
                "*" => (7, "*"),
                "/" => (7, "/"),
                "%" => (7, "%"),
                _ => break,
            };
            if prec < min {
                break;
            }
            self.i += 1;
            count += 1;
            if count + depth >= 24 {
                return Err(self.err("expression chain limit"));
            }
            let b = self.expression(prec + 1, depth + 1)?;
            a = format!("({a} {op} {b})");
            if a.len() > LIMIT {
                return Err(self.err("rendered expression limit"));
            }
        }
        Ok(a)
    }
    fn prefix(&mut self, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("prefix nesting limit"));
        }
        if self.eat("!") {
            return Ok(format!("({} == false)", self.prefix(depth + 1)?));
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
                    return Err(self.err("argument limit"));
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
    fn block(&mut self, out: &mut String, depth: usize) -> R<()> {
        if depth > 16 {
            return Err(self.err("block nesting limit"));
        }
        self.need("{")?;
        out.push_str("{\n");
        while !self.eat("}") {
            if self.peek().is_empty() {
                return Err(self.err("unterminated block"));
            }
            let start = self.i;
            if matches!(self.peek(), "val" | "var") {
                if depth != 0 {
                    return Err(self.err("only initialized root local declarations supported"));
                }
                let m = if self.eat("var") {
                    "mut "
                } else {
                    self.need("val")?;
                    ""
                };
                let n = self.name()?;
                self.need(":")?;
                let ty = self.ty()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                self.one_line(start)?;
                out.push_str(&format!("let {m}{n}:{ty}={e};\n"));
            } else if self.eat("return") {
                let e = self.expression(1, 0)?;
                self.need(";")?;
                self.one_line(start)?;
                out.push_str(&format!("return {e};\n"));
            } else if self.eat("if") {
                self.need("(")?;
                let e = self.expression(1, 0)?;
                self.need(")")?;
                self.one_line(start)?;
                out.push_str(&format!("if ({e}) "));
                self.block(out, depth + 1)?;
                self.need("else")?;
                out.push_str("else ");
                self.block(out, depth + 1)?;
                self.block_separator()?;
            } else {
                let n = self.name()?;
                let op = self.peek();
                if !matches!(op, "=" | "+=" | "-=" | "*=" | "/=" | "%=") {
                    return Err(self.err("only explicit scalar assignment supported"));
                }
                self.i += 1;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                self.one_line(start)?;
                out.push_str(&format!("{n} {op} {e};\n"));
            }
            if out.len() > LIMIT {
                return Err(self.err("translated source size limit"));
            }
        }
        out.push_str("}\n");
        Ok(())
    }
    fn function(&mut self, out: &mut String) -> R<()> {
        let start = self.i;
        self.need("fun")?;
        let name = self.name()?;
        self.need("(")?;
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() >= 16 {
                    return Err(self.err("parameter limit"));
                }
                let n = self.name()?;
                self.need(":")?;
                let t = self.ty()?;
                args.push(format!("{n}:{t}"));
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        self.need(":")?;
        let ret = self.ty()?;
        self.one_line(start)?;
        out.push_str(&format!("fn {name}({})->{ret} ", args.join(",")));
        self.block(out, 0)
    }
}
/// Normalize only checked scalar source; Rust witness admission validates all
/// types, static arithmetic intermediates, calls, root writes and joins before
/// the normal DUR frontend sees source. No source or target execution.
pub fn import_kotlin(source: &str) -> R<String> {
    let mut p = Parser {
        source,
        tokens: lex(source)?,
        i: 0,
    };
    let mut rust = String::new();
    while !p.peek().is_empty() {
        p.function(&mut rust)?;
        // Kotlin top-level declarations may be adjacent without a newline.
        // An optional semicolon is also valid at this boundary.
        p.eat(";");
        if rust.len() > LIMIT {
            return Err(p.err("translated source limit"));
        }
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed Kotlin import: checked scalar subset rejected normalized program: {why}")
    })
}
