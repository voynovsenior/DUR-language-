//! Bounded, local Genesis project manager. Flat explicitly listed sources, no dependencies,
//! no network, no native build; the lock checks exact snapshots, not authorship.
//! Project root (final component) and files must be ordinary filesystem entries.
//! Parent directory aliases are not authenticated. Not a sandbox
//! against an adversary concurrently changing the directory during operations.
#![forbid(unsafe_code)]

use super::{genesis, genesis_typed, genesis_typed_vm, genesis_vm};
use sha2::{Digest, Sha256};
use std::fs::{self, File, Metadata, OpenOptions};
use std::io::{ErrorKind, Read, Write};
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

const MANIFEST: &str = "dur.project";
const LOCK: &str = "dur.lock";
const ARTIFACT: &str = "project.durir";
const MAX_MANIFEST: usize = 1024;
const MAX_LOCK: usize = 1024;
const MAX_SOURCE: usize = 65_536;
const STARTER: &[u8] = b"int main() { return 42; }\n";
const FUEL: u64 = 65_536;
const MAX_TESTS: usize = 32;
static TEMP_ID: AtomicU64 = AtomicU64::new(0);

type R<T> = Result<T, String>;

fn fs_err(operation: &str, path: &Path, error: std::io::Error) -> String {
    format!("DPM: {operation} {}: {error}", path.display())
}

fn is_reparse(meta: &Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        // Reparse points include junctions and links, not ordinary payloads.
        meta.file_attributes() & 0x400 != 0
    }
    #[cfg(not(windows))]
    {
        meta.file_type().is_symlink()
    }
}

/// Remove trailing separators and the harmless current-directory components
/// before testing final metadata. Reject parent traversal instead of resolving
/// it lexically (which could change meaning across symlink ancestors).
fn normalized_root(raw: &str) -> R<PathBuf> {
    let path = Path::new(raw);
    if raw.is_empty() || path.components().any(|c| matches!(c, Component::ParentDir)) {
        return Err("DPM: empty or parent-traversing project path".into());
    }
    #[cfg(windows)]
    if let Some(Component::Prefix(prefix)) = path.components().next() {
        use std::path::Prefix;
        if !path.is_absolute() || !matches!(prefix.kind(), Prefix::Disk(_)) {
            return Err("DPM: only ordinary local absolute Windows disk paths or relative paths are admitted".into());
        }
    }
    let normalized: PathBuf = path.components().collect();
    if normalized.as_os_str().is_empty() {
        return Err("DPM: empty project path".into());
    }
    Ok(normalized)
}

fn root_directory(path: &Path) -> R<()> {
    let meta = fs::symlink_metadata(path).map_err(|e| fs_err("project root", path, e))?;
    if !meta.is_dir() || is_reparse(&meta) {
        return Err("DPM: root must be a regular directory, not a symlink".into());
    }
    Ok(())
}

/// Both paths have already been canonicalized. Detect lexical ancestry, plus
/// directory identity on Unix (including aliased mount ancestry). On Windows,
/// conservatively compare canonical components case-folded as well.
fn canonical_directory_within(path: &Path, root: &Path) -> R<bool> {
    if path.starts_with(root) { return Ok(true); }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let identity = fs::metadata(root).map_err(|e| fs_err("authority root identity",root,e))?;
        for ancestor in path.ancestors() {
            let candidate = fs::metadata(ancestor).map_err(|e| fs_err("authority ancestor identity",ancestor,e))?;
            if candidate.dev() == identity.dev() && candidate.ino() == identity.ino() { return Ok(true); }
        }
    }
    #[cfg(windows)]
    {
        let mut path_parts = path.components();
        if root.components().all(|part| path_parts.next().is_some_and(|candidate|
            part.as_os_str().to_string_lossy().to_lowercase() == candidate.as_os_str().to_string_lossy().to_lowercase())) {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Resolve an import's source and destination parent once, then use those
/// resolved paths for every read and publication. A caller-selected alias
/// must not redirect later writes to a different directory.
fn source_import_paths(root: &Path, output: &Path) -> R<(PathBuf, PathBuf)> {
    root_directory(root)?;
    let source = root
        .canonicalize()
        .map_err(|e| fs_err("canonical import source", root, e))?;
    root_directory(&source)?;
    let name = output
        .file_name()
        .ok_or("Source project import: new directory basename required")?;
    let parent = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let parent = parent
        .canonicalize()
        .map_err(|e| fs_err("canonical import output parent", parent, e))?;
    root_directory(&parent)?;
    if canonical_directory_within(&parent, &source)? {
        return Err("Source project import: output must be outside source directory".into());
    }
    Ok((source, parent.join(name)))
}

/// Recheck resolved authorities before publication. This does not claim
/// isolation from hostile concurrent filesystem replacement; normal writes
/// never traverse the caller's original path aliases after resolution.
fn source_import_check_publication(source: &Path, output: &Path) -> R<()> {
    root_directory(source)?;
    let parent = output
        .parent()
        .ok_or("Source project import: output parent required")?;
    root_directory(parent)?;
    if source
        .canonicalize()
        .map_err(|e| fs_err("recheck import source", source, e))?
        != source
        || parent
            .canonicalize()
            .map_err(|e| fs_err("recheck import output parent", parent, e))?
            != parent
    {
        return Err("Source project import: resolved directory authority changed".into());
    }
    if canonical_directory_within(parent, source)? {
        return Err("Source project import: output must be outside source directory".into());
    }
    Ok(())
}

fn read_regular(path: &Path, limit: usize) -> R<Vec<u8>> {
    let meta = fs::symlink_metadata(path).map_err(|e| fs_err("input", path, e))?;
    if !meta.is_file() || is_reparse(&meta) || meta.len() > limit as u64 {
        return Err(format!(
            "DPM: not a bounded regular file: {}",
            path.display()
        ));
    }
    let file = File::open(path).map_err(|e| fs_err("open", path, e))?;
    let opened = file.metadata().map_err(|e| fs_err("stat", path, e))?;
    if !opened.is_file() || opened.len() != meta.len() || is_reparse(&opened) {
        return Err("DPM: input changed during open".into());
    }
    let mut bytes = Vec::new();
    file.take((limit + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| fs_err("read", path, e))?;
    if bytes.len() > limit || bytes.len() as u64 != opened.len() {
        return Err("DPM: oversized or changing input".into());
    }
    Ok(bytes)
}

struct Pending(PathBuf);
impl Drop for Pending {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

/// Stage complete data on the same filesystem and publish without replacing
/// an existing target. Fail closed if the filesystem lacks hard links.
fn write_new(root: &Path, filename: &str, bytes: &[u8]) -> R<()> {
    let destination = root.join(filename);
    let (pending, mut file) = (0..32)
        .find_map(|_| {
            let id = TEMP_ID.fetch_add(1, Ordering::Relaxed);
            let path = root.join(format!(".dur-pending-{}-{id}", std::process::id()));
            match OpenOptions::new().create_new(true).write(true).open(&path) {
                Ok(f) => Some(Ok((Pending(path), f))),
                Err(e) if e.kind() == ErrorKind::AlreadyExists => None,
                Err(e) => Some(Err(fs_err("stage output", &path, e))),
            }
        })
        .ok_or("DPM: cannot reserve temporary output")??;
    file.write_all(bytes)
        .and_then(|_| file.sync_all())
        .map_err(|e| fs_err("stage output", &pending.0, e))?;
    drop(file);
    fs::hard_link(&pending.0, &destination)
        .map_err(|e| fs_err("publish without overwrite", &destination, e))
}

fn portable_slug(s: &str) -> bool {
    let b = s.as_bytes();
    if b.is_empty()
        || b.len() > 64
        || !b[0].is_ascii_lowercase()
        || !b
            .iter()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || matches!(c, b'-' | b'_'))
    {
        return false;
    }
    // Windows device stems are invalid portable basenames even with .dur.
    !matches!(
        s,
        "con"
            | "prn"
            | "aux"
            | "nul"
            | "com0"
            | "com1"
            | "com2"
            | "com3"
            | "com4"
            | "com5"
            | "com6"
            | "com7"
            | "com8"
            | "com9"
            | "lpt0"
            | "lpt1"
            | "lpt2"
            | "lpt3"
            | "lpt4"
            | "lpt5"
            | "lpt6"
            | "lpt7"
            | "lpt8"
            | "lpt9"
    )
}

fn version_ok(s: &str) -> bool {
    let v: Vec<_> = s.split('.').collect();
    v.len() == 3
        && v.iter().all(|n| {
            !n.is_empty()
                && n.bytes().all(|c| c.is_ascii_digit())
                && (*n == "0" || !n.starts_with('0'))
                && n.parse::<u32>().is_ok()
        })
}

#[derive(Debug)]
struct Manifest<'a> {
    name: &'a str,
    version: &'a str,
    entry: &'a str,
}

fn manifest_text(name: &str, version: &str, entry: &str) -> String {
    format!("DURPROJECT 1\nname {name}\nversion {version}\nentry {entry}\n")
}

fn parse_manifest(bytes: &[u8]) -> R<Manifest<'_>> {
    let text = std::str::from_utf8(bytes).map_err(|_| "DPM: manifest must be UTF-8 ASCII")?;
    let rows: Vec<_> = text.split_terminator('\n').collect();
    let ["DURPROJECT 1", name, version, entry] = rows.as_slice() else {
        return Err("DPM: malformed or unknown project manifest".into());
    };
    let name = name.strip_prefix("name ").ok_or("DPM: missing name")?;
    let version = version
        .strip_prefix("version ")
        .ok_or("DPM: missing version")?;
    let entry = entry.strip_prefix("entry ").ok_or("DPM: missing entry")?;
    if !portable_slug(name)
        || !version_ok(version)
        || !entry.strip_suffix(".dur").is_some_and(portable_slug)
        || text != manifest_text(name, version, entry)
    {
        return Err("DPM: noncanonical manifest or unsupported name/version/entry".into());
    }
    Ok(Manifest {
        name,
        version,
        entry,
    })
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

struct Snapshot {
    name: String,
    version: String,
    module: genesis::Module,
    ir: String,
    lock: String,
}

fn snapshot(root: &Path) -> R<Snapshot> {
    root_directory(root)?;
    let raw_manifest = read_regular(&root.join(MANIFEST), MAX_MANIFEST)?;
    let manifest = parse_manifest(&raw_manifest)?;
    let raw_source = read_regular(&root.join(manifest.entry), MAX_SOURCE)?;
    let source = std::str::from_utf8(&raw_source).map_err(|_| "DPM: entry must be UTF-8")?;
    let module = genesis::lower(source).map_err(|e| format!("DPM: admission failed: {e}"))?;
    let ir = module.encode();
    let lock = format!(
        "DURLOCK 1\nmanifest {}\nsource {}\nir {}\n",
        digest(&raw_manifest),
        digest(&raw_source),
        digest(ir.as_bytes())
    );
    Ok(Snapshot {
        name: manifest.name.into(),
        version: manifest.version.into(),
        module,
        ir,
        lock,
    })
}

fn locked(root: &Path) -> R<Snapshot> {
    let state = snapshot(root)?;
    let actual = read_regular(&root.join(LOCK), MAX_LOCK)?;
    if actual != state.lock.as_bytes() {
        return Err("DPM: lock mismatch (manifest, source or canonical IR); inspect changes and explicitly move old lock before relocking".into());
    }
    Ok(state)
}

fn initialize(root: &Path) -> R<String> {
    let name = root
        .file_name()
        .and_then(|n| n.to_str())
        .filter(|n| portable_slug(n))
        .ok_or("DPM: new directory name must be a portable lowercase slug")?;
    // Nonrecursive, exclusive creation: even an empty or partially initialized
    // existing directory must never be treated as a project to overwrite.
    fs::create_dir(root).map_err(|e| fs_err("create new project directory", root, e))?;
    write_new(
        root,
        MANIFEST,
        manifest_text(name, "0.1.0", "main.dur").as_bytes(),
    )?;
    write_new(root, "main.dur", STARTER)?;
    Ok(format!("Created project {name}\n"))
}

fn outcome_json(outcome: &genesis_vm::Outcome) -> String {
    match outcome {
        genesis_vm::Outcome::Value(n) => format!(r#""outcome":"returned","value":"{n}""#),
        genesis_vm::Outcome::Trap(t) => {
            let kind = match t.kind {
                genesis_vm::TrapKind::Overflow => "overflow",
                genesis_vm::TrapKind::DivisionByZero => "division_by_zero",
                genesis_vm::TrapKind::InvalidShift => "invalid_shift",
                genesis_vm::TrapKind::FuelExhausted => "fuel_exhausted",
            };
            // Canonical IR admission ensures ASCII identifiers with no quote
            // or control character; function names can be written verbatim.
            format!(
                r#""outcome":"trapped","trap":{{"kind":"{kind}","function":"{}","pc":{},"span":[{},{}]}}"#,
                t.function, t.pc, t.span.0, t.span.1
            )
        }
    }
}

fn run_report(module: &genesis::Module) -> R<String> {
    let r = genesis_vm::execute(module, "main", &[], FUEL, 0)?;
    let outcome = outcome_json(&r.outcome);
    Ok(format!(
        r#"{{"profile":"genesis-vm-v1",{outcome},"fuel_used":{},"trace_truncated":{},"trace":[]}}"#,
        r.fuel_used, r.trace_truncated
    ) + "\n")
}

/// A complete deterministic suite report is separate from command success:
/// the CLI prints it even when a test returns nonzero or traps.
pub struct TestSuiteReport {
    pub json: String,
    pub passed: bool,
}

fn suite_report(state: &Snapshot, fuel: u64) -> R<TestSuiteReport> {
    let tests: Vec<_> = state
        .module
        .functions
        .iter()
        .filter(|f| f.name.starts_with("test_"))
        .collect();
    if tests.is_empty() || tests.len() > MAX_TESTS {
        return Err(format!("DPM: expected 1..={MAX_TESTS} test_ functions"));
    }
    if tests.iter().any(|f| !f.params.is_empty()) {
        return Err("DPM: every test_ function must be nullary signed int".into());
    }
    // Canonical module validation establishes strict function order, names
    // and signatures before this point. No tests are skipped for failures;
    // each receives an independent bounded budget, no trace or side effects.
    let mut entries = Vec::with_capacity(tests.len());
    let mut passed = 0usize;
    let mut fuel_used = 0u64;
    for f in &tests {
        let r = genesis_vm::execute(&state.module, &f.name, &[], fuel, 0)?;
        let ok = matches!(r.outcome, genesis_vm::Outcome::Value(0));
        passed += usize::from(ok);
        fuel_used = fuel_used
            .checked_add(r.fuel_used)
            .ok_or("DPM: suite fuel accounting overflow")?;
        entries.push(format!(
            r#"{{"name":"{}","status":"{}",{},"fuel_used":{}}}"#,
            f.name,
            if ok { "passed" } else { "failed" },
            outcome_json(&r.outcome),
            r.fuel_used
        ));
    }
    let count = tests.len();
    let failed = count - passed;
    let all_passed = failed == 0;
    let json = format!(
        r#"{{"profile":"genesis-project-test-v1","project":"{}","version":"{}","status":"{}","total":{count},"passed":{passed},"failed":{failed},"max_tests":{MAX_TESTS},"fuel_per_test":{fuel},"fuel_used":{fuel_used},"tests":[{}]}}"#,
        state.name,
        state.version,
        if all_passed { "passed" } else { "failed" },
        entries.join(",")
    ) + "\n";
    Ok(TestSuiteReport {
        json,
        passed: all_passed,
    })
}

/// Run a locked project's test functions from one admitted source snapshot.
pub fn test_project(dir: &str) -> R<TestSuiteReport> {
    suite_report(&locked(&normalized_root(dir)?)?, FUEL)
}

/// Dispatch only the exact DPM command shapes. Writes never take --out or
/// caller-controlled destination filenames.
pub fn command(args: &[&str]) -> R<String> {
    match args {
        ["new", dir] => initialize(&normalized_root(dir)?),
        ["project", "lock", dir] => {
            let root = &normalized_root(dir)?;
            let state = snapshot(root)?;
            write_new(root, LOCK, state.lock.as_bytes())?;
            Ok(format!("Locked project {}\n", state.name))
        }
        ["project", "check", dir] => {
            let state = locked(&normalized_root(dir)?)?;
            Ok(format!(
                "OK project {} {} ({}; locked; no machine certification)\n",
                state.name,
                state.version,
                state.ir.lines().next().ok_or("DPM: missing IR header")?
            ))
        }
        ["project", "build", dir] => {
            let root = &normalized_root(dir)?;
            let state = locked(root)?;
            write_new(root, ARTIFACT, state.ir.as_bytes())?;
            Ok(format!("Built {ARTIFACT}\n"))
        }
        ["project", "run", dir] => run_report(&locked(&normalized_root(dir)?)?.module),
        _ => Err(
            "DPM usage: dur-genesis new DIR | dur-genesis project lock/check/build/run/test DIR"
                .into(),
        ),
    }
}

// Typed DPM is a separate, explicitly chosen envelope. The v1 manifest,
// lock and untyped commands above stay byte-for-byte unchanged. Never
// detect a profile from source or retry with the other compiler.
const TYPED_STARTER:&[u8]=b"bool ready(bool value) { return value; }\nint main() { if (ready(true)) { return 42; } else { return 0; } }\n";

fn typed_manifest_text(name: &str, version: &str, entry: &str) -> String {
    format!("DURPROJECT 2\nname {name}\nversion {version}\nprofile typed\nentry {entry}\n")
}

fn parse_typed_manifest(bytes: &[u8]) -> R<Manifest<'_>> {
    let text = std::str::from_utf8(bytes).map_err(|_| "DPM typed: manifest must be UTF-8 ASCII")?;
    let rows: Vec<_> = text.split_terminator('\n').collect();
    let ["DURPROJECT 2", name, version, "profile typed", entry] = rows.as_slice() else {
        return Err("DPM typed: expected version 2 typed project manifest".into());
    };
    let name = name
        .strip_prefix("name ")
        .ok_or("DPM typed: missing name")?;
    let version = version
        .strip_prefix("version ")
        .ok_or("DPM typed: missing version")?;
    let entry = entry
        .strip_prefix("entry ")
        .ok_or("DPM typed: missing entry")?;
    if !portable_slug(name)
        || !version_ok(version)
        || !entry.strip_suffix(".dur").is_some_and(portable_slug)
        || text != typed_manifest_text(name, version, entry)
    {
        return Err("DPM typed: noncanonical manifest or unsupported name/version/entry".into());
    }
    Ok(Manifest {
        name,
        version,
        entry,
    })
}

// V3 is explicitly selected by the canonical manifest header. Files are
// flat declaration units, not namespaces or imports; the same typed checker
// admits the complete combined source. Spans refer to this virtual source in
// entry/module order with exactly one LF between raw file byte sequences.
const MAX_AUX_MODULES: usize = 7;
const MAX_MULTI_LOCK: usize = 2048;

struct MultiManifest<'a> {
    name: &'a str,
    version: &'a str,
    files: Vec<&'a str>,
}

fn parse_multi_manifest(bytes: &[u8]) -> R<MultiManifest<'_>> {
    let text = std::str::from_utf8(bytes).map_err(|_| "DPM typed: manifest must be UTF-8 ASCII")?;
    if !text.ends_with('\n') {
        return Err("DPM typed: manifest needs final LF".into());
    }
    let rows: Vec<_> = text.split_terminator('\n').collect();
    let [
        "DURPROJECT 3",
        name,
        version,
        "profile typed",
        entry,
        modules @ ..,
    ] = rows.as_slice()
    else {
        return Err("DPM typed: malformed v3 manifest".into());
    };
    let name = name
        .strip_prefix("name ")
        .ok_or("DPM typed: missing name")?;
    let version = version
        .strip_prefix("version ")
        .ok_or("DPM typed: missing version")?;
    let entry = entry
        .strip_prefix("entry ")
        .ok_or("DPM typed: missing entry")?;
    if !portable_slug(name)
        || !version_ok(version)
        || !entry.strip_suffix(".dur").is_some_and(portable_slug)
        || modules.is_empty()
        || modules.len() > MAX_AUX_MODULES
    {
        return Err("DPM typed: invalid v3 name/version/entry/module count".into());
    }
    let mut files = vec![entry];
    let mut previous = None;
    for row in modules {
        let file = row
            .strip_prefix("module ")
            .ok_or("DPM typed: malformed module row")?;
        if !file.strip_suffix(".dur").is_some_and(portable_slug)
            || file == entry
            || previous.is_some_and(|p| p >= file)
        {
            return Err("DPM typed: noncanonical or duplicate module basename/order".into());
        }
        files.push(file);
        previous = Some(file);
    }
    Ok(MultiManifest {
        name,
        version,
        files,
    })
}

