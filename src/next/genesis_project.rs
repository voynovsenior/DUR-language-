//! Bounded, local Genesis project manager. One source file, no dependencies,
//! no network, no native build; the lock checks exact snapshots, not authorship.
//! Project root (final component) and files must be ordinary filesystem entries.
//! Parent directory aliases are not authenticated. Not a sandbox
//! against an adversary concurrently changing the directory during operations.
#![forbid(unsafe_code)]

use super::{genesis, genesis_vm};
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
}
