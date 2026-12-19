//! Signatures and pure expression bodies for bounded transaction helpers.
use super::{Error, Expr, Kind, Node, Parser};
use crate::check::RESERVED;
use std::collections::BTreeSet;

const MAX_HELPERS: usize = 16;
pub(super) const MAX_HELPER_PARAMS: usize = 8;
const MAX_HELPER_NODES: usize = 128;

pub(crate) struct PureHelper {
    pub name: String,
    pub params: Vec<String>,
    pub nodes: Vec<Node>,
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
            self.expr(0, 0)?;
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
            });
        }
        Ok(helpers)
    }
}
