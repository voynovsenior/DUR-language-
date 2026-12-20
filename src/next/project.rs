//! Project-local imports with opt-in scoped function linking. Compile from
//! a trusted, stable directory; portable std path checks are not an OS sandbox.
use super::{
    ast::{Program, TextRange},
    diagnostics::{Failure, PrimaryLocation, Stage},
    import_graph::ImportGraph,
    module_scope, overlays, parse,
};
use module_scope::{MAX_PATH_COMPONENT, MAX_PATH_PARTS};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Read;
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;

const MAX_FILES: usize = 64;
const MAX_DEPTH: usize = 16; // Including the entry file.
pub(super) const FILE_BYTES: usize = 65_536;
pub(super) const PROJECT_BYTES: usize = 1_048_576;
const MAX_IMPORTS: usize = 128; // Per source file.

struct Header<'a> {
    src: &'a str,
    pos: usize,
}

impl<'a> Header<'a> {
    fn rest(&self) -> &[u8] {
        &self.src.as_bytes()[self.pos..]
    }
    fn trivia(&mut self) -> Result<(), parse::SyntaxError> {
        loop {
            if self.rest().first().is_some_and(u8::is_ascii_whitespace) {
                self.pos += 1;
            } else if let Some(range) = parse::comment_at(self.src.as_bytes(), self.pos)? {
                self.pos = range.end;
            } else {
                return Ok(());
            }
        }
    }
    fn keyword(&mut self, word: &[u8]) -> bool {
        if self.rest().starts_with(word)
            && !self.rest().get(word.len()).is_some_and(|&b| parse::continue_name(b))
        {
            self.pos += word.len();
            true
        } else {
            false
        }
    }
    fn path(&mut self, allow_scoped: bool) -> Result<(String, bool), parse::SyntaxError> {
        let mut parts = Vec::new();
        loop {
            self.trivia()?;
            let at = self.pos;
            if !self.rest().first().is_some_and(|&b| parse::start_name(b)) {
                return Err(parse::error(at, "expected an ASCII module path component"));
            }
            self.pos += 1;
            while self.rest().first().is_some_and(|&b| parse::continue_name(b)) {
                self.pos += 1;
            }
            if self.pos - at > MAX_PATH_COMPONENT || parts.len() >= MAX_PATH_PARTS {
                return Err(parse::error(at, "module path too long"));
            }
            let part = &self.src[at..self.pos];
            // Windows resolves these names as devices even with an extension.
            let upper = part.to_ascii_uppercase();
            let device = matches!(upper.as_str(), "CON" | "NUL" | "AUX" | "PRN")
                || ["COM", "LPT"].iter().any(|prefix| {
                    upper
                        .strip_prefix(prefix)
                        .is_some_and(|s| s.len() == 1 && s.as_bytes()[0].is_ascii_digit())
                });
            if device {
                return Err(parse::error(at, "device name not allowed in module path"));
            }
            parts.push(part);
            self.trivia()?;
            match self.rest().first().copied() {
                Some(b'.') => self.pos += 1,
                Some(b';') => {
                    self.pos += 1;
                    return Ok((parts.join("."), false));
                }
                _ if allow_scoped && self.keyword(b"scoped") => {
                    self.trivia()?;
                    if !self.rest().starts_with(b";") {
                        return Err(parse::error(self.pos, "expected ';' after scoped"));
                    }
                    self.pos += 1;
                    return Ok((parts.join("."), true));
                }
                _ => {
                    return Err(parse::error(
                        self.pos,
                        "expected '.' or ';' in module header",
                    ));
                }
            }
        }
    }
}

