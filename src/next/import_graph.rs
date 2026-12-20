//! Direct package-edge admission for staged format 3 workspaces.
use super::project::redirect;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{ErrorKind, Read};
use std::path::Path;

const ENTRY: &str = "dur.imports.v1";
const MAX_PACKAGES: usize = 64;
const MAX_BYTES: usize = 512 * 1024;

fn component(word: &str) -> bool {
    (1..=64).contains(&word.len())
        && word.as_bytes()[0].is_ascii_lowercase()
        && word
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
        && !matches!(word, "con" | "nul" | "aux" | "prn")
        && !["com", "lpt"].iter().any(|prefix| {
            word.strip_prefix(prefix)
                .is_some_and(|s| s.len() == 1 && s.as_bytes()[0].is_ascii_digit())
        })
}

#[derive(PartialEq, Eq)]
pub(super) struct ImportGraph {
    root: String,
    edges: BTreeMap<String, BTreeSet<String>>,
}

impl ImportGraph {
    pub(super) fn load(root: &Path) -> Result<Option<Self>, String> {
        Self::read(&root.join(ENTRY)).map_err(|why| format!("{ENTRY}: {why}"))
    }

    fn read(path: &Path) -> Result<Option<Self>, String> {
        let metadata = match fs::symlink_metadata(path) {
            Ok(found) => found,
            Err(e) if e.kind() == ErrorKind::NotFound => return Ok(None),
            Err(e) => return Err(e.to_string()),
        };
        if !metadata.is_file() || redirect(&metadata) {
            return Err("expected regular import policy (no symlinks or reparse points)".into());
        }
        let file = fs::File::open(path).map_err(|e| e.to_string())?;
        if metadata.len() > MAX_BYTES as u64 {
            return Err("import policy size limit".into());
        }
        let mut bytes = Vec::new();
        file.take(MAX_BYTES as u64 + 1)
            .read_to_end(&mut bytes)
            .map_err(|e| e.to_string())?;
        if bytes.len() > MAX_BYTES {
            return Err("import policy size limit".into());
        }
        let text = std::str::from_utf8(&bytes).map_err(|_| "invalid import policy UTF-8")?;
        Self::parse(text).map(Some)
    }

    fn parse(text: &str) -> Result<Self, String> {
        let body = text.strip_suffix('\n').ok_or("expected terminal LF")?;
        let mut lines = body.split('\n');
        if lines.next() != Some("DUR-IMPORTS-1") {
            return Err("unsupported import policy version".into());
        }
        let root = lines
            .next()
            .filter(|s| component(s))
            .ok_or("invalid root package")?;
        let mut edges = BTreeMap::new();
        let mut previous = "";
        for line in lines {
            if edges.len() >= MAX_PACKAGES {
                return Err("import policy package limit".into());
            }
            let mut fields = line.split(' ');
            let name = fields
                .next()
                .filter(|s| component(s))
                .ok_or("invalid package name")?;
            if name <= previous {
                return Err("package rows must be sorted and unique".into());
            }
            previous = name;
            let mut dependencies = BTreeSet::new();
            let mut last = "";
            for dep in fields {
                if dependencies.len() >= MAX_PACKAGES - 1 || !component(dep) || dep <= last {
                    return Err(format!("invalid direct dependencies for {name}"));
                }
                dependencies.insert(dep.to_owned());
                last = dep;
            }
            edges.insert(name.to_owned(), dependencies);
        }
        if !edges.contains_key(root) {
            return Err("unknown root package".into());
        }
        let result = Self {
            root: root.into(),
            edges,
        };
        let mut active = Vec::new();
        let mut visited = BTreeSet::new();
        result.visit(&result.root, &mut active, &mut visited)?;
        if visited.len() != result.edges.len() {
            return Err("unreachable package rows in import policy".into());
        }
        Ok(result)
    }

