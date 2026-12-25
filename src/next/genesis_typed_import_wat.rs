//! Bounded source-only WebAssembly text decompilation of flat pure i64 stacks.
//! No execution or metadata recovery. Only arithmetic with static checked
//! witnesses can bridge WebAssembly's wrapping and DUR's trapping semantics.
use super::genesis_typed_import_rust;
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}

fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > LIMIT || !source.is_ascii() {
        return Err("Typed WAT import: bounded ASCII source required".into());
    }
    let bytes = source.as_bytes();
    let mut at = 0;
    let mut out = Vec::new();
    while at < bytes.len() {
        if matches!(bytes[at], b' ' | b'\t' | b'\r' | b'\n') {
            at += 1;
            continue;
        }
        let start = at;
        match bytes[at] {
            b'(' | b')' => at += 1,
            b'"' => {
                at += 1;
                while at < bytes.len() && (bytes[at].is_ascii_alphanumeric() || bytes[at] == b'_') {
                    at += 1;
                }
                if bytes.get(at) != Some(&b'"') {
                    return Err(format!(
                        "Typed WAT import at byte {start}: canonical export string required"
                    ));
                }
                at += 1;
                if bytes
                    .get(at)
                    .is_some_and(|c| !matches!(c, b' ' | b'\t' | b'\r' | b'\n' | b'(' | b')'))
                {
                    return Err(format!(
                        "Typed WAT import at byte {start}: string delimiter required"
                    ));
                }
            }
            _ => {
                while at < bytes.len()
                    && !matches!(bytes[at], b' ' | b'\t' | b'\r' | b'\n' | b'(' | b')')
                {
                    if !(bytes[at].is_ascii_alphanumeric()
                        || matches!(bytes[at], b'_' | b'$' | b'.' | b'-'))
                    {
                        return Err(format!(
                            "Typed WAT import at byte {at}: unsupported token/comment"
                        ));
                    }
                    at += 1;
                }
            }
        }
        if out.len() >= 8192 {
            return Err("Typed WAT import: token count exceeds 8192".into());
        }
        out.push(Token {
            text: &source[start..at],
            offset: start,
        });
    }
    out.push(Token {
        text: "",
        offset: source.len(),
    });
    Ok(out)
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    i: usize,
    arities: BTreeMap<String, usize>,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.i].text
    }
    fn err(&self, message: &str) -> String {
        format!(
            "Typed WAT import at byte {}: {message}",
            self.tokens[self.i].offset
        )
    }
    fn eat(&mut self, value: &str) -> bool {
        if self.peek() == value {
            self.i += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, value: &str) -> R<()> {
        if self.eat(value) {
            Ok(())
        } else {
            Err(self.err(&format!("expected {value:?}")))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        let n = self
            .peek()
            .strip_prefix('$')
            .ok_or_else(|| self.err("explicit named identifier required"))?;
        if n.len() > 128
            || !n.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
            || !n.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        {
            return Err(self.err("canonical named identifier required"));
        }
        self.i += 1;
        Ok(n)
    }
    fn integer(&mut self) -> R<String> {
        let text = self.peek();
        let digits = text.strip_prefix('-').unwrap_or(text);
        if digits.is_empty()
            || digits.len() > 19
            || !digits.bytes().all(|c| c.is_ascii_digit())
            || (digits.len() > 1 && digits.starts_with('0'))
            || text == "-0"
            || text.parse::<i64>().is_err()
        {
            return Err(self.err("canonical signed decimal i64.const required"));
        }
        self.i += 1;
        Ok(format!("{text}i64"))
    }
    fn pop(&self, stack: &mut Vec<String>) -> R<String> {
        stack
            .pop()
            .ok_or_else(|| self.err("operand stack underflow"))
    }
    fn function(&mut self) -> R<String> {
        self.need("(")?;
        self.need("func")?;
        let name = self.name()?;
        if self.arities.contains_key(name) || self.arities.len() >= 128 {
            return Err(self.err("duplicate or excessive functions"));
        }
        self.need("(")?;
        self.need("export")?;
        self.need(&format!("\"{name}\""))?;
        self.need(")")?;
        let mut params = Vec::new();
        let mut unique = BTreeSet::new();
        self.need("(")?;
        while self.eat("param") {
            let p = self.name()?;
            if !unique.insert(p) || params.len() >= 16 {
                return Err(self.err("duplicate or excessive parameters"));
            }
            self.need("i64")?;
            self.need(")")?;
            params.push(p);
            self.need("(")?;
        }
        self.need("result")?;
        self.need("i64")?;
        self.need(")")?;
        let mut stack = Vec::new();
        let mut instructions = 0;
        while !self.eat(")") {
            let instruction = self.peek();
            instructions += 1;
            if instructions > 64 || instruction.is_empty() {
                return Err(self.err("unterminated function or instruction limit"));
            }
            self.i += 1;
            let value = match instruction {
                "i64.const" => self.integer()?,
                "local.get" => {
                    let p = self.name()?;
                    if !unique.contains(p) {
                        return Err(self.err("local.get must name a declared read-only parameter"));
                    }
                    p.to_owned()
                }
                "call" => {
                    let callee = self.name()?;
                    let arity = *self.arities.get(callee).ok_or_else(|| {
                        self.err("call requires previously defined scalar function")
                    })?;
                    if stack.len() < arity {
                        return Err(self.err("call stack underflow"));
                    }
                    let args = stack.split_off(stack.len() - arity);
                    format!("{callee}({})", args.join(","))
                }
                "i64.and" | "i64.or" | "i64.xor" | "i64.add" | "i64.sub" | "i64.mul"
                | "i64.div_s" | "i64.rem_s" => {
                    let rhs = self.pop(&mut stack)?;
                    let lhs = self.pop(&mut stack)?;
                    let op = match instruction {
                        "i64.and" => "&",
                        "i64.or" => "|",
                        "i64.xor" => "^",
                        "i64.add" => "+",
                        "i64.sub" => "-",
                        "i64.mul" => "*",
                        "i64.div_s" => "/",
                        "i64.rem_s" => "%",
                        _ => unreachable!(),
                    };
                    format!("({lhs} {op} {rhs})")
                }
                _ => return Err(self.err("unsupported flat i64 instruction")),
            };
            if stack.len() >= 32 || value.len() > LIMIT {
                return Err(self.err("operand stack or expression limit"));
            }
            stack.push(value);
        }
        if stack.len() != 1 {
            return Err(self.err("function must leave exactly one i64 on operand stack"));
        }
        if name == "main" && !params.is_empty() {
            return Err(self.err("main must be nullary"));
        }
        self.arities.insert(name.to_owned(), params.len());
        let params = params
            .iter()
            .map(|p| format!("{p}:i64"))
            .collect::<Vec<_>>()
            .join(",");
        Ok(format!(
            "fn {name}({params})->i64 {{ return {}; }}\n",
            stack.remove(0)
        ))
    }
}

/// Read-only named parameters, a pure acyclic call graph and no state/control
/// effects make stack-expression reconstruction faithful. The existing typed
/// witness checker rejects dynamic arithmetic, signed overflow, division by
/// zero and MIN/-1 div/rem even when WebAssembly wraps or returns zero.
pub fn import_wat(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: lex(source)?,
        i: 0,
        arities: BTreeMap::new(),
    };
    p.need("(")?;
    p.need("module")?;
    let mut rust = String::new();
    while !p.eat(")") {
        rust.push_str(&p.function()?);
        if rust.len() > LIMIT {
            return Err(p.err("translated source size limit"));
        }
    }
    if !p.peek().is_empty() || !p.arities.contains_key("main") {
        return Err(p.err("exact single module with exported main required"));
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed WAT import: checked scalar subset rejected normalized program: {why}")
    })
}