struct Source {
    module: Option<String>,
    scoped: bool,
    body_start: usize,
    imports: Vec<(usize, String)>,
}
fn source(src: &str, expected: Option<&str>) -> Result<Source, parse::SyntaxError> {
    let mut h = Header { src, pos: 0 };
    let mut imports = Vec::new();
    let mut module = None;
    let mut scoped = false;
    let mut end = 0;
    loop {
        h.trivia()?;
        let at = h.pos;
        if h.keyword(b"module") {
            if module.is_some() || !imports.is_empty() {
                return Err(parse::error(
                    at,
                    "module declaration must appear once, before imports",
                ));
            }
            let (name, opt_in) = h.path(true)?;
            if let Some(expected) = expected {
                if expected != name {
                    return Err(parse::error(
                        at,
                        format!("module '{name}' does not match import '{expected}'"),
                    ));
                }
            }
            module = Some(name);
            scoped = opt_in;
        } else if h.keyword(b"import") {
            if imports.len() >= MAX_IMPORTS {
                return Err(parse::error(
                    at,
                    format!("import limit ({MAX_IMPORTS} per file)"),
                ));
            }
            imports.push((at, h.path(false)?.0));
        } else {
            break;
        }
        end = h.pos;
    }
    Ok(Source {
        module,
        scoped,
        body_start: end,
        imports,
    })
}

fn mask_header(src: String, end: usize) -> Result<String, String> {
    if end == 0 {
        return Ok(src);
    }
    // Preserve original byte offsets and CRLF even for non-ASCII comments.
    let mut bytes = src.into_bytes();
    for byte in &mut bytes[..end] {
        if !matches!(*byte, b'\r' | b'\n') {
            *byte = b' ';
        }
    }
    String::from_utf8(bytes).map_err(|_| "invalid header encoding".to_owned())
}

pub(super) fn interface_provider_source(src: String) -> Result<(String, String), String> {
    let parsed = source(&src, None).map_err(|why| why.to_string())?;
    if parsed.scoped || !parsed.imports.is_empty() {
        return Err(
            "standalone interface provider requires an ordinary module header and no imports"
                .into(),
        );
    }
    let module = parsed
        .module
        .ok_or("standalone interface provider requires a module header")?;
    Ok((module, mask_header(src, parsed.body_start)?))
}

pub(super) fn redirect(m: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        // Reject reparse points, including directory junctions.
        m.file_attributes() & 0x400 != 0
    }
    #[cfg(not(windows))]
    {
        m.file_type().is_symlink()
    }
}

/// Reuses unlinked syntax only when the complete original file is byte-identical.
#[derive(Default)]
pub(super) struct ParseCache {
    root: Option<PathBuf>,
    entries: BTreeMap<PathBuf, ParsedBody>,
    used: BTreeSet<PathBuf>,
    order: Vec<PathBuf>,
    previous: Option<ProjectSnapshot>,
    bytes: usize,
    stats: CheckCacheStats,
}

#[derive(PartialEq, Eq)]
struct ProjectSnapshot {
    files: Vec<PathBuf>,
    graph: Option<ImportGraph>,
}

struct ParsedBody {
    scoped: bool,
    text: String,
    program: Program,
    exports: BTreeSet<String>,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct CheckCacheStats {
    pub hits: usize,
    pub misses: usize,
    pub retained_files: usize,
    pub retained_source_bytes: usize,
}

pub(super) struct LoadError {
    message: String,
    primary: Option<PrimaryLocation>,
}

impl LoadError {
    fn syntax(file: &Path, text: &str, error: parse::SyntaxError) -> Self {
        let mut start = error.byte.min(text.len());
        while !text.is_char_boundary(start) {
            start -= 1;
        }
        let end = start + text[start..].chars().next().map_or(0, char::len_utf8);
        Self {
            message: format!("{}: {error}", file.display()),
            primary: Some(PrimaryLocation {
                file: display_source_name(file),
                range: TextRange::from_offsets(start, end),
            }),
        }
    }

    fn import_context(mut self, parent: &Path, byte: usize, import: &str) -> Self {
        self.message = format!(
            "{}: byte {byte}: import {import}: {}",
            parent.display(),
            self.message
        );
        self
    }

    pub(super) fn with_primary(mut self, primary: Option<PrimaryLocation>) -> Self {
        self.primary = primary;
        self
    }

