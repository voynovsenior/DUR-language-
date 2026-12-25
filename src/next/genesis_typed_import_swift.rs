//! Strict Swift top-level Int64/Bool source-only fragment. Never executes
//! source; explicit scalar literals and static checked arithmetic witnesses.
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
        return Err("Typed Swift import: bounded ASCII source required".into());
    }
    let b = source.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();
    const OPS: &[&str] = &[
        "->", "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
        "(", ")", "{", "}", ",", ":", ";", "=", "!", "~", "-", "+", "*", "/", "%", "<", ">", "&",
        "|", "^",
    ];
    while i < b.len() {
        if matches!(b[i], b' ' | b'\t' | b'\r' | b'\n') {
            i += 1;
            continue;
        }
        let at = i;
        let rest = &source[i..];
        if ["//", "/*", "*/", "++", "--", "===", "!==", "&+", "&-", "&*"]
            .iter()
            .any(|op| rest.starts_with(*op))
        {
            return Err(format!(
                "Typed Swift import at byte {i}: unsupported comment or operator"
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
                "Typed Swift import at byte {at}: unsupported token"
            ));
        }
        if tokens.len() >= 8192 {
            return Err("Typed Swift import: token count exceeds 8192".into());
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
        "associatedtype",
        "class",
        "deinit",
        "enum",
        "extension",
        "fileprivate",
        "func",
        "import",
        "init",
        "inout",
        "internal",
        "let",
        "open",
        "operator",
        "private",
        "protocol",
        "public",
        "rethrows",
        "static",
        "struct",
        "subscript",
        "typealias",
        "var",
        "break",
        "case",
        "catch",
        "continue",
        "default",
        "defer",
        "do",
        "else",
        "fallthrough",
        "for",
        "guard",
        "if",
        "in",
        "repeat",
        "return",
        "throw",
        "switch",
        "where",
        "while",
        "Any",
        "as",
        "catch",
        "false",
        "is",
        "nil",
        "self",
        "Self",
        "super",
        "throw",
        "throws",
        "true",
        "try",
        "async",
        "await",
        "some",
        "any",
        "actor",
        "nonisolated",
        "isolated",
        "borrowing",
        "consuming",
        "sending",
        "package",
        "macro",
        "Type",
        "Protocol",
        "Int64",
        "Int",
        "UInt",
        "UInt64",
        "Bool",
        "String",
        "Double",
        "Float",
        "Never",
        "Void",
        "infix",
        "prefix",
        "postfix",
        "precedencegroup",
        "print",
        "debugPrint",
        "fatalError",
        "precondition",
        "preconditionFailure",
        "assert",
        "assertionFailure",
        "min",
        "max",
        "abs",
        "swap",
        "type",
        "MemoryLayout",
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
            "Typed Swift import at byte {}: {s}",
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
        if self.eat("Int64") {
            Ok("i64")
        } else if self.eat("Bool") {
            Ok("bool")
        } else {
            Err(self.err("explicit Int64 or Bool required"))
        }
    }
    // Swift line breaks can end an expression even before a following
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
    // Swift requires a separator between a closing block and following
    // statement on the same line. A block as the final statement
    // before its enclosing brace needs none. Do not consume a separator
    // between an if's then block and its required else.
    fn block_separator(&mut self, allow_close: bool) -> R<()> {
        if self.peek().is_empty() || (allow_close && self.peek() == "}") || self.eat(";") {
            return Ok(());
        }
        let prev = self.tokens[self.i - 1];
        let gap = &self.source[prev.offset + prev.text.len()..self.tokens[self.i].offset];
        if gap.contains(['\n', '\r']) {
            Ok(())
        } else {
            Err(self.err("Swift requires newline or ; after block before continuation"))
        }
    }
    // Swift determines operator fixity lexically from surrounding whitespace.
    // Require canonical spaces on both sides for binary/assignment operators,
    // and a left separator plus an adjacent operand for unary operators.
    fn binary_space(&self) -> R<()> {
        let t = self.tokens[self.i];
        let b = self.source.as_bytes();
        let end = t.offset + t.text.len();
        if t.offset == 0
            || !b
                .get(t.offset - 1)
                .is_some_and(|x| matches!(x, b' ' | b'\t'))
            || !b.get(end).is_some_and(|x| matches!(x, b' ' | b'\t'))
        {
            return Err(self.err("Swift binary operator requires spaces on both sides"));
        }
        Ok(())
    }
    fn prefix_op(&mut self, op: &str) -> R<bool> {
        if self.peek() != op {
            return Ok(false);
        }
        let t = self.tokens[self.i];
        let b = self.source.as_bytes();
        let end = t.offset + t.text.len();
        if t.offset == 0
            || !b.get(t.offset - 1).is_some_and(|x| {
                matches!(
                    x,
                    b' ' | b'\t' | b'\r' | b'\n' | b'(' | b'{' | b',' | b':' | b';'
                )
            })
            || b.get(end).is_none_or(|x| x.is_ascii_whitespace())
        {
            return Err(
                self.err("Swift prefix operator requires left delimiter and adjacent operand")
            );
        }
        self.i += 1;
        Ok(true)
    }
    fn literal(&mut self) -> R<String> {
        self.need("Int64")?;
        self.need("(")?;
        let d = self.peek();
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|c| c.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
            || d.parse::<i64>().is_err()
        {
            return Err(self.err("only decimal Int64(nonnegative literal fitting i64) supported; form MIN by checked subtraction"));
        }
        self.i += 1;
        self.need(")")?;
        Ok(format!("{d}i64"))
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting limit"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut count = 0;
        let mut comparison = false;
        loop {
            // Swift standard precedence: comparisons share a non-associative
            // group, |/^ share AdditionPrecedence and & shares Multiplication.
            let (prec, op) = match self.peek() {
                "||" => (1, "||"),
                "&&" => (2, "&&"),
                "==" => (3, "=="),
                "!=" => (3, "!="),
                "<" => (3, "<"),
                "<=" => (3, "<="),
                ">" => (3, ">"),
                ">=" => (3, ">="),
                "+" => (4, "+"),
                "-" => (4, "-"),
                "|" => (4, "|"),
                "^" => (4, "^"),
                "*" => (5, "*"),
                "/" => (5, "/"),
                "%" => (5, "%"),
                "&" => (5, "&"),
                _ => break,
            };
            if prec < min {
                break;
            }
            if prec == 3 {
                if comparison {
                    return Err(self.err("Swift comparison group is non-associative; parenthesize"));
                }
                comparison = true;
            }
            self.binary_space()?;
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
        if self.prefix_op("!")? {
            return Ok(format!("({} == false)", self.prefix(depth + 1)?));
        }
        if self.prefix_op("~")? {
            return Ok(format!("({} ^ -1i64)", self.prefix(depth + 1)?));
        }
        if self.prefix_op("-")? {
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
        if self.peek() == "Int64" {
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
            if matches!(self.peek(), "let" | "var") {
                if depth != 0 {
                    return Err(self.err("only initialized root local declarations supported"));
                }
                let m = if self.eat("var") {
                    "mut "
                } else {
                    self.need("let")?;
                    ""
                };
                let n = self.name()?;
                self.need(":")?;
                let ty = self.ty()?;
                if self.peek() != "=" {
                    return Err(self.err("initialized scalar local required"));
                }
                self.binary_space()?;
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
                self.block_separator(true)?;
            } else {
                let n = self.name()?;
                let op = self.peek();
                if !matches!(
                    op,
                    "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^="
                ) {
                    return Err(self.err("only explicit scalar assignment supported"));
                }
                self.binary_space()?;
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
        self.need("func")?;
        let name = self.name()?;
        self.need("(")?;
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() >= 16 {
                    return Err(self.err("parameter limit"));
                }
                self.need("_")?;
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
        self.need("->")?;
        let ret = self.ty()?;
        self.one_line(start)?;
        out.push_str(&format!("fn {name}({})->{ret} ", args.join(",")));
        self.block(out, 0)
    }
}
/// Normalize only checked scalar source; Rust witness admission validates all
/// types, static arithmetic intermediates, calls, root writes and joins before
/// the normal DUR frontend sees source. No source or target execution.
pub fn import_swift(source: &str) -> R<String> {
    let mut p = Parser {
        source,
        tokens: lex(source)?,
        i: 0,
    };
    let mut rust = String::new();
    while !p.peek().is_empty() {
        p.function(&mut rust)?;
        p.block_separator(false)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source limit"));
        }
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed Swift import: checked scalar subset rejected normalized program: {why}")
    })
}