fn typed_multi_snapshot(raw_manifest: &[u8], read: &mut impl FnMut(&str, usize)->R<Vec<u8>>) -> R<TypedSnapshot> {
    let manifest = parse_multi_manifest(raw_manifest)?;
    let mut source = String::new();
    let mut sources = String::new();
    let mut inventory = Vec::new();
    for (index, file) in manifest.files.iter().enumerate() {
        // Bound each read by the remaining *aggregate* source budget, including
        // the LF separating files, before allocating or parsing it.
        if index != 0 {
            if source.len() >= MAX_SOURCE {
                return Err("DPM typed: aggregate source size limit".into());
            }
            source.push('\n');
        }
        let bytes = read(file, MAX_SOURCE - source.len())?;
        if bytes.len() > MAX_SOURCE - source.len() { return Err("DPM typed: aggregate source size limit".into()); }
        let unit = std::str::from_utf8(&bytes).map_err(|_| "DPM typed: module must be UTF-8")?;
        // Parse each unit independently to prevent a declaration or token from
        // continuing across a file boundary. Resolve/check all names only in
        // the combined ordinary frontend, including dead declarations.
        let ast = super::parse::parse_unlinked(unit)
            .map_err(|why| format!("DPM typed: declaration unit {file}: {why}"))?;
        if ast.functions.is_empty()
            || !ast.structs.is_empty()
            || !ast.enums.is_empty()
            || !ast.traits.is_empty()
            || !ast.record_templates.is_empty()
            || !ast.enum_templates.is_empty()
            || !ast.static_methods.is_empty()
            || !ast.associated_types.is_empty()
            || !ast.impls.is_empty()
            || !ast.trait_parents.is_empty()
        {
            return Err(format!(
                "DPM typed: {file} must contain complete function declarations only"
            ));
        }
        let mains = ast.functions.iter().filter(|f| f.name == "main").count();
        if mains != usize::from(index == 0) {
            return Err(
                "DPM typed: v3 main must appear exactly once in entry and nowhere else".into(),
            );
        }
        source.push_str(unit);
        let hash = digest(&bytes);
        sources.push_str(&format!("source {file} {hash}\n"));
        inventory.push((file.to_string(), hash));
    }
    let module =
        genesis_typed::lower(&source).map_err(|e| format!("DPM typed: admission failed: {e}"))?;
    let ir = module.encode();
    let lock = format!(
        "DURLOCK 3\nprofile typed\nmanifest {}\n{sources}ir {}\n",
        digest(raw_manifest),
        digest(ir.as_bytes())
    );
    if lock.len() > MAX_MULTI_LOCK {
        return Err("DPM typed: multi-source lock size limit".into());
    }
    Ok(TypedSnapshot {
        name: manifest.name.into(),
        version: manifest.version.into(),
        module,
        ir,
        lock,
        manifest_format: 3,
        manifest_sha256: digest(raw_manifest),
        sources: inventory,
    })
}