    pub(super) fn diagnostic(self) -> Failure {
        let mut failure = Stage::Load.failure(self.message);
        failure.primary = self.primary;
        failure
    }
}

impl From<String> for LoadError {
    fn from(message: String) -> Self {
        Self {
            message,
            primary: None,
        }
    }
}

pub(super) fn display_source_name(file: &Path) -> Arc<str> {
    file.components()
        .map(|component| component.as_os_str().to_string_lossy())
        .collect::<Vec<_>>()
        .join("/")
        .into()
}

fn parse_body(
    file: &Path,
    src: &str,
    scoped: bool,
) -> Result<(Program, BTreeSet<String>), LoadError> {
    let result = if scoped {
        parse::parse_unlinked_scoped(src)
    } else {
        parse::parse_unlinked(src).map(|p| (p, BTreeSet::new()))
    };
    result.map_err(|why| LoadError::syntax(file, src, why))
}

enum UnitBody {
    // A current request marks every visited path as used. The syntax cache
    // evicts only unvisited paths, so the entry lives until linking finishes.
    Cached,
    Owned(Box<Program>, BTreeSet<String>),
}

struct PendingUnit {
    name: Option<String>,
    file: PathBuf,
    entry: bool,
    imports: BTreeSet<String>,
    body: UnitBody,
}

impl ParseCache {
    fn begin(&mut self, root: &Path) {
        if self.root.as_deref() != Some(root) {
            self.entries.clear();
            self.previous = None;
            self.bytes = 0;
            self.root = Some(root.to_owned());
        }
    }

    fn reuse_report(&mut self, graph: Option<ImportGraph>) -> bool {
        let current = ProjectSnapshot {
            files: std::mem::take(&mut self.order),
            graph,
        };
        let reuse = self.stats.misses == 0 && self.previous.as_ref() == Some(&current);
        self.previous = Some(current);
        reuse
    }

    fn remove(&mut self, file: &Path) {
        if let Some(old) = self.entries.remove(file) {
            self.bytes -= old.text.len();
        }
    }

    fn finish(&mut self) {
        self.entries.retain(|file, entry| {
            let keep = self.used.contains(file);
            if !keep {
                self.bytes -= entry.text.len();
            }
            keep
        });
        self.stats.retained_files = self.entries.len();
        self.stats.retained_source_bytes = self.bytes;
        self.used.clear();
        self.order.clear();
    }

