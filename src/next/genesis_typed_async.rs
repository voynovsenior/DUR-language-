//! Bounded structured async source profile; task names are scoped future handles.
use super::genesis_typed::{Module, ScalarType};
use super::genesis_typed_flow::{self as flow, Argument, Task};
use super::genesis_typed_parallel as par;
use super::genesis_typed_vm::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Program {
    pub tasks: Vec<Task>,
    pub names: Vec<String>,
    /// Terminal explicit await result selections; all scoped tasks are joined.
    pub awaited: Vec<usize>,
}
struct Parser<'a> {
    src: &'a str,
    cursor: usize,
}
impl<'a> Parser<'a> {
    fn error(&self, why: &str) -> String {
        format!("Genesis async source byte {}: {why}", self.cursor)
    }
    fn token(&mut self) -> Result<Option<&'a str>, String> {
        let bytes = self.src.as_bytes();
        loop {
            while bytes.get(self.cursor).is_some_and(u8::is_ascii_whitespace) {
                self.cursor += 1;
            }
            if bytes.get(self.cursor..self.cursor + 2) == Some(b"//") {
                while bytes.get(self.cursor).is_some_and(|b| *b != b'\n') {
                    self.cursor += 1;
                }
            } else {
                break;
            }
        }
        let start = self.cursor;
        let Some(c) = bytes.get(start) else {
            return Ok(None);
        };
        if b"{}(),;=".contains(c) {
            self.cursor += 1;
        } else if c.is_ascii_alphabetic() || *c == b'_' {
            self.cursor += 1;
            while bytes
                .get(self.cursor)
                .is_some_and(|b| b.is_ascii_alphanumeric() || *b == b'_')
            {
                self.cursor += 1;
            }
        } else if c.is_ascii_digit() || *c == b'-' {
            self.cursor += 1;
            while bytes.get(self.cursor).is_some_and(u8::is_ascii_digit) {
                self.cursor += 1;
            }
        } else {
            return Err(self.error("unexpected character"));
        }
        Ok(Some(&self.src[start..self.cursor]))
    }
    fn require(&mut self, expected: &str) -> Result<(), String> {
        if self.token()? == Some(expected) {
            Ok(())
        } else {
            Err(self.error(&format!("expected {expected}")))
        }
    }
    fn identifier(&mut self) -> Result<&'a str, String> {
        let s = self
            .token()?
            .ok_or_else(|| self.error("expected identifier"))?;
        if s.len() > 128
            || !s
                .as_bytes()
                .first()
                .is_some_and(|b| b.is_ascii_alphabetic() || *b == b'_')
            || [
                "async", "flow", "spawn", "await", "int", "bool", "true", "false",
            ]
            .contains(&s)
        {
            return Err(self.error("invalid or reserved identifier"));
        }
        Ok(s)
    }
}

/// Type-check the declared future result and every argument before execution.
/// No implicit waits, coercion, forward references, mutation or detached tasks.
pub fn lower(module: &Module, source: &str) -> Result<Program, String> {
    if source.len() > 16384 || !source.is_ascii() {
        return Err("Genesis async source requires at most 16384 ASCII bytes".into());
    }
    module.validate()?;
    let mut p = Parser {
        src: source,
        cursor: 0,
    };
    p.require("async")?;
    p.require("flow")?;
    p.require("{")?;
    let mut tasks = Vec::new();
    let mut names = Vec::new();
    let mut indices = BTreeMap::new();
    let mut selected = Vec::new();
    let mut observed = BTreeSet::new();
    let mut terminal = false;
    loop {
        let tok = p.token()?.ok_or_else(|| p.error("missing closing brace"))?;
        if tok == "}" {
            break;
        }
        if tok == "await" {
            terminal = true;
            let name = p.identifier()?;
            let index = *indices.get(name).ok_or_else(|| p.error("unknown future"))?;
            if selected.contains(&index) {
                return Err(p.error("duplicate terminal await"));
            }
            selected.push(index);
            observed.insert(index);
            p.require(";")?;
            continue;
        }
        if terminal {
            return Err(p.error("spawn after terminal await"));
        }
        if tasks.len() >= par::MAX_JOBS {
            return Err(p.error("task limit exceeds 64"));
        }
        let ty = match tok {
            "int" => ScalarType::Int,
            "bool" => ScalarType::Bool,
            _ => return Err(p.error("expected explicit int/bool future result type or await")),
        };
        let name = p.identifier()?;
        if indices.contains_key(name) {
            return Err(p.error("duplicate future"));
        }
        p.require("=")?;
        p.require("spawn")?;
        let function = p.identifier()?;
        let f = module
            .functions
            .iter()
            .find(|f| f.name == function)
            .ok_or_else(|| p.error("unknown function"))?;
        if f.ret != ty {
            return Err(p.error("declared future result type mismatch"));
        }
        p.require("(")?;
        let mut args = Vec::new();
        let mut next = p
            .token()?
            .ok_or_else(|| p.error("expected argument or closing parenthesis"))?;
        if next != ")" {
            loop {
                if args.len() >= 16 {
                    return Err(p.error("argument limit exceeds 16"));
                }
                let arg = match next {
                    "await" => {
                        let dep = p.identifier()?;
                        let index = *indices.get(dep).ok_or_else(|| {
                            p.error("await requires a previously declared future")
                        })?;
                        observed.insert(index);
                        Argument::ResultOf(index)
                    }
                    "true" => Argument::Literal(Value::Bool(true)),
                    "false" => Argument::Literal(Value::Bool(false)),
                    n => {
                        let v = n.parse::<i64>().map_err(|_| {
                            p.error("argument requires canonical i64, bool or explicit await")
                        })?;
                        if v.to_string() != n {
                            return Err(p.error("noncanonical i64 argument"));
                        }
                        Argument::Literal(Value::Int(v))
                    }
                };
                args.push(arg);
                match p.token()? {
                    Some(")") => break,
                    Some(",") => {
                        next = p.token()?.ok_or_else(|| p.error("missing argument"))?;
                    }
                    _ => return Err(p.error("expected comma or closing parenthesis")),
                }
            }
        }
        p.require(";")?;
        indices.insert(name, tasks.len());
        names.push(name.to_owned());
        tasks.push(Task {
            function: function.to_owned(),
            args,
        });
    }
    if p.token()?.is_some() {
        return Err(p.error("unexpected trailing token"));
    }
    if selected.is_empty() || observed.len() != tasks.len() {
        return Err(p.error("all futures must be awaited by a dependent spawn or terminal await"));
    }
    // Shared typed validation of the actual graph, with full maximum resource
    // admission; execution may use stricter user-specified caps.
    flow::validate(
        module,
        &tasks,
        par::MAX_WORKERS,
        par::MAX_JOB_FUEL,
        par::MAX_JOB_SLOTS,
    )?;
    Ok(Program {
        tasks,
        names,
        awaited: selected,
    })
}

/// Deterministic canonical DURFLOW 1 output for the already validated graph.
/// Future names and terminal await selections are source-only report metadata.
pub fn encode(program: &Program) -> String {
    let mut out = String::from("DURFLOW 1\n");
    for t in &program.tasks {
        let _ = write!(out, "job {}", t.function);
        for arg in &t.args {
            match arg {
                Argument::Literal(Value::Int(n)) => {
                    let _ = write!(out, " {n}");
                }
                Argument::Literal(Value::Bool(b)) => {
                    let _ = write!(out, " {b}");
                }
                Argument::ResultOf(index) => {
                    let _ = write!(out, " @{index}");
                }
            }
        }
        out.push('\n');
    }
    out
}