struct TypedSnapshot {
    name: String,
    version: String,
    module: genesis_typed::Module,
    ir: String,
    lock: String,
    manifest_format: u8,
    manifest_sha256: String,
    sources: Vec<(String, String)>,
}
fn typed_snapshot(root: &Path) -> R<TypedSnapshot> {
    root_directory(root)?;
    let raw_manifest = read_regular(&root.join(MANIFEST), MAX_MANIFEST)?;
    typed_snapshot_from(&raw_manifest,&mut |file,limit|read_regular(&root.join(file),limit))
}
fn typed_snapshot_from(raw_manifest: &[u8], read: &mut impl FnMut(&str,usize)->R<Vec<u8>>) -> R<TypedSnapshot> {
    if raw_manifest.len() > MAX_MANIFEST { return Err("DPM typed: manifest size limit".into()); }
    if raw_manifest.starts_with(b"DURPROJECT 3\n") {
        return typed_multi_snapshot(raw_manifest,read);
    }
    let manifest = parse_typed_manifest(raw_manifest)?;
    let raw_source = read(manifest.entry,MAX_SOURCE)?;
    if raw_source.len() > MAX_SOURCE { return Err("DPM typed: source size limit".into()); }
    let source = std::str::from_utf8(&raw_source).map_err(|_| "DPM typed: entry must be UTF-8")?;
    let module =
        genesis_typed::lower(source).map_err(|e| format!("DPM typed: admission failed: {e}"))?;
    let ir = module.encode();
    let lock = format!(
        "DURLOCK 2\nprofile typed\nmanifest {}\nsource {}\nir {}\n",
        digest(raw_manifest),
        digest(&raw_source),
        digest(ir.as_bytes())
    );
    Ok(TypedSnapshot {
        name: manifest.name.into(),
        version: manifest.version.into(),
        module,
        ir,
        lock,
        manifest_format: 2,
        manifest_sha256: digest(raw_manifest),
        sources: vec![(manifest.entry.into(), digest(&raw_source))],
    })
}
fn typed_locked(root: &Path) -> R<TypedSnapshot> {
    let state = typed_snapshot(root)?;
    let limit = if state.lock.starts_with("DURLOCK 3\n") {
        MAX_MULTI_LOCK
    } else {
        MAX_LOCK
    };
    let actual = read_regular(&root.join(LOCK), limit)?;
    if actual != state.lock.as_bytes() {
        return Err("DPM typed: lock mismatch (profile, manifest, source or canonical IR); inspect changes and explicitly move old lock before relocking".into());
    }
    Ok(state)
}
/// Read-only inventory of exactly the admitted locked snapshot. Values are
/// canonical portable basenames and versions already validated by the parser;
/// no path outside the bounded snapshot or arbitrary serialized user text.
fn typed_inventory(state: &TypedSnapshot) -> R<String> {
    let rows = state.sources.iter().map(|(file,hash)| format!(r#"{{"file":"{file}","sha256":"{hash}"}}"#)).collect::<Vec<_>>();
    Ok(format!(r#"{{"profile":"genesis-typed-project-inventory-v1","project":"{}","version":"{}","manifest_format":{},"lock_verified":true,"manifest_sha256":"{}","ir_sha256":"{}","lock_sha256":"{}","sources":[{}]}}"#,
        state.name,state.version,state.manifest_format,state.manifest_sha256,digest(state.ir.as_bytes()),digest(state.lock.as_bytes()),rows.join(","))+"\n")
}

/// Generate reproducible documentation from the same local snapshot that passed lock checking.
fn typed_doc(state: &TypedSnapshot) -> String {
    let mut doc = format!(
        "# {} {}\n\nTyped DPM function reference (DURPROJECT {}).\n\nLock SHA-256: `{}`\n\n## Sources\n\n",
        state.name, state.version, state.manifest_format, digest(state.lock.as_bytes())
    );
    for (name, _) in &state.sources {
        doc.push_str(&format!("- `{name}`\n"));
    }
    doc.push_str("\n## Lowered functions\n\nConcrete IR signatures, including generated helpers when present.\n\n");
    for func in &state.module.functions {
        let params = func.params.iter().map(|(name, ty)| format!("{name}: {}", ty.tag()))
            .collect::<Vec<_>>().join(", ");
        doc.push_str(&format!("- `{}({params}) -> {}`\n", func.name, func.ret.tag()));
    }
    doc
}

/// Verify a built project against a lock digest obtained through a separate
/// trusted channel. Local self-consistency alone cannot authenticate a lock.
/// The artifact is compared byte-for-byte, never executed or treated as a
/// source of authority. Running uses the same admitted in-memory snapshot
/// after all checks, not a second disk read.
fn typed_pin(expected: &str) -> R<()> {
    if expected.len() != 64 || !expected.bytes().all(|b| b.is_ascii_digit() || matches!(b, b'a'..=b'f')) {
        return Err("DPM typed: expected SHA256 must be 64 lowercase hex characters".into());
    }
    Ok(())
}
fn typed_pin_budget(expected: &str, budget: &str) -> R<u64> {
    typed_pin(expected)?;
    if budget.is_empty() || budget.len() > 5 || !budget.bytes().all(|b| b.is_ascii_digit()) ||
        (budget.len() > 1 && budget.starts_with('0')) {
        return Err("DPM typed: budget must be canonical decimal in 1..=65536".into());
    }
    let budget: u64 = budget.parse().map_err(|_| "DPM typed: invalid budget")?;
    if !(1..=FUEL).contains(&budget) {
        return Err("DPM typed: budget must be in 1..=65536".into());
    }
    Ok(budget)
}
// A caller-supplied logical live-value cap; not an allocator/OS memory bound.
fn parsed_slot_budget(raw: &str) -> R<usize> {
    if raw.is_empty() || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err("DPM typed: slot budget must be unsigned decimal".into());
    }
    raw.parse::<usize>().map_err(|_| "DPM typed: invalid slot budget".into())
}
fn optional_slot_fields(report: String, cap: Option<usize>, bound: usize, peak: Option<usize>) -> R<String> {
    let Some(cap) = cap else { return Ok(report); };
    let mut out = report.strip_suffix("}\n").ok_or("DPM typed: invalid report framing")?.to_owned();
    out.push_str(&format!(",\"slot_budget\":{cap},\"max_live_scalar_slots\":{bound}"));
    if let Some(peak)=peak { out.push_str(&format!(",\"peak_live_scalar_slots\":{peak}")); }
    out.push_str("}\n");
    Ok(out)
}
fn typed_verified_project(root: &Path, expected: &str, budget: &str, run: bool, slots: Option<usize>) -> R<String> {
    let budget = typed_pin_budget(expected,budget)?;
    let state = typed_locked(root)?;
    let lock_sha = digest(state.lock.as_bytes());
    if lock_sha != expected {
        return Err("DPM typed: independently pinned lock SHA256 mismatch".into());
    }
    // A validated Module's encoded wire is already bounded. Its exact
    // length is a tighter allocation/read bound than a global artifact cap.
    let artifact = read_regular(&root.join(ARTIFACT), state.ir.len())?;
    if artifact != state.ir.as_bytes() {
        return Err("DPM typed: artifact differs from canonical locked IR".into());
    }
    let plan = super::genesis_typed_aux::plan(&state.module, "main")?;
    plan.require_budget(budget)?;
    if let Some(cap)=slots{plan.require_slot_budget(cap)?;}
    let artifact_sha = digest(&artifact);
    let mut report = format!(r#"{{"profile":"genesis-typed-project-verified-v1","project":"{}","version":"{}","manifest_format":{},"lock_sha256":"{}","ir_sha256":"{}","artifact_verified":true,"scope":"pure typed IR; not authentication or OS isolation","function":"main","budget":{},"max_fuel":{},"max_call_depth":{},"max_frame_stack":{},"max_frame_locals":{},"executed":{}"#,
        state.name, state.version, state.manifest_format, lock_sha, artifact_sha, budget,
        plan.max_fuel, plan.max_call_depth, plan.max_frame_stack, plan.max_frame_locals,run);
    let mut peak=None;
    if run {
        let outcome = if let Some(cap)=slots {
            let bounded=genesis_typed_vm::execute_with_slot_budget(&state.module,"main",&[],budget,cap)?;
            peak=Some(bounded.peak_slots); bounded.report
        } else {genesis_typed_vm::execute(&state.module, "main", &[], budget, 0)?};
        if outcome.fuel_used > plan.max_fuel || outcome.fuel_used > budget {
            return Err("DPM typed: VM exceeded verified resource envelope".into());
        }
        report.push_str(&format!(",{},\"fuel_used\":{}", typed_outcome_json(&outcome.outcome,true)?,outcome.fuel_used));
    }
    report.push_str("}\n");
    optional_slot_fields(report,slots,plan.max_live_scalar_slots,peak)
}

// A portable package is uncompressed with no path records or scripts:
// fixed magic, big-endian u32 length + exact bytes for each field. Manifest
// determines number and order of raw unit fields. There is only one possible
// framing, and every trailing byte is rejected. All reads are bounded.
const PACKAGE: &str = "project.durpkg";
const PACKAGE_MAGIC: &[u8] = b"DURPKG 1\n";
const MAX_PACKAGE_IR: usize = 262_144;
const MAX_PACKAGE: usize = PACKAGE_MAGIC.len() + (MAX_AUX_MODULES + 4) * 4
    + MAX_MANIFEST + MAX_SOURCE + MAX_MULTI_LOCK + MAX_PACKAGE_IR;

fn package_append(out: &mut Vec<u8>, bytes: &[u8]) -> R<()> {
    let len = u32::try_from(bytes.len()).map_err(|_| "DPM package: field overflow")?;
    let total = out.len().checked_add(4).and_then(|n| n.checked_add(bytes.len()))
        .ok_or("DPM package: size overflow")?;
    if total > MAX_PACKAGE {return Err("DPM package: size limit".into());}
    out.extend_from_slice(&len.to_be_bytes());
    out.extend_from_slice(bytes);
    Ok(())
}

fn package_take<'a>(input: &mut &'a [u8], limit: usize) -> R<&'a [u8]> {
    let (header, rest) = input.split_at_checked(4).ok_or("DPM package: truncated field length")?;
    let len = u32::from_be_bytes(header.try_into().map_err(|_|"DPM package: malformed length")?) as usize;
    if len > limit {return Err("DPM package: bounded field exceeded".into());}
    let (bytes, remainder) = rest.split_at_checked(len).ok_or("DPM package: truncated field")?;
    *input = remainder;
    Ok(bytes)
}

fn package_report(state: &TypedSnapshot, sha: &str, budget: u64,
    plan: &super::genesis_typed_aux::Plan, action: &str) -> String {
    format!(r#"{{"profile":"genesis-typed-package-v1","action":"{action}","project":"{}","version":"{}","manifest_format":{},"source_count":{},"package_sha256":"{sha}","lock_sha256":"{}","ir_sha256":"{}","budget":{budget},"max_fuel":{},"max_call_depth":{},"max_frame_stack":{},"max_frame_locals":{},"executed":false}}"#,
        state.name,state.version,state.manifest_format,state.sources.len(),digest(state.lock.as_bytes()),digest(state.ir.as_bytes()),
        plan.max_fuel,plan.max_call_depth,plan.max_frame_stack,plan.max_frame_locals)+"\n"
}

fn package_export(root: &Path, lock_pin: &str, budget: &str) -> R<String> {
    let budget = typed_pin_budget(lock_pin,budget)?;
    root_directory(root)?;
    let manifest = read_regular(&root.join(MANIFEST),MAX_MANIFEST)?;
    let mut pkg = PACKAGE_MAGIC.to_vec();
    package_append(&mut pkg,&manifest)?;
    let state = typed_snapshot_from(&manifest,&mut |file,limit|{
        let bytes = read_regular(&root.join(file),limit)?;
        package_append(&mut pkg,&bytes)?;
        Ok(bytes)
    })?;
    if digest(state.lock.as_bytes()) != lock_pin {
        return Err("DPM package: independently pinned lock SHA256 mismatch".into());
    }
    let raw_lock = read_regular(&root.join(LOCK),state.lock.len())?;
    if raw_lock != state.lock.as_bytes(){return Err("DPM package: lock mismatch".into());}
    let artifact = read_regular(&root.join(ARTIFACT),state.ir.len())?;
    if artifact != state.ir.as_bytes(){return Err("DPM package: artifact differs from canonical locked IR".into());}
    if artifact.len() > MAX_PACKAGE_IR {return Err("DPM package: IR size limit".into());}
    let plan = super::genesis_typed_aux::plan(&state.module,"main")?;
    plan.require_budget(budget)?;
    package_append(&mut pkg,&raw_lock)?;
    package_append(&mut pkg,&artifact)?;
    let sha = digest(&pkg);
    write_new(root,PACKAGE,&pkg)?;
    Ok(package_report(&state,&sha,budget,&plan,"packed"))
}

fn package_admit(bytes: &[u8], pin: &str, budget: u64) -> R<(TypedSnapshot,super::genesis_typed_aux::Plan)> {
    if bytes.len() > MAX_PACKAGE || digest(bytes) != pin {
        return Err("DPM package: independently pinned package SHA256 mismatch or size limit".into());
    }
    let mut input = bytes.strip_prefix(PACKAGE_MAGIC).ok_or("DPM package: unsupported magic")?;
    let manifest = package_take(&mut input,MAX_MANIFEST)?;
    let state = typed_snapshot_from(manifest,&mut |_file,limit|Ok(package_take(&mut input,limit)?.to_vec()))?;
    let lock = package_take(&mut input,state.lock.len())?;
    if lock != state.lock.as_bytes() {return Err("DPM package: embedded lock mismatch".into());}
    let ir = package_take(&mut input,state.ir.len())?;
    if ir != state.ir.as_bytes(){return Err("DPM package: embedded IR mismatch".into());}
    if !input.is_empty(){return Err("DPM package: trailing bytes".into());}
    let plan = super::genesis_typed_aux::plan(&state.module,"main")?;
    plan.require_budget(budget)?;
    Ok((state,plan))
}

fn package_load_verified(path: &Path,pin: &str,budget: &str) -> R<(TypedSnapshot,super::genesis_typed_aux::Plan,u64)> {
    let budget=typed_pin_budget(pin,budget)?;
    if path.extension().and_then(|s|s.to_str()) != Some("durpkg") {
        return Err("DPM package: expected .durpkg extension".into());
    }
    let bytes = read_regular(path,MAX_PACKAGE)?;
    let (state,plan) = package_admit(&bytes,pin,budget)?;
    Ok((state,plan,budget))
}