    fn parse(
        &mut self,
        file: &Path,
        text: String,
        scoped: bool,
        body_start: usize,
    ) -> Result<UnitBody, LoadError> {
        self.used.insert(file.to_owned());
        self.order.push(file.to_owned());
        if let Some(entry) = self.entries.get(file) {
            if entry.scoped == scoped && entry.text == text {
                self.stats.hits += 1;
                return Ok(UnitBody::Cached);
            }
        }
        self.stats.misses += 1;
        self.remove(file);
        let parsed = if body_start == 0 {
            parse_body(file, &text, scoped)
        } else {
            let body = mask_header(text.clone(), body_start)
                .map_err(|why| format!("{}: {why}", file.display()))?;
            parse_body(file, &body, scoped)
        };
        let (program, exports) = parsed?;
        while self.entries.len() >= MAX_FILES || self.bytes + text.len() > PROJECT_BYTES {
            let Some(stale) = self
                .entries
                .keys()
                .find(|f| !self.used.contains(*f))
                .cloned()
            else {
                return Ok(UnitBody::Owned(Box::new(program), exports));
            };
            self.remove(&stale);
        }
        self.bytes += text.len();
        self.entries.insert(
            file.to_owned(),
            ParsedBody {
                scoped,
                text,
                program,
                exports,
            },
        );
        Ok(UnitBody::Cached)
    }
}

struct Project<'a> {
    cache: Option<&'a mut ParseCache>,
    entry_overlay: Option<String>,
    source_overlays: overlays::Buffers,
    root: PathBuf,
    graph: Option<ImportGraph>,
    interface_mode: bool,
    interface_sources: BTreeMap<String, String>,
    active: Vec<PathBuf>, // Relative paths; also ordered cycle diagnostics.
    heights: BTreeMap<PathBuf, usize>, // Number of files on longest suffix.
    files: usize,
    bytes: usize,
    scoped: bool,
    c_abi: Option<&'static str>,
    units: Vec<PendingUnit>,
}
impl Project<'_> {
    fn resolve(&self, rel: &Path) -> Result<PathBuf, String> {
        let mut path = self.root.clone();
        let mut parts = rel.components().peekable();
        while let Some(part) = parts.next() {
            let Component::Normal(name) = part else {
                return Err("invalid relative source path".into());
            };
            path.push(name);
            let meta = fs::symlink_metadata(&path).map_err(|e| e.to_string())?;
            if redirect(&meta) {
                return Err("symlinks and reparse points are not module sources".into());
            }
            if parts.peek().is_some() && !meta.is_dir() {
                return Err("expected directory in module path".into());
            }
            if parts.peek().is_none() && !meta.is_file() {
                return Err("expected a regular source file".into());
            }
        }
        let path = path.canonicalize().map_err(|e| e.to_string())?;
        if !path.starts_with(&self.root) {
            return Err("source escapes project root".into());
        }
        Ok(path)
    }
    fn visit(&mut self, rel: &Path, expected: Option<&str>) -> Result<usize, LoadError> {
        let here = rel.display();
        let depth = self.active.len();
        if let Some(&height) = self.heights.get(rel) {
            if depth + height > MAX_DEPTH {
                return Err(format!("{here}: import depth limit ({MAX_DEPTH})").into());
            }
            return Ok(height);
        }
        if let Some(i) = self.active.iter().position(|p| p == rel) {
            let chain = self.active[i..]
                .iter()
                .map(|p| p.display().to_string())
                .chain(std::iter::once(here.to_string()))
                .collect::<Vec<_>>()
                .join(" -> ");
            return Err(format!("import cycle: {chain}").into());
        }
        if depth >= MAX_DEPTH {
            return Err(format!("{here}: import depth limit ({MAX_DEPTH})").into());
        }
        if self.files >= MAX_FILES {
            return Err(format!("{here}: project file limit ({MAX_FILES})").into());
        }
        let limit = FILE_BYTES.min(PROJECT_BYTES - self.bytes);
        let too_large =
            || format!("{here}: source byte limit ({FILE_BYTES}/file, {PROJECT_BYTES}/project)");
        let source_overlay = self.source_overlays.remove(rel).or_else(|| {
            if expected.is_none() {
                self.entry_overlay.take()
            } else {
                None
            }
        });
        let src = if let Some(text) = source_overlay {
            self.resolve(rel).map_err(|e| format!("{here}: {e}"))?;
            if text.len() > limit {
                return Err(too_large().into());
            }
            text
        } else if let Some(text) = expected.and_then(|name| self.interface_sources.remove(name)) {
            if text.len() > limit {
                return Err(too_large().into());
            }
            text
        } else {
            let path = self.resolve(rel).map_err(|e| format!("{here}: {e}"))?;
            let file = fs::File::open(&path).map_err(|e| format!("{here}: {e}"))?;
            let metadata = file.metadata().map_err(|e| format!("{here}: {e}"))?;
            if !metadata.is_file() {
                return Err(format!("{here}: expected a regular source file").into());
            }
            if metadata.len() > limit as u64 {
                return Err(too_large().into());
            }
            let mut bytes = Vec::new();
            file.take(limit as u64 + 1)
                .read_to_end(&mut bytes)
                .map_err(|e| format!("{here}: {e}"))?;
            if bytes.len() > limit {
                return Err(too_large().into());
            }
            String::from_utf8(bytes).map_err(|e| {
                format!(
                    "{here}: byte {}: invalid UTF-8",
                    e.utf8_error().valid_up_to()
                )
            })?
        };
        self.bytes += src.len();
        self.files += 1;
        let parsed = source(&src, expected).map_err(|why| LoadError::syntax(rel, &src, why))?;
        let entry = expected.is_none();
        if entry {
            self.scoped = parsed.scoped;
            if self.interface_mode && !self.scoped {
                return Err(
                    format!("{here}: separate interfaces require a scoped entry module").into(),
                );
            }
            if self.graph.is_some() && !self.scoped {
                return Err(format!(
                    "{here}: locked package imports require a scoped entry module"
                )
                .into());
            }
            if self.scoped {
                if let Some(command) = self.c_abi {
                    return Err(format!("{here}: {command} does not support scoped modules").into());
                }
            }
        } else if parsed.scoped {
            return Err(format!("{here}: only the entry module can declare scoped mode").into());
        }
        let scoped_name = if self.scoped {
            let name = parsed.module.ok_or_else(|| {
                format!("{here}: scoped imports require a matching module declaration")
            })?;
            let paths = std::iter::once(name.as_str())
                .chain(parsed.imports.iter().map(|(_, import)| import.as_str()));
            if !paths
                .flat_map(|path| path.split('.'))
                .all(parse::scoped_identifier)
            {
                return Err(format!("{here}: reserved identifier in scoped module path").into());
            }
            Some(name)
        } else {
            None
        };
        let body = match self.cache.as_deref_mut() {
            Some(cache) => cache.parse(rel, src, self.scoped, parsed.body_start)?,
            None => {
                let body =
                    mask_header(src, parsed.body_start).map_err(|why| format!("{here}: {why}"))?;
                let (program, exports) = parse_body(rel, &body, self.scoped)?;
                UnitBody::Owned(Box::new(program), exports)
            }
        };
        self.active.push(rel.to_owned());
        let mut height = 1;
        for (byte, import) in &parsed.imports {
            if let Some(graph) = &self.graph {
                graph
                    .authorize(expected, import)
                    .map_err(|why| format!("{here}: byte {byte}: import {import}: {why}"))?;
            }
            let mut child: PathBuf = import.split('.').collect();
            child.set_extension("dur");
            let h = self
                .visit(&child, Some(import))
                .map_err(|why| why.import_context(rel, *byte, import))?;
            height = height.max(1 + h);
        }
        self.active.pop();
        self.units.push(PendingUnit {
            name: scoped_name,
            file: rel.to_owned(),
            entry,
            imports: parsed.imports.into_iter().map(|(_, path)| path).collect(),
            body,
        });
        self.heights.insert(rel.to_owned(), height);
        Ok(height)
    }

    fn link(self) -> Result<Program, LoadError> {
        if let Some(unused) = self.interface_sources.keys().next() {
            return Err(format!("unused separate interface binding for {unused}").into());
        }
        let mut units = Vec::new();
        let mut program = empty_program();
        for unit in self.units {
            let (mut source, exports) = match unit.body {
                UnitBody::Owned(program, exports) => (*program, exports),
                UnitBody::Cached => {
                    let body = self
                        .cache
                        .as_deref()
                        .and_then(|cache| cache.entries.get(&unit.file))
                        .ok_or_else(|| {
                            "internal error: missing visited syntax cache entry".to_owned()
                        })?;
                    (body.program.clone(), body.exports.clone())
                }
            };
            let file = display_source_name(&unit.file);
            for function in &mut source.functions {
                function.source_file = Some(file.clone());
            }
            for method in &mut source.static_methods {
                method.source_file = Some(file.clone());
            }
            if let Some(name) = unit.name {
                units.push(module_scope::Unit {
                    name,
                    file: unit.file,
                    entry: unit.entry,
                    imports: unit.imports,
                    exports,
                    program: source,
                });
            } else {
                program.traits.append(&mut source.traits);
                program.trait_parents.append(&mut source.trait_parents);
                program
                    .associated_types
                    .append(&mut source.associated_types);
                program.static_methods.append(&mut source.static_methods);
                program.impls.append(&mut source.impls);
                program.structs.append(&mut source.structs);
                program.enums.append(&mut source.enums);
                program.functions.append(&mut source.functions);
            }
        }
        if self.scoped {
            program = module_scope::link(units, program)?;
        } else {
            parse::materialize_defaults(&mut program);
        }
        super::associated::normalize_projections(&mut program)?;
        super::generic_records::materialize(&mut program)?;
        Ok(program)
    }
}

