//! Signatures and pure expression bodies for bounded transaction helpers.
use super::{Error, Expr, Kind, Node, Parser};
use crate::check::RESERVED;
use std::collections::BTreeSet;

const MAX_HELPERS: usize = 16;
pub(super) const MAX_HELPER_PARAMS: usize = 8;
const MAX_HELPER_NODES: usize = 128;
const MAX_CALL_DEPTH: usize = 8;
const MAX_EXPANDED_WORK: usize = 1024;

pub(crate) struct PureHelper {
    pub name: String,
    pub params: Vec<String>,
    pub nodes: Vec<Node>,
    pub transitive_work: usize,
}

#[derive(Clone, Copy)]
struct Summary {
    depth: usize,
    work: usize,
}

fn summarize(
    index: usize,
    helpers: &[PureHelper],
    active: &mut [bool],
    summaries: &mut [Option<Summary>],
) -> Result<Summary, Error> {
    if let Some(summary) = summaries[index] {
        return Ok(summary);
    }
    active[index] = true;
    let helper = &helpers[index];
    let mut result = Summary {
        depth: 1,
        work: helper.nodes.len(),
    };
    for node in &helper.nodes {
        let Expr::Call(name, operands) = &node.expr else {
            continue;
        };
        let target = helpers
            .iter()
            .position(|helper| helper.name == *name)
            .ok_or(Error::new(node.offset, "unknown transaction helper"))?;
        if operands.len() != helpers[target].params.len() {
            return Err(Error::new(
                node.offset,
                "wrong transaction helper argument count",
            ));
        }
        if active[target] {
            return Err(Error::new(node.offset, "recursive transaction helper call"));
        }
        let callee = summarize(target, helpers, active, summaries)?;
        result.depth = result.depth.max(1 + callee.depth);
        if result.depth > MAX_CALL_DEPTH {
            return Err(Error::new(
                node.offset,
                "transaction helper call depth limit",
            ));
        }
        result.work += callee.work; // each term is already bounded, check after each call site.
        if result.work > MAX_EXPANDED_WORK {
            return Err(Error::new(
                node.offset,
                "transaction helper expansion limit",
            ));
        }
    }
    active[index] = false;
    summaries[index] = Some(result);
    Ok(result)
}

impl Parser<'_> {
    pub(super) fn pure_helpers(&mut self) -> Result<Vec<PureHelper>, Error> {
        let mut helpers = Vec::new();
        let mut names = BTreeSet::new();
        while matches!(&self.peek()?.kind, Kind::Name(name) if name == "pure") {
            if helpers.len() >= MAX_HELPERS {
                return Err(Error::new(
                    self.peek()?.offset,
                    "transaction helper count limit",
                ));
            }
            self.take()?;
            self.ty()?;
            let token = self.take()?;
            let Kind::Name(name) = token.kind else {
                return Err(Error::new(token.offset, "expected transaction helper name"));
            };
            if RESERVED.split_whitespace().any(|reserved| reserved == name)
                || !names.insert(name.clone())
            {
                return Err(Error::new(
                    token.offset,
                    "reserved or duplicate helper name",
                ));
            }
            self.sym(b'(')?;
            let mut params = Vec::new();
            if self.peek()?.kind != Kind::Symbol(b')') {
                loop {
                    if params.len() >= MAX_HELPER_PARAMS {
                        return Err(Error::new(
                            self.peek()?.offset,
                            "transaction helper parameter limit",
                        ));
                    }
                    self.ty()?;
                    let param = self.take()?;
                    let Kind::Name(param_name) = param.kind else {
                        return Err(Error::new(param.offset, "expected helper parameter name"));
                    };
                    if RESERVED
                        .split_whitespace()
                        .any(|reserved| reserved == param_name)
                        || params.contains(&param_name)
                    {
                        return Err(Error::new(
                            param.offset,
                            "reserved or duplicate helper parameter",
                        ));
                    }
                    params.push(param_name);
                    if self.peek()?.kind != Kind::Symbol(b',') {
                        break;
                    }
                    self.take()?;
                }
            }
            self.sym(b')')?;
            self.sym(b'{')?;
            self.word("return")?;
            self.allow_calls = true;
            self.expr(0, 0)?;
            self.allow_calls = false;
            self.sym(b';')?;
            self.sym(b'}')?;
            let nodes = std::mem::take(&mut self.nodes);
            if nodes.len() > MAX_HELPER_NODES {
                return Err(Error::new(token.offset, "transaction helper body limit"));
            }
            for node in &nodes {
                if let Expr::Name(argument) = &node.expr {
                    if !params.contains(argument) {
                        return Err(Error::new(
                            node.offset,
                            "pure helper can only read its own parameters",
                        ));
                    }
                }
            }
            helpers.push(PureHelper {
                name,
                params,
                nodes,
                transitive_work: 0,
            });
        }
        let mut active = vec![false; helpers.len()];
        let mut summaries = vec![None; helpers.len()];
        for index in 0..helpers.len() {
            summarize(index, &helpers, &mut active, &mut summaries)?;
        }
        for (helper, summary) in helpers.iter_mut().zip(summaries) {
            helper.transitive_work =
                summary.expect("every helper was summarized").work - helper.nodes.len();
        }
        Ok(helpers)
    }
}