const MAX_PACKAGE_METADATA: usize = 16_384;
struct PackageMetadata { text:String, name:String, version:String, source_count:usize, package_bytes:usize }
/// Canonical metadata from the actual admitted immutable package bytes. No
/// sidecar content, filename, or external descriptive assertion is trusted.
fn package_metadata(path:&Path,pin:&str,budget:&str) -> R<PackageMetadata> {
    let fuel=typed_pin_budget(pin,budget)?;
    if path.extension().and_then(|s|s.to_str())!=Some("durpkg") { return Err("DPM metadata: expected .durpkg extension".into()); }
    let raw=read_regular(path,MAX_PACKAGE)?;
    let (state,plan)=package_admit(&raw,pin,fuel)?;
    // Extract lengths from the same immutable byte snapshot, after full package
    // admission. All source names/hashes come from the verified manifest.
    let mut fields=raw.strip_prefix(PACKAGE_MAGIC).ok_or("DPM metadata: unsupported package magic")?;
    let manifest=package_take(&mut fields,MAX_MANIFEST)?;
    if digest(manifest)!=state.manifest_sha256 { return Err("DPM metadata: manifest mismatch".into()); }
    let mut sources=String::new();
    for (name,sha) in &state.sources {
        let source=package_take(&mut fields,MAX_SOURCE)?;
        if digest(source)!=*sha { return Err("DPM metadata: source mismatch".into()); }
        sources.push_str(&format!("source {name} {sha} {}\n",source.len()));
    }
    let lock=package_take(&mut fields,state.lock.len())?;
    let ir=package_take(&mut fields,state.ir.len())?;
    if lock!=state.lock.as_bytes() || ir!=state.ir.as_bytes() || !fields.is_empty() { return Err("DPM metadata: lock/IR framing mismatch".into()); }
    let text=format!("DURPKGMETA 1\npackage {pin} {}\nname {}\nversion {}\nmanifest {} {} {}\nlock {} {}\nir {} {}\nsources {}\n{sources}max-fuel {}\nmax-call-depth {}\nmax-frame-stack {}\nmax-frame-locals {}\nmax-live-scalar-slots {}\n",
        raw.len(),state.name,state.version,state.manifest_format,state.manifest_sha256,manifest.len(),digest(lock),lock.len(),digest(ir),ir.len(),state.sources.len(),plan.max_fuel,plan.max_call_depth,plan.max_frame_stack,plan.max_frame_locals,plan.max_live_scalar_slots);
    if text.len()>MAX_PACKAGE_METADATA { return Err("DPM metadata: canonical metadata byte limit".into()); }
    Ok(PackageMetadata { text,name:state.name,version:state.version,source_count:state.sources.len(),package_bytes:raw.len() })
}
fn typed_package_metadata(path:&Path,pin:&str,budget:&str) -> R<String> { Ok(package_metadata(path,pin,budget)?.text) }
fn typed_verify_package_metadata(path:&Path,pin:&str,metadata_path:&Path,metadata_pin:&str,budget:&str) -> R<String> {
    typed_pin(metadata_pin)?;typed_pin_budget(pin,budget)?;
    let raw=read_regular(metadata_path,MAX_PACKAGE_METADATA)?;
    if digest(&raw)!=metadata_pin { return Err("DPM metadata: independently pinned metadata SHA256 mismatch".into()); }
    let actual=package_metadata(path,pin,budget)?;
    if raw!=actual.text.as_bytes() { return Err("DPM metadata: differs from canonical admitted package metadata".into()); }
    Ok(format!(r#"{{"profile":"genesis-typed-pinned-package-metadata-v1","project":"{}","version":"{}","package_sha256":"{pin}","metadata_sha256":"{metadata_pin}","package_bytes":{},"source_count":{},"canonical_metadata_verified":true,"package_native_dependencies":false,"linked":false,"signature_verified":false,"executed":false,"wrote_files":false}}"#,actual.name,actual.version,actual.package_bytes,actual.source_count)+"\n")
}

fn package_run_verified(path: &Path, pin: &str, budget: &str, slots: Option<usize>) -> R<String> {
    let (state, plan, budget) = package_load_verified(path, pin, budget)?;
    let (outcome,peak)=if let Some(cap)=slots {
        plan.require_slot_budget(cap)?;
        let bounded=genesis_typed_vm::execute_with_slot_budget(&state.module,"main",&[],budget,cap)?;
        (bounded.report,Some(bounded.peak_slots))
    } else {(genesis_typed_vm::execute(&state.module,"main",&[],budget,0)?,None)};
    if outcome.fuel_used > plan.max_fuel || outcome.fuel_used > budget {
        return Err("DPM package: VM exceeded verified resource envelope".into());
    }
    let report=format!(
        r#"{{"profile":"genesis-typed-package-run-v1","project":"{}","version":"{}","package_sha256":"{pin}","lock_sha256":"{}","ir_sha256":"{}","signature_verified":false,"scope":"pure typed IR; not authentication or OS isolation","budget":{budget},"max_fuel":{},"max_call_depth":{},"max_frame_stack":{},"max_frame_locals":{},"executed":true,{},"fuel_used":{}}}"#,
        state.name, state.version, digest(state.lock.as_bytes()), digest(state.ir.as_bytes()),
        plan.max_fuel, plan.max_call_depth, plan.max_frame_stack, plan.max_frame_locals,
        typed_outcome_json(&outcome.outcome, true)?, outcome.fuel_used
    ) + "\n";
    optional_slot_fields(report,slots,plan.max_live_scalar_slots,peak)
}

fn package_verify(path: &Path,pin: &str,budget: &str,output_root: Option<&Path>,slots: Option<usize>) -> R<String> {
    let (state,plan,budget) = package_load_verified(path,pin,budget)?;
    if let Some(cap)=slots{plan.require_slot_budget(cap)?;}
    if let Some(root)=output_root {
        root_directory(root)?;
        // Fixed basename, verified canonical generated IR; never extract any
        // source path from package bytes. Publication cannot clobber.
        write_new(root,ARTIFACT,state.ir.as_bytes())?;
    }
    optional_slot_fields(package_report(&state,pin,budget,&plan,if output_root.is_some(){"imported-ir"}else{"verified"}),slots,plan.max_live_scalar_slots,None)
}

/// Content-addressed local registry: explicit trusted pin, same bounded package
/// admission as direct verification, fixed digest basename, no dependency
/// resolution, signing or remote registry. Root must already exist.
fn registry_location(root: &Path, pin: &str, budget: &str) -> R<PathBuf> {
    typed_pin_budget(pin, budget)?;
    root_directory(root)?;
    Ok(root.join(format!("{pin}.durpkg")))
}

fn registry_publish(root: &Path, path: &Path, pin: &str, budget: &str, slots: Option<usize>) -> R<String> {
    let location = registry_location(root, pin, budget)?;
    let admitted_budget = typed_pin_budget(pin, budget)?;
    if path.extension().and_then(|s| s.to_str()) != Some("durpkg") {
        return Err("DPM registry: expected .durpkg extension".into());
    }
    let bytes = read_regular(path, MAX_PACKAGE)?;
    let (state, plan) = package_admit(&bytes, pin, admitted_budget)?;
    if let Some(cap) = slots {
        plan.require_slot_budget(cap)?;
    }
    // Stage only admitted bytes, never re-read the input, never overwrite a
    // previously published object (even if it is byte-identical).
    let name = location.file_name().and_then(|n| n.to_str())
        .ok_or("DPM registry: invalid digest filename")?;
    let report = optional_slot_fields(
        package_report(&state, pin, admitted_budget, &plan, "registry-published"),
        slots, plan.max_live_scalar_slots, None)?;
    // Avoid even staging temporary bytes for an already existing entry.
    // The following no-replace hard-link publication is still authoritative
    // for concurrent publishers that race this informational pre-check.
    match fs::symlink_metadata(&location) {
        Ok(_) => return Err("DPM registry: digest entry already exists".into()),
        Err(e) if e.kind() == ErrorKind::NotFound => {}
        Err(e) => return Err(fs_err("inspect registry entry", &location, e)),
    }
    write_new(root, name, &bytes)?;
    Ok(report)
}

fn registry_access(root: &Path, pin: &str, budget: &str, slots: Option<usize>, run: bool) -> R<String> {
    let location = registry_location(root, pin, budget)?;
    if run {
        package_run_verified(&location, pin, budget, slots)
    } else {
        package_verify(&location, pin, budget, None, slots)
    }
}

/// Reconstruct an editable, locked project from an admitted immutable package.
/// Only the manifest's already validated, portable source basenames and three
/// fixed metadata files are ever created. No extraction paths from raw fields.
fn registry_restore(root: &Path, pin: &str, budget: &str, slots: Option<usize>, output: &Path) -> R<String> {
    let path = registry_location(root, pin, budget)?;
    let admitted_budget = typed_pin_budget(pin, budget)?;
    let bytes = read_regular(&path, MAX_PACKAGE)?;
    let (state, plan) = package_admit(&bytes, pin, admitted_budget)?;
    if let Some(cap) = slots {
        plan.require_slot_budget(cap)?;
    }
    let report = optional_slot_fields(
        package_report(&state, pin, admitted_budget, &plan, "registry-restored"),
        slots, plan.max_live_scalar_slots, None)?;
    // Read a second time only from the same immutable in-memory bytes. All
    // names come from package_admit's strict manifest and all contents match
    // the already admitted canonical source, lock and generated IR.
    let mut fields = bytes.strip_prefix(PACKAGE_MAGIC).ok_or("DPM registry: invalid package")?;
    let manifest = package_take(&mut fields, MAX_MANIFEST)?;
    if digest(manifest) != state.manifest_sha256 {
        return Err("DPM registry: manifest recheck mismatch".into());
    }
    let mut files = vec![(MANIFEST, manifest)];
    for (name, sha) in &state.sources {
        let data = package_take(&mut fields, MAX_SOURCE)?;
        if digest(data) != *sha {
            return Err("DPM registry: source recheck mismatch".into());
        }
        files.push((name.as_str(), data));
    }
    let raw_lock = package_take(&mut fields, state.lock.len())?;
    let artifact = package_take(&mut fields, state.ir.len())?;
    if raw_lock != state.lock.as_bytes() || artifact != state.ir.as_bytes() || !fields.is_empty() {
        return Err("DPM registry: lock/IR recheck mismatch".into());
    }
    files.extend([(LOCK, raw_lock), (ARTIFACT, artifact)]);
    // Do not repurpose an existing root. Ordinary errors attempt rollback of
    // only files this invocation successfully created. A hostile concurrent
    // directory replacement is outside the documented local DPM model.
    fs::create_dir(output).map_err(|e| fs_err("create new restored project", output, e))?;
    let mut created = Vec::new();
    for (name, data) in files {
        if let Err(reason) = write_new(output, name, data) {
            let mut rollback_failures = 0;
            for entry in created.iter().rev() {
                if fs::remove_file(output.join(entry)).is_err() {
                    rollback_failures += 1;
                }
            }
            if fs::remove_dir(output).is_err() {
                rollback_failures += 1;
            }
            return Err(if rollback_failures == 0 {reason} else {
                format!("{reason}; DPM registry: restore rollback incomplete ({rollback_failures} entries)")
            });
        }
        created.push(name);
    }
    Ok(report)
}

/// Discover locally stored, self-consistent objects; unlike pin-based
/// verification, the filename is not a trusted external claim. The report
/// is intentionally unsigned/unexecuted and fails closed on any invalid entry.
fn registry_inventory(root: &Path, budget: &str, slots: Option<usize>) -> R<String> {
    const MAX_ENTRIES: usize = 32;
    const MAX_TOTAL_BYTES: usize = 4 * 1024 * 1024;
    let budget_value = typed_pin_budget(&"0".repeat(64), budget)?;
    root_directory(root)?;
    let mut names = Vec::new();
    for entry in fs::read_dir(root).map_err(|e| fs_err("list registry", root, e))? {
        let entry = entry.map_err(|e| fs_err("read registry member", root, e))?;
        if names.len() == MAX_ENTRIES {
            return Err("DPM registry: inventory object count limit".into());
        }
        let name = entry.file_name().into_string().map_err(|_| "DPM registry: non-UTF8 member")?;
        let pin = name.strip_suffix(".durpkg").ok_or("DPM registry: noncanonical member")?;
        typed_pin_budget(pin, budget)?;
        names.push(name);
    }
    names.sort_unstable();
    let mut total_bytes = 0usize;
    let mut reports = Vec::new();
    for name in names {
        let pin = name.strip_suffix(".durpkg").ok_or("DPM registry: noncanonical digest name")?;
        let data = read_regular(&root.join(&name), MAX_PACKAGE)?;
        total_bytes = total_bytes.checked_add(data.len()).ok_or("DPM registry: size overflow")?;
        if total_bytes > MAX_TOTAL_BYTES {
            return Err("DPM registry: inventory aggregate byte limit".into());
        }
        let (state, plan) = package_admit(&data, pin, budget_value)?;
        if let Some(cap) = slots {
            plan.require_slot_budget(cap)?;
        }
        let mut report = optional_slot_fields(
            package_report(&state, pin, budget_value, &plan, "self-consistent-local-object"),
            slots, plan.max_live_scalar_slots, None)?;
        report.truncate(report.trim_end().len());
        reports.push(report);
    }
    Ok(format!(r#"{{"profile":"genesis-typed-registry-inventory-v1","scope":"local self-consistency only; no trusted external pins","signature_verified":false,"executed":false,"entry_count":{},"total_bytes":{total_bytes},"entries":[{}]}}"#, reports.len(),reports.join(","))+"\n")
}

fn typed_initialize(root: &Path) -> R<String> {
    let name = root
        .file_name()
        .and_then(|n| n.to_str())
        .filter(|n| portable_slug(n))
        .ok_or("DPM typed: new directory name must be a portable lowercase slug")?;
    fs::create_dir(root).map_err(|e| fs_err("create new project directory", root, e))?;
    write_new(
        root,
        MANIFEST,
        typed_manifest_text(name, "0.1.0", "main.dur").as_bytes(),
    )?;
    write_new(root, "main.dur", TYPED_STARTER)?;
    Ok(format!("Created typed project {name}\n"))
}

// Project entry and test signatures are explicitly nullary Int. A Bool
// result would violate admission, so refuse instead of interpreting it as
// an integer. The run report matches the typed VM JSON schema; the distinct
// suite report keeps decimal strings for signed int test results.
fn typed_outcome_json(outcome: &genesis_typed_vm::Outcome, typed_value: bool) -> R<String> {
    use genesis_typed_vm::{Outcome, TrapKind, Value};
    Ok(match outcome {
        Outcome::Value(Value::Int(n)) if typed_value => {
            format!(r#""outcome":"returned","value":{{"int":"{n}"}}"#)
        }
        Outcome::Value(Value::Int(n)) => format!(r#""outcome":"returned","value":"{n}""#),
        Outcome::Value(Value::Bool(_)) => {
            return Err("DPM typed: unexpected Bool result for Int entry".into());
        }
        Outcome::Trap(t) => {
            let kind = match t.kind {
                TrapKind::Overflow => "overflow",
                TrapKind::DivisionByZero => "division_by_zero",
                TrapKind::InvalidShift => "invalid_shift",
                TrapKind::FuelExhausted => "fuel_exhausted",
            };
            format!(
                r#""outcome":"trapped","trap":{{"kind":"{kind}","function":"{}","pc":{},"span":[{},{}]}}"#,
                t.function, t.pc, t.span.0, t.span.1
            )
        }
    })
}
fn typed_run_report(module: &genesis_typed::Module) -> R<String> {
    let report = genesis_typed_vm::execute(module, "main", &[], FUEL, 0)?;
    let outcome = typed_outcome_json(&report.outcome, true)?;
    Ok(format!(
        r#"{{"profile":"genesis-typed-vm-v1",{outcome},"fuel_used":{},"trace_truncated":{},"trace":[]}}"#,
        report.fuel_used, report.trace_truncated
    ) + "\n")
}
fn typed_suite_report(state: &TypedSnapshot, fuel: u64) -> R<TestSuiteReport> {
    use genesis_typed::ScalarType;
    use genesis_typed_vm::{Outcome, Value};
    let tests: Vec<_> = state
        .module
        .functions
        .iter()
        .filter(|f| f.name.starts_with("test_"))
        .collect();
    if tests.is_empty() || tests.len() > MAX_TESTS {
        return Err(format!(
            "DPM typed: expected 1..={MAX_TESTS} test_ functions"
        ));
    }
    if tests
        .iter()
        .any(|f| !f.params.is_empty() || f.ret != ScalarType::Int)
    {
        return Err("DPM typed: every test_ function must be nullary signed int (Bool is not a test result)".into());
    }
    let mut entries = Vec::with_capacity(tests.len());
    let mut passed = 0usize;
    let mut fuel_used = 0u64;
    for f in &tests {
        let r = genesis_typed_vm::execute(&state.module, &f.name, &[], fuel, 0)?;
        let ok = matches!(r.outcome, Outcome::Value(Value::Int(0)));
        passed += usize::from(ok);
        fuel_used = fuel_used
            .checked_add(r.fuel_used)
            .ok_or("DPM typed: suite fuel accounting overflow")?;
        entries.push(format!(
            r#"{{"name":"{}","status":"{}",{},"fuel_used":{}}}"#,
            f.name,
            if ok { "passed" } else { "failed" },
            typed_outcome_json(&r.outcome, false)?,
            r.fuel_used
        ));
    }
    let count = tests.len();
    let failed = count - passed;
    let all_passed = failed == 0;
    let json = format!(
        r#"{{"profile":"genesis-typed-project-test-v1","project":"{}","version":"{}","status":"{}","total":{count},"passed":{passed},"failed":{failed},"max_tests":{MAX_TESTS},"fuel_per_test":{fuel},"fuel_used":{fuel_used},"tests":[{}]}}"#,
        state.name,
        state.version,
        if all_passed { "passed" } else { "failed" },
        entries.join(",")
    ) + "\n";
    Ok(TestSuiteReport {
        json,
        passed: all_passed,
    })
}

/// Run the bounded test suite of a locked typed project. Legacy v1 is never
/// accepted here, even if its source would also be valid under IR8.
pub fn typed_test_project(dir: &str) -> R<TestSuiteReport> {
    typed_suite_report(&typed_locked(&normalized_root(dir)?)?, FUEL)
}

/// Read-only lexical formatting check of every explicitly listed typed source.
/// No lock, type admission, execution, write or automatic project discovery.
pub struct ProjectFormatReport {
    pub json: String,
    pub clean: bool,
}

pub fn typed_format_project(dir: &str) -> R<ProjectFormatReport> {
    let root = normalized_root(dir)?;
    root_directory(&root)?;
    let raw_manifest = read_regular(&root.join(MANIFEST), MAX_MANIFEST)?;
    let (version, name, release, files) = if raw_manifest.starts_with(b"DURPROJECT 3\n") {
        let manifest = parse_multi_manifest(&raw_manifest)?;
        (3, manifest.name, manifest.version, manifest.files)
    } else {
        let manifest = parse_typed_manifest(&raw_manifest)?;
        (2, manifest.name, manifest.version, vec![manifest.entry])
    };
    let mut budget = MAX_SOURCE;
    let mut formatted_budget = MAX_SOURCE;
    let mut clean = true;
    let mut rows = Vec::new();
    for (index, file) in files.iter().enumerate() {
        if index != 0 {
            budget = budget.checked_sub(1).ok_or("DPM fmt: aggregate source byte limit")?;
            formatted_budget = formatted_budget.checked_sub(1).ok_or("DPM fmt: formatted aggregate source byte limit")?;
        }
        let source = read_regular(&root.join(file), budget)?;
        budget -= source.len();
        let text = std::str::from_utf8(&source).map_err(|_| format!("DPM fmt: {file}: invalid UTF-8"))?;
        let formatted = super::format_source(text).map_err(|why| format!("DPM fmt: {file}: {why}"))?;
        formatted_budget = formatted_budget.checked_sub(formatted.len()).ok_or("DPM fmt: formatted aggregate source byte limit")?;
        let repeated = super::format_source(&formatted).map_err(|why| format!("DPM fmt: {file}: {why}"))?;
        if repeated != formatted { return Err(format!("DPM fmt: {file}: non-idempotent formatter result")); }
        let same = source == formatted.as_bytes();
        clean &= same;
        rows.push(format!(
            r#"{{"file":"{file}","status":"{}","source_sha256":"{}","formatted_sha256":"{}"}}"#,
            if same { "clean" } else { "format_needed" }, digest(&source), digest(formatted.as_bytes())
        ));
    }
    let json = format!(
        r#"{{"profile":"genesis-typed-project-fmt-check-v1","project":"{name}","version":"{release}","manifest_format":{version},"manifest_sha256":"{}","clean":{clean},"sources":[{}],"scope":"layout-only","lock_checked":false,"type_checked":false,"wrote_files":false}}"#,
        digest(&raw_manifest), rows.join(",")
    ) + "\n";
    Ok(ProjectFormatReport { json, clean })
}

/// Content-addressed canonical IR artifact cache. Re-admit source and verify
/// the exact pinned lock even on a hit: this is artifact reuse, not an
/// incremental compiler or a shortcut around source validation.
fn typed_cache_artifact(root: &Path, cache: &Path, expected: &str, restore: bool) -> R<String> {
    typed_pin(expected)?;
    let state = typed_locked(root)?;
    let lock_sha = digest(state.lock.as_bytes());
    if lock_sha != expected {
        return Err("DPM typed cache: independently pinned lock SHA256 mismatch".into());
    }
    root_directory(cache)?;
    // Fixed profile and validated lowercase SHA: no user-controlled path.
    let filename = format!("durir8-{lock_sha}.durir");
    let path = cache.join(&filename);
    let mut cache_written = false;
    match fs::symlink_metadata(&path) {
        Ok(_) => {},
        Err(error) if error.kind() == ErrorKind::NotFound && !restore => {
            write_new(cache, &filename, state.ir.as_bytes())?;
            cache_written = true;
        },
        Err(error) => return Err(fs_err("cache artifact", &path, error)),
    }
    let cached = read_regular(&path, state.ir.len())?;
    if cached != state.ir.as_bytes() {
        return Err("DPM typed cache: cached artifact differs from canonical locked IR (will not overwrite)".into());
    }
    if restore {
        // Ordinary project build no-clobber semantics. Preflight an already
        // existing target to avoid changing even directory metadata in the
        // normal refusal case; the staged publisher still handles a race.
        let destination = root.join(ARTIFACT);
        match fs::symlink_metadata(&destination) {
            Ok(_) => return Err("DPM typed cache: project artifact already exists (will not overwrite)".into()),
            Err(error) if error.kind() == ErrorKind::NotFound => {},
            Err(error) => return Err(fs_err("restore target", &destination, error)),
        }
        write_new(root, ARTIFACT, &cached)?;
    }
    let status = if restore { "restored" } else if cache_written { "miss" } else { "hit" };
    Ok(format!(r#"{{"profile":"genesis-typed-ir-cache-v1","project":"{}","version":"{}","manifest_format":{},"lock_sha256":"{lock_sha}","ir_sha256":"{}","cache_file":"{filename}","status":"{status}","cache_written":{cache_written},"project_artifact_written":{restore},"source_readmitted":true,"cache_verified":true,"executed":false,"scope":"canonical IR artifact reuse; not incremental compilation"}}"#,
        state.name, state.version, state.manifest_format, digest(&cached))+"\n")
}

include!("genesis_project_morph.inc");
include!("genesis_project_trinity.inc");
include!("genesis_project_python_trinity.inc");
include!("genesis_project_import.inc");
include!("genesis_project_rust_import.inc");
include!("genesis_project_python_import.inc");
include!("genesis_project_typescript_import.inc");
include!("genesis_project_javascript_import.inc");
include!("genesis_project_c_import.inc");
include!("genesis_project_cpp_import.inc");

const DEPS_FILE: &str = "dur.deps";
const MAX_DEPS_BYTES: usize = 4096;
const MAX_DEPS: usize = 8;

fn parse_dependency_list<'a>(raw: &'a [u8], lock_pin: &str) -> R<Vec<(&'a str,&'a str,&'a str)>> {
    if raw.len() > MAX_DEPS_BYTES { return Err("DPM audit: dependency list byte limit".into()); }
    let text = std::str::from_utf8(raw).map_err(|_| "DPM audit: dependency list must be UTF-8 ASCII")?;
    if !text.ends_with('\n') { return Err("DPM audit: dependency list needs final LF".into()); }
    let mut lines = text.split_terminator('\n');
    if lines.next() != Some("DURDEPS 1") || lines.next() != Some(format!("project-lock {lock_pin}").as_str()) {
        return Err("DPM audit: dependency list format or project lock binding mismatch".into());
    }
    let mut entries = Vec::new();
    let mut previous = None;
    let mut seen_pins = std::collections::BTreeSet::new();
    for line in lines {
        if entries.len() == MAX_DEPS { return Err("DPM audit: dependency count limit (8)".into()); }
        let fields: Vec<_> = line.split(' ').collect();
        let ["package", name, version, pin] = fields.as_slice() else { return Err("DPM audit: malformed package row".into()); };
        if !portable_slug(name) || !version_ok(version) || previous.is_some_and(|p| p >= *name) {
            return Err("DPM audit: noncanonical package identity, duplicate name or order".into());
        }
        typed_pin(pin)?;
        if !seen_pins.insert(*pin) { return Err("DPM audit: duplicate package pin".into()); }
        previous = Some(*name);
        entries.push((*name, *version, *pin));
    }
    Ok(entries)
}

fn verify_dependency_entries(registry: &Path, entries: &[(&str,&str,&str)], fuel: u64) -> R<(usize, Vec<String>)> {
    const MAX_TOTAL_BYTES: usize = 4 * 1024 * 1024;
    root_directory(registry)?;
    let mut total_bytes = 0usize;
    let mut reports = Vec::new();
    for &(name, version, pin) in entries {
        let input = read_regular(&registry.join(format!("{pin}.durpkg")), MAX_PACKAGE.min(MAX_TOTAL_BYTES - total_bytes))?;
        total_bytes += input.len();
        let (package, plan) = package_admit(&input, pin, fuel)?;
        if package.name != name || package.version != version {
            return Err(format!("DPM audit: package identity mismatch for {name} {version}"));
        }
        reports.push(format!(r#"{{"name":"{name}","version":"{version}","package_sha256":"{pin}","lock_sha256":"{}","ir_sha256":"{}","package_bytes":{},"max_fuel":{},"max_live_scalar_slots":{},"verified":true}}"#,
            digest(package.lock.as_bytes()),digest(package.ir.as_bytes()),input.len(),plan.max_fuel,plan.max_live_scalar_slots));
    }
    Ok((total_bytes,reports))
}

/// A closed, independently pinned list of local package inputs. This is
/// verification/audit only: no dependency linking or transitive resolution.
fn typed_audit_dependencies(root: &Path, registry: &Path, lock_pin: &str, deps_pin: &str, budget: &str) -> R<String> {
    let fuel = typed_pin_budget(lock_pin, budget)?;
    typed_pin(deps_pin)?;
    let state = typed_locked(root)?;
    if digest(state.lock.as_bytes()) != lock_pin {
        return Err("DPM audit: independently pinned project lock mismatch".into());
    }
    let raw = read_regular(&root.join(DEPS_FILE), MAX_DEPS_BYTES)?;
    if digest(&raw) != deps_pin {
        return Err("DPM audit: independently pinned dependency list mismatch".into());
    }
    let entries = parse_dependency_list(&raw,lock_pin)?;
    let (total_bytes,reports) = verify_dependency_entries(registry,&entries,fuel)?;
    Ok(format!(r#"{{"profile":"genesis-typed-local-dependency-audit-v1","project":"{}","version":"{}","project_lock_sha256":"{lock_pin}","deps_sha256":"{deps_pin}","dependency_count":{},"total_package_bytes":{total_bytes},"budget_per_package":{fuel},"dependencies":[{}],"scope":"explicit pinned local package inputs only","linked":false,"resolved_transitively":false,"signature_verified":false,"vulnerability_audit":false,"executed":false,"wrote_files":false}}"#,
        state.name,state.version,reports.len(),reports.join(","))+"\n")
}

/// Create a canonical explicit local package list from separately supplied
/// pinned identities. Plan is stdout-only; lock writes one new sidecar.
fn typed_plan_dependencies(root: &Path, registry: &Path, lock_pin: &str, budget: &str, flags: &[&str], publish: bool) -> R<String> {
    let fuel = typed_pin_budget(lock_pin, budget)?;
    let state = typed_locked(root)?;
    if digest(state.lock.as_bytes()) != lock_pin { return Err("DPM deps: independently pinned project lock mismatch".into()); }
    let (groups, tail) = flags.as_chunks::<4>();
    if !tail.is_empty() || groups.len() > MAX_DEPS { return Err("DPM deps: expected up to eight --package NAME VERSION SHA256 groups".into()); }
    let mut supplied = Vec::new();
    for group in groups {
        let ["--package", name, version, pin] = group else { return Err("DPM deps: expected --package NAME VERSION SHA256".into()); };
        if !portable_slug(name) || !version_ok(version) { return Err("DPM deps: invalid package identity".into()); }
        typed_pin(pin)?;
        supplied.push((*name,*version,*pin));
    }
    supplied.sort_unstable();
    let mut raw = format!("DURDEPS 1\nproject-lock {lock_pin}\n");
    for (name,version,pin) in supplied { raw.push_str(&format!("package {name} {version} {pin}\n")); }
    let entries = parse_dependency_list(raw.as_bytes(),lock_pin)?;
    let (total_bytes, _) = verify_dependency_entries(registry,&entries,fuel)?;
    if !publish { return Ok(raw); }
    let destination = root.join(DEPS_FILE);
    match fs::symlink_metadata(&destination) {
        Ok(_) => return Err("DPM deps: dur.deps already exists (will not overwrite)".into()),
        Err(error) if error.kind() == ErrorKind::NotFound => {},
        Err(error) => return Err(fs_err("dependency list target",&destination,error)),
    }
    write_new(root,DEPS_FILE,raw.as_bytes())?;
    Ok(format!(r#"{{"profile":"genesis-typed-dependency-lock-v1","project":"{}","version":"{}","project_lock_sha256":"{lock_pin}","deps_sha256":"{}","dependency_count":{},"total_package_bytes":{total_bytes},"budget_per_package":{fuel},"file":"dur.deps","linked":false,"resolved_transitively":false,"signature_verified":false,"executed":false,"wrote_files":true}}"#,
        state.name,state.version,digest(raw.as_bytes()),entries.len())+"\n")
}

/// Edit the intent of an already pinned dependency list, never the active list.
/// Both old and proposed sets are admitted from immutable local package pins.
fn typed_edit_dependencies(root: &Path, registry: &Path, lock_pin: &str, deps_pin: &str, budget: &str, flags: &[&str], publish: bool) -> R<String> {
    const NEXT: &str = "dur.deps.next";
    let fuel = typed_pin_budget(lock_pin, budget)?;
    typed_pin(deps_pin)?;
    let state = typed_locked(root)?;
    if digest(state.lock.as_bytes()) != lock_pin { return Err("DPM deps-edit: independently pinned project lock mismatch".into()); }
    let old = read_regular(&root.join(DEPS_FILE), MAX_DEPS_BYTES)?;
    if digest(&old) != deps_pin { return Err("DPM deps-edit: independently pinned dependency list mismatch".into()); }
    let mut entries = parse_dependency_list(&old, lock_pin)?;
    verify_dependency_entries(registry, &entries, fuel)?;
    let checked = |name: &str, version: &str, pin: &str| -> R<()> {
        if !portable_slug(name) || !version_ok(version) { return Err("DPM deps-edit: invalid exact package identity".into()); }
        typed_pin(pin)?;
        Ok(())
    };
    let action = match flags {
        ["--add", name, version, pin] => {
            checked(name, version, pin)?;
            if entries.len() == MAX_DEPS || entries.iter().any(|e| e.0 == *name) { return Err("DPM deps-edit: package already present or dependency count limit".into()); }
            entries.push((*name, *version, *pin));
            "add"
        }
        ["--remove", name, version, pin] => {
            checked(name, version, pin)?;
            let index = entries.iter().position(|e| *e == (*name,*version,*pin)).ok_or("DPM deps-edit: exact old package identity absent")?;
            entries.remove(index);
            "remove"
        }
        ["--update", name, old_version, old_pin, new_version, new_pin] => {
            checked(name, old_version, old_pin)?;
            checked(name, new_version, new_pin)?;
            if old_version == new_version || old_pin == new_pin { return Err("DPM deps-edit: update needs a distinct version and package pin".into()); }
            let index = entries.iter().position(|e| *e == (*name,*old_version,*old_pin)).ok_or("DPM deps-edit: exact old package identity absent")?;
            entries[index] = (*name,*new_version,*new_pin);
            "update"
        }
        _ => return Err("DPM deps-edit: expected one --add NAME VERSION SHA256, --remove NAME VERSION SHA256 or --update NAME OLD_VERSION OLD_SHA256 NEW_VERSION NEW_SHA256".into()),
    };
    entries.sort_unstable();
    let mut proposed = format!("DURDEPS 1\nproject-lock {lock_pin}\n");
    for (name,version,pin) in entries { proposed.push_str(&format!("package {name} {version} {pin}\n")); }
    let entries = parse_dependency_list(proposed.as_bytes(),lock_pin)?;
    let (total_bytes, _) = verify_dependency_entries(registry,&entries,fuel)?;
    if !publish { return Ok(proposed); }
    let source_root = fs::canonicalize(root).map_err(|e| fs_err("dependency edit source root",root,e))?;
    let registry_root = fs::canonicalize(registry).map_err(|e| fs_err("dependency edit registry root",registry,e))?;
    if canonical_directory_within(&source_root,&registry_root)? {
        return Err("DPM deps-edit: publication must not write inside registry root".into());
    }
    // Re-read the active inputs before staging a new file. This is not a
    // transactional lock on other processes: callers must control the roots.
    let current = typed_locked(root)?;
    if digest(current.lock.as_bytes()) != lock_pin || digest(&read_regular(&root.join(DEPS_FILE),MAX_DEPS_BYTES)?) != deps_pin {
        return Err("DPM deps-edit: active inputs changed before publication".into());
    }
    let destination = root.join(NEXT);
    match fs::symlink_metadata(&destination) {
        Ok(_) => return Err("DPM deps-edit: dur.deps.next already exists (will not overwrite)".into()),
        Err(error) if error.kind() == ErrorKind::NotFound => {},
        Err(error) => return Err(fs_err("dependency intent target",&destination,error)),
    }
    write_new(root,NEXT,proposed.as_bytes())?;
    Ok(format!(r#"{{"profile":"genesis-typed-dependency-edit-v1","project":"{}","version":"{}","action":"{action}","project_lock_sha256":"{lock_pin}","previous_deps_sha256":"{deps_pin}","proposed_deps_sha256":"{}","dependency_count":{},"total_package_bytes":{total_bytes},"budget_per_package":{fuel},"file":"{NEXT}","active_dependencies_changed":false,"linked":false,"resolved_transitively":false,"signature_verified":false,"executed":false,"wrote_files":true}}"#,
        state.name,state.version,digest(proposed.as_bytes()),entries.len())+"\n")
}

/// Admit the delta produced by one explicit Phase75 intent edit, independently
/// of the staged file's origin. The caller pins both old and proposed lists.
fn dependency_edit_delta(old: &[(&str,&str,&str)], new: &[(&str,&str,&str)]) -> R<&'static str> {
    let mut changes = 0;
    let mut action = "";
    for &(name, version, pin) in old {
        match new.iter().find(|row| row.0 == name) {
            None => { changes += 1; action = "remove"; }
            Some(&(_, new_version, new_pin)) if version != new_version || pin != new_pin => {
                if version == new_version || pin == new_pin { return Err("DPM deps-activate: update requires a distinct version and pin".into()); }
                changes += 1; action = "update";
            }
            Some(_) => {},
        }
    }
    for &(name, _, _) in new {
        if !old.iter().any(|row| row.0 == name) { changes += 1; action = "add"; }
    }
    if changes != 1 { return Err("DPM deps-activate: expected exactly one dependency intent edit".into()); }
    Ok(action)
}

/// Produce a new, editable isolated project from a pinned active snapshot and
/// exact proposed dependency intent. Never replace or extend either input root.
fn typed_activate_dependencies(root: &Path, registry: &Path, lock_pin: &str, old_pin: &str, proposed_pin: &str, budget: &str, output: &Path) -> R<String> {
    let fuel = typed_pin_budget(lock_pin, budget)?;
    typed_pin(old_pin)?;
    typed_pin(proposed_pin)?;
    root_directory(root)?;
    root_directory(registry)?;
    let parent = output.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or_else(|| Path::new("."));
    root_directory(parent)?;
    let parent = fs::canonicalize(parent).map_err(|e| fs_err("activate output parent",parent,e))?;
    let source_root = fs::canonicalize(root).map_err(|e| fs_err("activate source root",root,e))?;
    let registry_root = fs::canonicalize(registry).map_err(|e| fs_err("activate registry root",registry,e))?;
    if canonical_directory_within(&parent,&source_root)? || canonical_directory_within(&parent,&registry_root)? {
        return Err("DPM deps-activate: output must be outside source and registry roots".into());
    }
    let output_name = output.file_name().ok_or("DPM deps-activate: invalid new output basename")?;
    let output = parent.join(output_name);
    // Capture source bytes during actual compiler admission, then copy only
    // this same bounded snapshot; never re-read source for output generation.
    let manifest = read_regular(&root.join(MANIFEST),MAX_MANIFEST)?;
    let mut sources = Vec::new();
    let state = typed_snapshot_from(&manifest,&mut |name,limit|{
        let data = read_regular(&root.join(name),limit)?;
        sources.push((name.to_owned(),data.clone()));
        Ok(data)
    })?;
    let raw_lock = read_regular(&root.join(LOCK),state.lock.len())?;
    if raw_lock != state.lock.as_bytes() || digest(&raw_lock) != lock_pin {
        return Err("DPM deps-activate: independently pinned project lock mismatch".into());
    }
    let plan = super::genesis_typed_aux::plan(&state.module,"main")?;
    plan.require_budget(fuel)?;
    if sources.len() != state.sources.len() || !sources.iter().zip(&state.sources).all(|((name,data),(expected,sha))| name == expected && digest(data) == *sha) {
        return Err("DPM deps-activate: captured source snapshot mismatch".into());
    }
    let old = read_regular(&root.join(DEPS_FILE),MAX_DEPS_BYTES)?;
    let proposed = read_regular(&root.join("dur.deps.next"),MAX_DEPS_BYTES)?;
    if digest(&old) != old_pin || digest(&proposed) != proposed_pin {
        return Err("DPM deps-activate: independently pinned dependency intent mismatch".into());
    }
    let old_entries = parse_dependency_list(&old,lock_pin)?;
    let proposed_entries = parse_dependency_list(&proposed,lock_pin)?;
    let action = dependency_edit_delta(&old_entries,&proposed_entries)?;
    verify_dependency_entries(registry,&old_entries,fuel)?;
    let (total_bytes, _) = verify_dependency_entries(registry,&proposed_entries,fuel)?;
    // Canonical IR regenerated from admitted source, not a possibly stale artifact.
    let mut files = vec![(MANIFEST,manifest.as_slice())];
    files.extend(sources.iter().map(|(name,data)|(name.as_str(),data.as_slice())));
    files.extend([(LOCK,raw_lock.as_slice()),(ARTIFACT,state.ir.as_bytes()),(DEPS_FILE,proposed.as_slice())]);
    // Refuse existing directory/file/symlink. Each file is staged no-clobber;
    // ordinary failure attempts rollback of only the entries created here.
    fs::create_dir(&output).map_err(|e| fs_err("create new activated project",&output,e))?;
    let mut created = Vec::new();
    for (name,data) in files {
        if let Err(reason) = write_new(&output,name,data) {
            let mut rollback_failures = 0;
            for entry in created.iter().rev() {
                if fs::remove_file(output.join(entry)).is_err() { rollback_failures += 1; }
            }
            if fs::remove_dir(&output).is_err() { rollback_failures += 1; }
            return Err(if rollback_failures == 0 { reason } else { format!("{reason}; DPM deps-activate: rollback incomplete ({rollback_failures} entries)") });
        }
        created.push(name);
    }
    Ok(format!(r#"{{"profile":"genesis-typed-dependency-activation-v1","project":"{}","version":"{}","action":"{action}","manifest_format":{},"source_count":{},"project_lock_sha256":"{lock_pin}","previous_deps_sha256":"{old_pin}","active_deps_sha256":"{proposed_pin}","ir_sha256":"{}","dependency_count":{},"total_package_bytes":{total_bytes},"budget":{fuel},"project_max_fuel":{},"new_project":true,"original_project_changed":false,"artifact_regenerated":true,"linked":false,"resolved_transitively":false,"signature_verified":false,"executed":false,"wrote_files":true}}"#,
        state.name,state.version,state.manifest_format,state.sources.len(),digest(state.ir.as_bytes()),proposed_entries.len(),plan.max_fuel)+"\n")
}

/// A numeric, canonical three-component release version. No pre-release or
/// build metadata are part of the current DPM manifest grammar.
fn version_tuple(text: &str) -> R<[u32;3]> {
    if text.len()>32 || !version_ok(text) { return Err("DPM resolve: expected canonical major.minor.patch".into()); }
    let mut result = [0;3];
    for (part,field) in text.split('.').zip(&mut result) {
        *field = part.parse().map_err(|_| "DPM resolve: invalid version component")?;
    }
    Ok(result)
}
struct CatalogEntry { name: String, version: String, numeric: [u32;3], pin: String }
/// A separate stricter catalog, not the existing self-consistency inventory.
/// Every package in the bounded local directory is independently admitted;
/// conflicting exact name/version identities make the entire catalog unusable.
fn dependency_catalog(registry: &Path, fuel: u64) -> R<Vec<CatalogEntry>> {
    const MAX_CATALOG: usize = 32;
    const MAX_TOTAL: usize = 4 * 1024 * 1024;
    root_directory(registry)?;
    let mut names = Vec::new();
    for entry in fs::read_dir(registry).map_err(|e| fs_err("list dependency catalog",registry,e))? {
        let entry = entry.map_err(|e| fs_err("read dependency catalog member",registry,e))?;
        if names.len() == MAX_CATALOG { return Err("DPM catalog: object count limit (32)".into()); }
        let name = entry.file_name().into_string().map_err(|_| "DPM catalog: non-UTF8 member")?;
        let pin = name.strip_suffix(".durpkg").ok_or("DPM catalog: noncanonical member")?;
        typed_pin(pin)?;
        names.push(name);
    }
    names.sort_unstable();
    let mut total = 0;
    let mut entries = Vec::new();
    for name in names {
        let pin = name.strip_suffix(".durpkg").ok_or("DPM catalog: invalid digest filename")?;
        let data = read_regular(&registry.join(&name),MAX_PACKAGE.min(MAX_TOTAL-total))?;
        total += data.len();
        let (state, _) = package_admit(&data,pin,fuel)?;
        let numeric = version_tuple(&state.version)?;
        entries.push(CatalogEntry { name:state.name,version:state.version,numeric,pin:pin.to_owned() });
    }
    entries.sort_unstable_by(|a,b| (&a.name,a.numeric,&a.pin).cmp(&(&b.name,b.numeric,&b.pin)));
    if entries.windows(2).any(|w| w[0].name == w[1].name && w[0].numeric == w[1].numeric) {
        return Err("DPM catalog: conflicting package hashes for an exact name/version".into());
    }
    Ok(entries)
}
fn dependency_catalog_text(entries: &[CatalogEntry]) -> String {
    let mut text = "DURREGISTRY 1\n".to_owned();
    for row in entries { text.push_str(&format!("package {} {} {}\n",row.name,row.version,row.pin)); }
    text
}
fn typed_registry_catalog(registry: &Path,budget: &str) -> R<String> {
    let fuel = typed_pin_budget(&"0".repeat(64),budget)?;
    Ok(dependency_catalog_text(&dependency_catalog(registry,fuel)?))
}
#[derive(Clone, Copy)]
enum DirectRequirement { Exact([u32;3]), Range([u32;3],[u32;3]) }
impl DirectRequirement {
    fn parse(raw: &str) -> R<Self> {
        if raw.len()>68 { return Err("DPM resolve: version requirement length limit".into()); }
        if let Some(text) = raw.strip_prefix(">=") {
            let (lo,hi) = text.split_once(",<").ok_or("DPM resolve: use >=LOWER,<UPPER (exclusive upper)")?;
            let lo=version_tuple(lo)?;let hi=version_tuple(hi)?;
            if lo>=hi { return Err("DPM resolve: empty or reversed version range".into()); }
            return Ok(Self::Range(lo,hi));
        }
        let exact=raw.strip_prefix('=').ok_or("DPM resolve: use =VERSION or >=LOWER,<UPPER")?;
        Ok(Self::Exact(version_tuple(exact)?))
    }
    fn admits(self, candidate:[u32;3]) -> bool {
        match self { Self::Exact(v)=>candidate==v, Self::Range(lo,hi)=>lo<=candidate && candidate<hi }
    }
}
/// Resolve only explicitly requested direct dependencies from an exact pinned
/// catalog snapshot. No output file, linkage or transitive graph is produced.
fn typed_resolve_dependencies(root:&Path,registry:&Path,lock_pin:&str,catalog_pin:&str,budget:&str,flags:&[&str]) -> R<String> {
    let fuel=typed_pin_budget(lock_pin,budget)?;
    typed_pin(catalog_pin)?;
    let state=typed_locked(root)?;
    if digest(state.lock.as_bytes())!=lock_pin { return Err("DPM resolve: independently pinned project lock mismatch".into()); }
    let (groups,tail)=flags.as_chunks::<3>();
    if !tail.is_empty() || groups.len()>MAX_DEPS { return Err("DPM resolve: expected up to eight --require NAME SPEC groups".into()); }
    let mut requirements = std::collections::BTreeMap::new();
    for group in groups {
        let ["--require",name,spec]=group else { return Err("DPM resolve: expected --require NAME SPEC".into()); };
        if !portable_slug(name) || requirements.insert(*name,DirectRequirement::parse(spec)?).is_some() {
            return Err("DPM resolve: invalid or duplicate direct dependency name".into());
        }
    }
    let catalog=dependency_catalog(registry,fuel)?;
    let text=dependency_catalog_text(&catalog);
    if digest(text.as_bytes())!=catalog_pin { return Err("DPM resolve: independently pinned registry catalog mismatch".into()); }
    let mut proposed=format!("DURDEPS 1\nproject-lock {lock_pin}\n");
    for (name,requirement) in requirements {
        // Catalog order is numeric semver; duplicate identities were rejected.
        let selected=catalog.iter().rev().find(|row| row.name==name && requirement.admits(row.numeric))
            .ok_or_else(|| format!("DPM resolve: no admitted direct package satisfies {name}"))?;
        proposed.push_str(&format!("package {} {} {}\n",selected.name,selected.version,selected.pin));
    }
    parse_dependency_list(proposed.as_bytes(),lock_pin)?;
    Ok(proposed)
}

const MAX_GRAPH_BYTES: usize = 16_384;
const MAX_GRAPH_EDGES: usize = 64;
const MAX_GRAPH_SEARCH: usize = 4096;
#[derive(Clone)]
struct GraphRequirement { name: String, spec: String, predicate: DirectRequirement }
impl GraphRequirement {
    fn parse(name:&str,spec:&str) -> R<Self> {
        if !portable_slug(name) { return Err("DPM graph: invalid dependency name".into()); }
        let predicate=DirectRequirement::parse(spec)?;
        Ok(Self { name:name.to_owned(),spec:spec.to_owned(),predicate })
    }
}
/// Exact external graph metadata: one node for every admitted catalog pin,
/// including leaves. Node blocks sorted by pin; requirements sorted by name.
/// No DURPKG parsing changes or inference of dependencies from source.
fn parse_dependency_graph(raw:&[u8],catalog_pin:&str,catalog:&[CatalogEntry]) -> R<Vec<Vec<GraphRequirement>>> {
    if raw.len()>MAX_GRAPH_BYTES { return Err("DPM graph: manifest byte limit".into()); }
    let text=std::str::from_utf8(raw).map_err(|_| "DPM graph: manifest must be ASCII UTF-8")?;
    if !text.ends_with('\n') { return Err("DPM graph: manifest requires final LF".into()); }
    let mut lines=text.split_terminator('\n');
    if lines.next()!=Some("DURGRAPH 1") || lines.next()!=Some(format!("catalog {catalog_pin}").as_str()) {
        return Err("DPM graph: manifest format or pinned catalog binding mismatch".into());
    }
    let mut graph=vec![Vec::<GraphRequirement>::new();catalog.len()];
    let mut current:Option<usize>=None;
    let mut previous_pin=None;
    let mut nodes=0;
    let mut edges=0;
    for line in lines {
        let fields=line.split(' ').collect::<Vec<_>>();
        match fields.as_slice() {
            ["node",pin] => {
                typed_pin(pin)?;
                if previous_pin.is_some_and(|p|p>=*pin) { return Err("DPM graph: duplicate or unsorted node pin".into()); }
                current=Some(catalog.iter().position(|row|row.pin==*pin).ok_or("DPM graph: node pin absent from admitted catalog")?);
                previous_pin=Some(*pin);nodes+=1;
            }
            ["require",name,spec] => {
                let index=current.ok_or("DPM graph: requirement outside node block")?;
                if edges==MAX_GRAPH_EDGES || graph[index].len()==MAX_DEPS || graph[index].last().is_some_and(|r|r.name.as_str()>=*name) {
                    return Err("DPM graph: edge bound, duplicate or unsorted requirement".into());
                }
                graph[index].push(GraphRequirement::parse(name,spec)?);edges+=1;
            }
            _ => return Err("DPM graph: malformed manifest row".into()),
        }
    }
    if nodes!=catalog.len() { return Err("DPM graph: explicit node required for every catalog package".into()); }
    Ok(graph)
}
type Selection=std::collections::BTreeMap<String,usize>;
fn dependency_order(selected:&Selection,graph:&[Vec<GraphRequirement>]) -> Option<Vec<String>> {
    let mut order=Vec::<String>::new();
    while order.len()<selected.len() {
        let (name,_)=selected.iter().find(|(name,index)|!order.contains(name) && graph[**index].iter().all(|edge|order.contains(&edge.name)))?;
        order.push(name.clone());
    }
    Some(order)
}
/// Deterministic lexicographic-name, descending numeric version backtracking.
/// Recompute constraints from the actual branch, never from abandoned choices.
fn solve_dependency_graph(catalog:&[CatalogEntry],graph:&[Vec<GraphRequirement>],roots:&[GraphRequirement],selected:&mut Selection,states:&mut usize) -> R<Option<Selection>> {
    if *states==MAX_GRAPH_SEARCH { return Err("DPM graph: search state limit reached; resolution unknown".into()); }
    *states+=1;
    let mut requirements=std::collections::BTreeMap::<String,Vec<DirectRequirement>>::new();
    for edge in roots.iter().chain(selected.values().flat_map(|index|graph[*index].iter())) {
        requirements.entry(edge.name.clone()).or_default().push(edge.predicate);
    }
    if requirements.len()>MAX_DEPS { return Ok(None); }
    for (name,index) in selected.iter() {
        let Some(constraints)=requirements.get(name) else { return Ok(None); };
        if !constraints.iter().all(|constraint|constraint.admits(catalog[*index].numeric)) { return Ok(None); }
    }
    let Some((name,constraints))=requirements.iter().find(|(name,_)|!selected.contains_key(*name)) else {
        return Ok(dependency_order(selected,graph).map(|_|selected.clone()));
    };
    for (index,row) in catalog.iter().enumerate().rev() {
        if row.name!=*name || !constraints.iter().all(|constraint|constraint.admits(row.numeric)) { continue; }
        selected.insert(name.clone(),index);
        let result=solve_dependency_graph(catalog,graph,roots,selected,states)?;
        selected.remove(name);
        if result.is_some() { return Ok(result); }
    }
    Ok(None)
}
fn typed_resolve_graph(root:&Path,registry:&Path,lock_pin:&str,catalog_pin:&str,manifest:(&Path,&str),budget:&str,flags:&[&str]) -> R<String> {
    let (graph_path,graph_pin)=manifest;
    let fuel=typed_pin_budget(lock_pin,budget)?;
    typed_pin(catalog_pin)?;typed_pin(graph_pin)?;
    let state=typed_locked(root)?;
    if digest(state.lock.as_bytes())!=lock_pin { return Err("DPM graph: independently pinned project lock mismatch".into()); }
    let (groups,tail)=flags.as_chunks::<3>();
    if !tail.is_empty() || groups.len()>MAX_DEPS { return Err("DPM graph: expected up to eight --require NAME SPEC groups".into()); }
    let mut roots=Vec::new();
    for group in groups {
        let ["--require",name,spec]=group else { return Err("DPM graph: expected --require NAME SPEC".into()); };
        roots.push(GraphRequirement::parse(name,spec)?);
    }
    roots.sort_unstable_by(|a,b|a.name.cmp(&b.name));
    if roots.windows(2).any(|w|w[0].name==w[1].name) { return Err("DPM graph: duplicate root requirement".into()); }
    let catalog=dependency_catalog(registry,fuel)?;
    if digest(dependency_catalog_text(&catalog).as_bytes())!=catalog_pin { return Err("DPM graph: independently pinned registry catalog mismatch".into()); }
    let raw=read_regular(graph_path,MAX_GRAPH_BYTES)?;
    if digest(&raw)!=graph_pin { return Err("DPM graph: independently pinned graph manifest mismatch".into()); }
    let graph=parse_dependency_graph(&raw,catalog_pin,&catalog)?;
    let selected=solve_dependency_graph(&catalog,&graph,&roots,&mut Selection::new(),&mut 0)?.ok_or("DPM graph: no acyclic solution within eight package names")?;
    let order=dependency_order(&selected,&graph).ok_or("DPM graph: cyclic selected dependency graph")?;
    let mut report=format!("DURGRAPHLOCK 1\nproject-lock {lock_pin}\ncatalog {catalog_pin}\ngraph {graph_pin}\n");
    for root in roots { report.push_str(&format!("root {} {}\n",root.name,root.spec)); }
    for index in selected.values() {
        let row=&catalog[*index];report.push_str(&format!("package {} {} {}\n",row.name,row.version,row.pin));
    }
    for (name,index) in &selected {
        for edge in &graph[*index] { report.push_str(&format!("edge {name} {} {}\n",edge.name,edge.spec)); }
    }
    for name in order { report.push_str(&format!("order {name}\n")); }
    Ok(report)
}

const GRAPH_LOCK_FILE: &str = "dur.graphlock";
const MAX_GRAPH_LOCK_BYTES: usize = 32_768;
/// Independently pinned lock bytes bind exact inputs and canonical root rows.
/// The entire remaining wire is compared with regenerated solver output.
fn graph_lock_root_flags<'a>(raw:&'a [u8],lock_pin:&str,catalog_pin:&str,graph_pin:&str) -> R<Vec<&'a str>> {
    let text=std::str::from_utf8(raw).map_err(|_| "DPM graph lock: expected ASCII UTF-8")?;
    if !text.ends_with('\n') { return Err("DPM graph lock: final LF required".into()); }
    let mut lines=text.split_terminator('\n');
    if lines.next()!=Some("DURGRAPHLOCK 1") || lines.next()!=Some(format!("project-lock {lock_pin}").as_str()) ||
        lines.next()!=Some(format!("catalog {catalog_pin}").as_str()) || lines.next()!=Some(format!("graph {graph_pin}").as_str()) {
        return Err("DPM graph lock: header or pinned input binding mismatch".into());
    }
    let mut flags=Vec::new();
    let mut previous=None;
    for line in lines {
        if !line.starts_with("root ") { break; }
        let fields=line.split(' ').collect::<Vec<_>>();
        let ["root",name,spec]=fields.as_slice() else { return Err("DPM graph lock: malformed root row".into()); };
        if flags.len()/3==MAX_DEPS || previous.is_some_and(|p|p>=*name) { return Err("DPM graph lock: root count, duplicate or order".into()); }
        GraphRequirement::parse(name,spec)?;
        flags.extend(["--require",*name,*spec]);previous=Some(*name);
    }
    Ok(flags)
}
fn graph_lock_report(plan:&str,action:&str,lock_pin:&str,catalog_pin:&str,graph_pin:&str,wrote:bool) -> String {
    let root_count=plan.lines().filter(|line|line.starts_with("root ")).count();
    let package_count=plan.lines().filter(|line|line.starts_with("package ")).count();
    let edge_count=plan.lines().filter(|line|line.starts_with("edge ")).count();
    format!(r#"{{"profile":"genesis-typed-external-graph-lock-v1","action":"{action}","project_lock_sha256":"{lock_pin}","catalog_sha256":"{catalog_pin}","graph_sha256":"{graph_pin}","graph_lock_sha256":"{}","root_count":{root_count},"package_count":{package_count},"edge_count":{edge_count},"file":"{GRAPH_LOCK_FILE}","canonical_plan_verified":true,"active_dependencies_changed":false,"package_native_dependencies":false,"linked":false,"signature_verified":false,"executed":false,"wrote_files":{wrote}}}"#,digest(plan.as_bytes()))+"\n"
}
/// Publish only a new graph-specific lock; never mutate active dur.deps or the
/// registry. The exact generated plan is already based on pinned inputs.
fn typed_graph_lock(root:&Path,registry:&Path,lock_pin:&str,catalog_pin:&str,manifest:(&Path,&str),budget:&str,flags:&[&str]) -> R<String> {
    root_directory(root)?;root_directory(registry)?;
    let source_root=fs::canonicalize(root).map_err(|e|fs_err("graph lock source root",root,e))?;
    let registry_root=fs::canonicalize(registry).map_err(|e|fs_err("graph lock registry root",registry,e))?;
    if canonical_directory_within(&source_root,&registry_root)? { return Err("DPM graph lock: publication must not write inside registry root".into()); }
    let destination=root.join(GRAPH_LOCK_FILE);
    match fs::symlink_metadata(&destination) {
        Ok(_) => return Err("DPM graph lock: dur.graphlock already exists (will not overwrite)".into()),
        Err(error) if error.kind()==ErrorKind::NotFound => {},
        Err(error) => return Err(fs_err("graph lock target",&destination,error)),
    }
    let plan=typed_resolve_graph(root,registry,lock_pin,catalog_pin,manifest,budget,flags)?;
    if plan.len()>MAX_GRAPH_LOCK_BYTES { return Err("DPM graph lock: canonical lock byte limit".into()); }
    // Recheck the active source lock and graph manifest immediately before
    // staging. As with other DPM profiles, no concurrent mutator freeze.
    let current=typed_locked(root)?;
    if digest(current.lock.as_bytes())!=lock_pin || digest(&read_regular(manifest.0,MAX_GRAPH_BYTES)?)!=manifest.1 {
        return Err("DPM graph lock: pinned inputs changed before publication".into());
    }
    write_new(root,GRAPH_LOCK_FILE,plan.as_bytes())?;
    Ok(graph_lock_report(&plan,"locked",lock_pin,catalog_pin,manifest.1,true))
}
fn typed_verify_graph_lock(root:&Path,registry:&Path,lock_pin:&str,catalog_pin:&str,manifest:(&Path,&str),graph_lock_pin:&str,budget:&str) -> R<String> {
    typed_pin_budget(lock_pin,budget)?;typed_pin(catalog_pin)?;typed_pin(manifest.1)?;typed_pin(graph_lock_pin)?;
    root_directory(root)?;
    let raw=read_regular(&root.join(GRAPH_LOCK_FILE),MAX_GRAPH_LOCK_BYTES)?;
    if digest(&raw)!=graph_lock_pin { return Err("DPM graph lock: independently pinned graph lock mismatch".into()); }
    let flags=graph_lock_root_flags(&raw,lock_pin,catalog_pin,manifest.1)?;
    let plan=typed_resolve_graph(root,registry,lock_pin,catalog_pin,manifest,budget,&flags)?;
    if raw!=plan.as_bytes() { return Err("DPM graph lock: differs from canonical regenerated graph plan".into()); }
    Ok(graph_lock_report(&plan,"verified",lock_pin,catalog_pin,manifest.1,false))
}

/// Dispatch only explicit typed DPM actions. Tests use typed_test_project so
/// the CLI can preserve a deterministic failure report and nonzero exit.
pub fn typed_command(args: &[&str]) -> R<String> {
    match args {
        ["new",dir]=>typed_initialize(&normalized_root(dir)?),
        ["project","lock",dir]=>{
            let root=&normalized_root(dir)?;
            let state=typed_snapshot(root)?;
            write_new(root,LOCK,state.lock.as_bytes())?;
            Ok(format!("Locked typed project {}\n",state.name))
        }
        ["project","check",dir]=>{
            let state=typed_locked(&normalized_root(dir)?)?;
            Ok(format!("OK typed project {} {} ({}; locked; no machine certification)\n",
                state.name,state.version,state.ir.lines().next().ok_or("DPM typed: missing IR header")?))
        }
        ["project",op @ ("verify"|"run-verified"),dir,"--lock-sha256",sha,"--budget",budget]=>typed_verified_project(&normalized_root(dir)?,sha,budget,*op=="run-verified",None),
        ["project",op @ ("verify"|"run-verified"),dir,"--lock-sha256",sha,"--budget",budget,"--slot-budget",slots]=>typed_verified_project(&normalized_root(dir)?,sha,budget,*op=="run-verified",Some(parsed_slot_budget(slots)?)),
        ["project","pack",dir,"--lock-sha256",sha,"--budget",budget]=>package_export(&normalized_root(dir)?,sha,budget),
        ["package","run-verified",file,"--sha256",sha,"--budget",budget]=>package_run_verified(&normalized_root(file)?,sha,budget,None),
        ["package","run-verified",file,"--sha256",sha,"--budget",budget,"--slot-budget",slots]=>package_run_verified(&normalized_root(file)?,sha,budget,Some(parsed_slot_budget(slots)?)),
        ["package","metadata",file,"--sha256",sha,"--budget",budget]=>typed_package_metadata(&normalized_root(file)?,sha,budget),
        ["package","verify-metadata",file,"--sha256",sha,"--metadata",metadata,"--metadata-sha256",metadata_pin,"--budget",budget]=>typed_verify_package_metadata(&normalized_root(file)?,sha,&normalized_root(metadata)?,metadata_pin,budget),
        ["package","verify",file,"--sha256",sha,"--budget",budget]=>package_verify(&normalized_root(file)?,sha,budget,None,None),
        ["package","verify",file,"--sha256",sha,"--budget",budget,"--slot-budget",slots]=>package_verify(&normalized_root(file)?,sha,budget,None,Some(parsed_slot_budget(slots)?)),
        ["package","import",file,"--sha256",sha,"--budget",budget,"--into",dir]=>package_verify(&normalized_root(file)?,sha,budget,Some(&normalized_root(dir)?),None),
        ["registry","publish",dir,file,"--sha256",sha,"--budget",budget]=>registry_publish(&normalized_root(dir)?,&normalized_root(file)?,sha,budget,None),
        ["registry","publish",dir,file,"--sha256",sha,"--budget",budget,"--slot-budget",slots]=>registry_publish(&normalized_root(dir)?,&normalized_root(file)?,sha,budget,Some(parsed_slot_budget(slots)?)),
        ["registry","inventory",dir,"--budget",budget]=>registry_inventory(&normalized_root(dir)?,budget,None),
        ["registry","inventory",dir,"--budget",budget,"--slot-budget",slots]=>registry_inventory(&normalized_root(dir)?,budget,Some(parsed_slot_budget(slots)?)),
        ["registry","restore",dir,"--sha256",sha,"--budget",budget,"--into",output]=>registry_restore(&normalized_root(dir)?,sha,budget,None,&normalized_root(output)?),
        ["registry","restore",dir,"--sha256",sha,"--budget",budget,"--slot-budget",slots,"--into",output]=>registry_restore(&normalized_root(dir)?,sha,budget,Some(parsed_slot_budget(slots)?),&normalized_root(output)?),
        ["registry",op @ ("verify"|"run-verified"),dir,"--sha256",sha,"--budget",budget]=>registry_access(&normalized_root(dir)?,sha,budget,None,*op=="run-verified"),
        ["registry",op @ ("verify"|"run-verified"),dir,"--sha256",sha,"--budget",budget,"--slot-budget",slots]=>registry_access(&normalized_root(dir)?,sha,budget,Some(parsed_slot_budget(slots)?),*op=="run-verified"),
        ["project",op @ ("deps-plan"|"deps-lock"),dir,"--lock-sha256",lock,"--registry",registry,"--budget",budget,flags @ ..]=>typed_plan_dependencies(&normalized_root(dir)?,&normalized_root(registry)?,lock,budget,flags,*op=="deps-lock"),
        ["project",op @ ("deps-edit-plan"|"deps-edit-lock"),dir,"--lock-sha256",lock,"--deps-sha256",deps,"--registry",registry,"--budget",budget,flags @ ..]=>typed_edit_dependencies(&normalized_root(dir)?,&normalized_root(registry)?,lock,deps,budget,flags,*op=="deps-edit-lock"),
        ["project","deps-activate",dir,"--lock-sha256",lock,"--deps-sha256",old,"--proposed-sha256",proposed,"--registry",registry,"--budget",budget,"--into",output]=>typed_activate_dependencies(&normalized_root(dir)?,&normalized_root(registry)?,lock,old,proposed,budget,&normalized_root(output)?),
        ["project","deps-resolve",dir,"--lock-sha256",lock,"--registry",registry,"--catalog-sha256",catalog,"--budget",budget,flags @ ..]=>typed_resolve_dependencies(&normalized_root(dir)?,&normalized_root(registry)?,lock,catalog,budget,flags),
        ["registry","catalog",dir,"--budget",budget]=>typed_registry_catalog(&normalized_root(dir)?,budget),
        ["registry","metadata",dir,"--sha256",sha,"--budget",budget]=>typed_package_metadata(&registry_location(&normalized_root(dir)?,sha,budget)?,sha,budget),
        ["registry","verify-metadata",dir,"--sha256",sha,"--metadata",metadata,"--metadata-sha256",metadata_pin,"--budget",budget]=>typed_verify_package_metadata(&registry_location(&normalized_root(dir)?,sha,budget)?,sha,&normalized_root(metadata)?,metadata_pin,budget),
        ["project","deps-resolve-graph",dir,"--lock-sha256",lock,"--registry",registry,"--catalog-sha256",catalog,"--graph",graph,"--graph-sha256",graph_pin,"--budget",budget,flags @ ..]=>typed_resolve_graph(&normalized_root(dir)?,&normalized_root(registry)?,lock,catalog,(&normalized_root(graph)?,graph_pin),budget,flags),
        ["project","deps-graph-lock",dir,"--lock-sha256",lock,"--registry",registry,"--catalog-sha256",catalog,"--graph",graph,"--graph-sha256",graph_pin,"--budget",budget,flags @ ..]=>typed_graph_lock(&normalized_root(dir)?,&normalized_root(registry)?,lock,catalog,(&normalized_root(graph)?,graph_pin),budget,flags),
        ["project","deps-verify-graph-lock",dir,"--lock-sha256",lock,"--registry",registry,"--catalog-sha256",catalog,"--graph",graph,"--graph-sha256",graph_pin,"--graph-lock-sha256",graph_lock_pin,"--budget",budget]=>typed_verify_graph_lock(&normalized_root(dir)?,&normalized_root(registry)?,lock,catalog,(&normalized_root(graph)?,graph_pin),graph_lock_pin,budget),
        ["project","audit",dir,"--lock-sha256",lock,"--deps-sha256",deps,"--registry",registry,"--budget",budget]=>typed_audit_dependencies(&normalized_root(dir)?,&normalized_root(registry)?,lock,deps,budget),
        ["project",op @ ("cache-build"|"cache-restore"),dir,"--lock-sha256",sha,"--cache",cache]=>typed_cache_artifact(&normalized_root(dir)?,&normalized_root(cache)?,sha,*op=="cache-restore"),
        ["project","convert",dir,"--to",target @ ("c"|"rust"|"go"|"python"|"javascript"|"typescript"|"cpp"|"kotlin"),"--lock-sha256",pin,"--into",output]=>typed_project_convert(&normalized_root(dir)?,target,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","go","--manifest-sha256",pin,"--into",output]=>typed_project_import_go(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","rust","--manifest-sha256",pin,"--into",output]=>typed_project_import_rust(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","python","--manifest-sha256",pin,"--into",output]=>typed_project_import_python(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","typescript","--manifest-sha256",pin,"--into",output]=>typed_project_import_typescript(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","javascript","--manifest-sha256",pin,"--into",output]=>typed_project_import_javascript(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","c","--manifest-sha256",pin,"--into",output]=>typed_project_import_c(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","import-source",dir,"--from","cpp","--manifest-sha256",pin,"--into",output]=>typed_project_import_cpp(&normalized_root(dir)?,pin,&normalized_root(output)?),
        ["project","verify-morph",dir,"--to",target @ ("c"|"rust"|"go"|"python"|"javascript"|"typescript"|"cpp"|"kotlin"),"--lock-sha256",pin,"--target-dir",output]=>typed_project_verify_morph(&normalized_root(dir)?,target,pin,&normalized_root(output)?),
        ["project","doc",dir]=>Ok(typed_doc(&typed_locked(&normalized_root(dir)?)?)),
        ["project","inventory",dir]=>typed_inventory(&typed_locked(&normalized_root(dir)?)?),
        ["project","build",dir]=>{
            let root=&normalized_root(dir)?;
            let state=typed_locked(root)?;
            write_new(root,ARTIFACT,state.ir.as_bytes())?;
            Ok(format!("Built {ARTIFACT}\n"))
        }
        ["project","run",dir]=>typed_run_report(&typed_locked(&normalized_root(dir)?)?.module),
        _=>Err("DPM typed usage: dur-genesis typed new DIR | dur-genesis typed project lock/check/inventory/doc/build/run/test DIR | typed project verify/run-verified/pack DIR --lock-sha256 HEX --budget N | typed project cache-build/cache-restore DIR --lock-sha256 HEX --cache DIR | typed project audit DIR --lock-sha256 HEX --deps-sha256 HEX --registry DIR --budget N | typed project deps-plan/deps-lock DIR --lock-sha256 HEX --registry DIR --budget N [--package NAME VERSION SHA256 ...] | typed project deps-edit-plan/deps-edit-lock DIR --lock-sha256 HEX --deps-sha256 HEX --registry DIR --budget N --add/remove NAME VERSION SHA256 (or --update NAME OLD_VERSION OLD_SHA256 NEW_VERSION NEW_SHA256) | typed project deps-activate DIR --lock-sha256 HEX --deps-sha256 HEX --proposed-sha256 HEX --registry DIR --budget N --into NEW_DIR | typed project deps-resolve DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --budget N [--require NAME SPEC ...] | typed project deps-resolve-graph DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --graph FILE --graph-sha256 HEX --budget N [--require NAME SPEC ...] | typed project deps-graph-lock DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --graph FILE --graph-sha256 HEX --budget N [--require NAME SPEC ...] | typed project deps-verify-graph-lock DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --graph FILE --graph-sha256 HEX --graph-lock-sha256 HEX --budget N | typed registry catalog DIR --budget N | typed registry metadata DIR --sha256 HEX --budget N | typed registry verify-metadata DIR --sha256 HEX --metadata FILE --metadata-sha256 HEX --budget N | typed package metadata FILE --sha256 HEX --budget N | typed package verify-metadata FILE --sha256 HEX --metadata FILE --metadata-sha256 HEX --budget N | typed package verify|run-verified FILE --sha256 HEX --budget N | typed package import FILE --sha256 HEX --budget N --into DIR | typed registry publish DIR FILE --sha256 HEX --budget N [--slot-budget N] | typed registry verify/run-verified DIR --sha256 HEX --budget N [--slot-budget N] | typed registry restore DIR --sha256 HEX --budget N [--slot-budget N] --into NEW_DIR | typed registry inventory DIR --budget N [--slot-budget N]".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn suite_reports_fuel_exhaustion_and_continues() {
        let module = genesis::lower(
            "int test_a(){return 1+2;} int test_z(){return 0;} int main(){return 0;}",
        )
        .unwrap();
        let state = Snapshot {
            name: "suite".into(),
            version: "0.1.0".into(),
            ir: module.encode(),
            module,
            lock: String::new(),
        };
        let r = suite_report(&state, 1).unwrap();
        assert!(!r.passed);
        assert!(r.json.contains(r#""kind":"fuel_exhausted""#));
        assert!(r.json.contains(r#""name":"test_z","status":"passed""#));
    }
    #[test]
    fn typed_suite_reports_fuel_exhaustion_and_continues() {
        let module = genesis_typed::lower(
            "int test_a(){return 1+2;} int test_z(){return 0;} int main(){return 0;}",
        )
        .unwrap();
        let state = TypedSnapshot {
            name: "suite".into(),
            version: "0.1.0".into(),
            ir: module.encode(),
            module,
            lock: String::new(),
            manifest_format: 2,
            manifest_sha256: String::new(),
            sources: Vec::new(),
        };
        // Public fuel is 65536; its static expanded-op bound usually makes
        // exhaustion unreachable. This exercises the same reporter under
        // a deliberately reduced internal budget (typed Ret costs one).
        let r = typed_suite_report(&state, 2).unwrap();
        assert!(!r.passed);
        assert!(r.json.contains(r#""kind":"fuel_exhausted""#));
        assert!(r.json.contains(r#""name":"test_z","status":"passed""#));
    }
}