fn empty_program() -> Program {
    Program {
        record_templates: Vec::new(),
        enum_templates: Vec::new(),
        traits: Vec::new(),
        trait_parents: Vec::new(),
        static_methods: Vec::new(),
        associated_types: Vec::new(),
        impls: Vec::new(),
        structs: Vec::new(),
        enums: Vec::new(),
        functions: Vec::new(),
    }
}

/// Parse each source at its original offsets and link declarations, in import
/// order, before invoking the existing whole-program semantic checker.
pub(super) fn load(entry: &Path) -> Result<Program, String> {
    load_diagnostic(entry).map_err(|why| why.message)
}

pub(super) fn load_diagnostic(entry: &Path) -> Result<Program, LoadError> {
    gather_project(entry, None, BTreeMap::new(), None, None, overlays::Buffers::new())?.link()
}

pub(super) fn load_overlay(entry: &Path, text: String) -> Result<Program, LoadError> {
    gather_project(entry, None, BTreeMap::new(), None, Some(text), overlays::Buffers::new())?.link()
}

pub(super) fn load_project_overlays(
    entry: &Path,
    buffers: overlays::Buffers,
) -> Result<Program, LoadError> {
    gather_project(entry, None, BTreeMap::new(), None, None, buffers)?.link()
}

pub(super) fn load_with_interfaces(
    entry: &Path,
    sources: BTreeMap<String, String>,
) -> Result<Program, String> {
    gather_project(entry, None, sources, None, None, overlays::Buffers::new())
        .and_then(Project::link)
        .map_err(|why| why.message)
}