    fn visit<'a>(
        &'a self,
        owner: &'a str,
        active: &mut Vec<&'a str>,
        visited: &mut BTreeSet<&'a str>,
    ) -> Result<(), String> {
        if active.contains(&owner) {
            return Err(format!("package dependency cycle through {owner}"));
        }
        if visited.contains(owner) {
            return Ok(());
        }
        let dependencies = self
            .edges
            .get(owner)
            .ok_or_else(|| format!("unknown dependency package {owner}"))?;
        active.push(owner);
        for dep in dependencies {
            self.visit(dep, active, visited)?;
        }
        active.pop();
        visited.insert(owner);
        Ok(())
    }

    fn owner<'a>(&'a self, path: Option<&'a str>) -> Result<&'a str, String> {
        let Some(path) = path else {
            return Ok(&self.root);
        };
        let mut parts = path.split('.');
        if !parts.clone().all(component) {
            return Err("locked import paths require lowercase portable identifiers".into());
        }
        if parts.next() != Some("vendor") {
            return Ok(&self.root);
        }
        let package = parts.next().ok_or("expected vendor.<package>.<module>")?;
        if parts.next().is_none() {
            return Err("expected vendor.<package>.<module>".into());
        }
        if package == self.root || !self.edges.contains_key(package) {
            return Err(format!("unknown vendored package {package}"));
        }
        Ok(package)
    }

    pub(super) fn authorize(&self, requester: Option<&str>, target: &str) -> Result<(), String> {
        let requester = self.owner(requester)?;
        let target = self.owner(Some(target))?;
        if requester != target && !self.edges[requester].contains(target) {
            return Err(format!(
                "locked import requires a direct dependency: {requester} -> {target}"
            ));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const VALID: &str = "DUR-IMPORTS-1\napp\napp calc\nbase\ncalc base\n";

    #[test]
    fn only_a_direct_edge_allows_cross_package_imports() {
        let graph = ImportGraph::parse(VALID).unwrap();
        graph.authorize(None, "local.values").unwrap();
        graph.authorize(None, "vendor.calc.lib").unwrap();
        graph
            .authorize(Some("vendor.calc.lib"), "vendor.calc.util")
            .unwrap();
        graph
            .authorize(Some("vendor.calc.lib"), "vendor.base.lib")
            .unwrap();
        for (requester, target, reason) in [
            (None, "vendor.base.lib", "app -> base"),
            (Some("vendor.calc.lib"), "app_util", "calc -> app"),
            (None, "Vendor.base.lib", "lowercase"),
            (None, "vendor.base", "vendor.<package>.<module>"),
            (None, "vendor.ghost.lib", "unknown vendored"),
        ] {
            assert!(graph
                .authorize(requester, target)
                .unwrap_err()
                .contains(reason));
        }
    }

    #[test]
    fn rejects_noncanonical_invalid_or_unreachable_graphs() {
        for (source, reason) in [
            ("DUR-IMPORTS-1\napp\napp", "terminal LF"),
            ("DUR-IMPORTS-2\napp\napp\n", "version"),
            ("DUR-IMPORTS-1\napp\napp\napp\n", "sorted and unique"),
            (
                "DUR-IMPORTS-1\napp\napp other other\nother\n",
                "invalid direct",
            ),
            ("DUR-IMPORTS-1\napp\napp other\n", "unknown dependency"),
            ("DUR-IMPORTS-1\napp\napp other\nother app\n", "cycle"),
            ("DUR-IMPORTS-1\napp\napp\nother\n", "unreachable"),
            ("DUR-IMPORTS-1\napp\napp  other\nother\n", "invalid direct"),
            ("DUR-IMPORTS-1\napp\napp con\ncon\n", "invalid direct"),
            ("DUR-IMPORTS-1\napp\nother\n", "unknown root"),
        ] {
            assert!(ImportGraph::parse(source).err().unwrap().contains(reason));
        }
    }
}