pub(super) fn load_for_c_abi(entry: &Path, command: &'static str) -> Result<Program, String> {
    gather_project(entry, Some(command), BTreeMap::new(), None, None, overlays::Buffers::new())
        .and_then(Project::link)
        .map_err(|why| why.message)
}

#[cfg(test)]
fn load_cached(
    entry: &Path,
    cache: &mut ParseCache,
) -> (Result<Option<Program>, LoadError>, CheckCacheStats) {
    load_cached_overlays(entry, cache, overlays::Buffers::new())
}

pub(super) fn load_cached_overlays(
    entry: &Path,
    cache: &mut ParseCache,
    source_overlays: overlays::Buffers,
) -> (Result<Option<Program>, LoadError>, CheckCacheStats) {
    cache.stats = CheckCacheStats::default();
    let result =
        gather_project(entry, None, BTreeMap::new(), Some(cache), None, source_overlays).and_then(|mut project| {
            let graph = project.graph.take();
            if project
                .cache
                .as_deref_mut()
                .is_some_and(|cache| cache.reuse_report(graph))
            {
                Ok(None)
            } else {
                project.link().map(Some)
            }
        });
    if result.is_err() {
        cache.previous = None;
    }
    cache.finish();
    (result, cache.stats)
}

fn gather_project<'a>(
    entry: &Path,
    c_abi: Option<&'static str>,
    interface_sources: BTreeMap<String, String>,
    mut cache: Option<&'a mut ParseCache>,
    entry_overlay: Option<String>,
    source_overlays: overlays::Buffers,
) -> Result<Project<'a>, LoadError> {
    let name = entry
        .file_name()
        .ok_or_else(|| format!("{}: expected source filename", entry.display()))?;
    let parent = entry
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let root = parent
        .canonicalize()
        .map_err(|e| format!("{}: {e}", parent.display()))?;
    if let Some(cache) = cache.as_deref_mut() {
        cache.begin(&root);
    }
    let mut project = Project {
        cache,
        entry_overlay,
        source_overlays,
        graph: ImportGraph::load(&root)?,
        interface_mode: !interface_sources.is_empty(),
        interface_sources,
        root,
        active: Vec::new(),
        heights: BTreeMap::new(),
        files: 0,
        bytes: 0,
        scoped: false,
        c_abi,
        units: Vec::new(),
    };
    project.visit(Path::new(name), None)?;
    Ok(project)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};
    static NEXT: AtomicU64 = AtomicU64::new(0);

    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            loop {
                let p = std::env::temp_dir().join(format!(
                    "dur-module-test-{}-{}",
                    std::process::id(),
                    NEXT.fetch_add(1, Ordering::Relaxed)
                ));
                match fs::create_dir(&p) {
                    Ok(()) => return Self(p),
                    Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                    Err(e) => panic!("cannot create test directory: {e}"),
                }
            }
        }
        fn put(&self, name: &str, data: impl AsRef<[u8]>) {
            let path = self.0.join(name);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(path, data).unwrap();
        }
        fn project(&self) -> Result<Program, String> {
            load(&self.0.join("main.dur"))
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn exact_report_reuse_is_invalidated_by_raw_bytes_policy_and_load_failures() {
        let f = Fixture::new();
        let entry = f.0.join("main.dur");
        let mut cache = ParseCache::default();
        let previous = "module /*x*/ app scoped;int main(){return false;}";
        f.put("main.dur", previous);
        let fresh = load_cached(&entry, &mut cache);
        assert!(matches!(fresh.0, Ok(Some(_))));
        assert_eq!((fresh.1.hits, fresh.1.misses), (0, 1));
        assert!(matches!(load_cached(&entry, &mut cache).0, Ok(None)));

        // Equal-length comment edits disappear from the masked body but are
        // still changes to the complete raw source bytes.
        f.put("main.dur", previous.replace("/*x*/", "/*y*/"));
        let changed = load_cached(&entry, &mut cache);
        assert!(matches!(changed.0, Ok(Some(_))));
        assert_eq!((changed.1.hits, changed.1.misses), (0, 1));
        assert!(matches!(load_cached(&entry, &mut cache).0, Ok(None)));

        // A valid but changed import policy invalidates report reuse even
        // with no imports and a complete set of syntax hits.
        f.put("dur.imports.v1", "DUR-IMPORTS-1\napp\napp\n");
        let new_policy = load_cached(&entry, &mut cache);
        assert!(matches!(new_policy.0, Ok(Some(_))));
        assert_eq!((new_policy.1.hits, new_policy.1.misses), (1, 0));
        assert!(matches!(load_cached(&entry, &mut cache).0, Ok(None)));
        f.put("dur.imports.v1", "DUR-IMPORTS-2\napp\napp\n");
        assert!(load_cached(&entry, &mut cache).0.is_err());
        f.put("dur.imports.v1", "DUR-IMPORTS-1\napp\napp\n");
        assert!(matches!(load_cached(&entry, &mut cache).0, Ok(Some(_))));

        let other = Fixture::new();
        other.put("main.dur", previous.replace("/*x*/", "/*y*/"));
        other.put("dur.imports.v1", "DUR-IMPORTS-1\napp\napp\n");
        let other_entry = other.0.join("main.dur");
        let switched = load_cached(&other_entry, &mut cache);
        assert!(matches!(switched.0, Ok(Some(_))));
        assert_eq!((switched.1.hits, switched.1.misses), (0, 1));
    }

    #[test]
    fn imports_link_flat_and_share_dependencies_once() {
        let f = Fixture::new();
        f.put("main.dur", "/* Δ */\r\n module app; // step\n import left; import right; int main() { return a() + b(); }");
        f.put(
            "left.dur",
            "import lib /* gap */ . shared ; int a() { return amount(); }",
        );
        f.put(
            "right.dur",
            "module right; import lib.shared; int b() { return amount(); }",
        );
        f.put(
            "lib/shared.dur",
            "module lib.shared; int amount() { return 7; }",
        );
        let p = f.project().unwrap();
        assert_eq!(
            p.functions
                .iter()
                .map(|f| f.name.as_str())
                .collect::<Vec<_>>(),
            ["amount", "a", "b", "main"]
        );
        super::super::check::check(&p).unwrap();
    }
    #[test]
    fn rejects_cycle_and_preserves_import_source() {
        let f = Fixture::new();
        f.put("main.dur", "import a;");
        f.put("a.dur", "import sub.b;");
        f.put("sub/b.dur", "import a;");
        let error = f.project().unwrap_err().replace('\\', "/");
        assert!(
            error.contains("import cycle: a.dur -> sub/b.dur -> a.dur"),
            "{error}"
        );
        assert!(error.contains("main.dur: byte 0: import a:"), "{error}");
    }
    #[test]
    fn malformed_imports_identifiers_and_mismatches_are_diagnostics() {
        let f = Fixture::new();
        for src in [
            "import ../outside;",
            "import x/y;",
            "import x.*;",
            "import NUL;",
            "import x; module app;",
            "module a; module b;",
            "int main() { return 0; } import foo;",
        ] {
            f.put("main.dur", src);
            assert!(f.project().is_err(), "{src}");
        }
        f.put("main.dur", "import dependency;");
        let error = f.project().unwrap_err();
        assert!(error.contains("dependency.dur"), "{error}");
        f.put("dependency.dur", "module different;");
        assert!(f.project().unwrap_err().contains("does not match import"));
        f.put("dependency.dur", b"\xff");
        assert!(
            f.project()
                .unwrap_err()
                .contains("dependency.dur: byte 0: invalid UTF-8")
        );
    }
    #[test]
    fn diagnostics_keep_original_byte_offsets_after_unicode_header() {
        let f = Fixture::new();
        let text = "// π\r\n module main; int main() { return @; }";
        f.put("main.dur", text);
        let error = f.project().unwrap_err();
        assert!(
            error.contains(&format!("main.dur: byte {}:", text.find('@').unwrap())),
            "{error}"
        );
    }
    #[test]
    fn duplicate_globals_are_reported_by_the_checker() {
        let f = Fixture::new();
        f.put("main.dur", "import other; int main() { return 0; }");
        f.put("other.dur", "int main() { return 1; }");
        let p = f.project().unwrap();
        assert!(
            super::super::check::check(&p)
                .unwrap_err()
                .contains("duplicate")
        );
    }
    #[test]
    fn bounds_bytes_files_imports_and_depth_even_when_a_suffix_is_cached() {
        let f = Fixture::new();
        f.put("main.dur", vec![b' '; FILE_BYTES + 1]);
        assert!(f.project().unwrap_err().contains("source byte limit"));
        f.put("main.dur", "import x;".repeat(MAX_IMPORTS + 1));
        assert!(f.project().unwrap_err().contains("import limit"));
        let mut deps = String::new();
        for i in 0..MAX_FILES {
            deps.push_str(&format!("import m{i};"));
            f.put(&format!("m{i}.dur"), "");
        }
        f.put("main.dur", deps);
        assert!(f.project().unwrap_err().contains("project file limit"));
        let mut imports = String::new();
        for i in 0..(PROJECT_BYTES / FILE_BYTES) {
            imports.push_str(&format!("import s{i};"));
            f.put(&format!("s{i}.dur"), vec![b' '; FILE_BYTES]);
        }
        f.put("main.dur", imports);
        assert!(f.project().unwrap_err().contains("source byte limit"));
        for i in 1..MAX_DEPTH {
            f.put(
                &format!("d{i}.dur"),
                if i + 1 == MAX_DEPTH {
                    String::new()
                } else {
                    format!("import d{};", i + 1)
                },
            );
        }
        // main -> d1 -> ... -> d15 fits; adding an intermediate file does not.
        f.put("main.dur", "import d1;");
        f.project().unwrap();
        f.put("main.dur", "import d1; import wrap;");
        f.put("wrap.dur", "import d1;");
        assert!(f.project().unwrap_err().contains("import depth limit"));
    }
    #[cfg(unix)]
    #[test]
    fn rejects_symlinked_sources_and_directories_outside_root() {
        use std::os::unix::fs::symlink;
        let f = Fixture::new();
        let other = Fixture::new();
        other.put("target.dur", "int secret() { return 1; }");
        symlink(other.0.join("target.dur"), f.0.join("outside.dur")).unwrap();
        f.put("main.dur", "import outside;");
        assert!(f.project().unwrap_err().contains("symlinks"));
        symlink(&other.0, f.0.join("away")).unwrap();
        f.put("main.dur", "import away.target;");
        assert!(f.project().unwrap_err().contains("symlinks"));
        assert!(
            load(&f.0.join("outside.dur"))
                .unwrap_err()
                .contains("symlinks")
        );
    }
}
