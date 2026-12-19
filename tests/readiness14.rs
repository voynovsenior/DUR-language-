use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command, Output},
    sync::atomic::{AtomicU64, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const MANIFEST: &str = include_str!("../examples/readiness14/dur.project");
const MAIN: &str = include_str!("../examples/readiness14/main.dur");
const FORMAT: &str = include_str!("../examples/readiness14/lib/format.dur");

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = env::temp_dir().join(format!(
            "dur-readiness14-{}-{nonce}-{}",
            process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn program(&self, source: &str) -> PathBuf {
        let path = self.0.join("main.dur");
        fs::write(&path, source).unwrap();
        path
    }

    fn bundle(&self) -> PathBuf {
        let path = self.0.join("example package");
        fs::create_dir_all(path.join("lib")).unwrap();
        fs::write(path.join("dur.project"), MANIFEST).unwrap();
        fs::write(path.join("main.dur"), MAIN).unwrap();
        fs::write(path.join("lib/format.dur"), FORMAT).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
}

fn success(out: Output, want: &str) {
    assert!(
        out.status.success(),
        "status {}; stderr: {}",
        out.status,
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), want);
}

fn check_error(src: &Path) -> String {
    let report = cli().arg("check").arg(src).output().unwrap();
    assert!(!report.status.success(), "accepted {}", src.display());
    let text = String::from_utf8(report.stderr).unwrap().to_lowercase();
    assert!(!text.is_empty() && !text.contains("panicked"), "{text}");
    text
}

#[test]
fn types_infer_two_parameters_and_preserve_ordinary_recursion() {
    let dir = Fixture::new();
    let src = dir.program(
        "T choose<T>(T x, T y) { return y; }
         B pick<A, B>(A x, B y) { return y; }
         int sum(int n) { if (n == 0) { return 0; } return n + sum(n - 1); }
         int main() {
            if (pick(0, choose(false, true))) { return pick(0.0, sum(choose(3, 5))); }
            return 0;
         }",
    );
    success(cli().arg("run").arg(src).output().unwrap(), "15");
}

#[test]
fn repeated_type_parameters_require_consistency_and_generic_cycles_fail() {
    let dir = Fixture::new();
    let mismatch = dir.program(
        "T choose<T>(T x, T y) { return y; }
         int main() { return choose(1, 2.0); }",
    );
    let error = check_error(&mismatch);
    assert!(
        ["type", "mismatch", "conflict"]
            .iter()
            .any(|label| error.contains(label)),
        "{error}"
    );

    for source in [
        "T cycle<T>(T x) { return cycle(x); } int main() { return cycle(1); }",
        "T a<T>(T x) { return b(x); }
         T b<T>(T x) { return a(x); }
         int main() { return a(1); }",
    ] {
        let error = check_error(&dir.program(source));
        assert!(
            error.contains("cycle") || error.contains("recurs"),
            "{error}"
        );
    }
}

#[test]
fn manifest_is_verified_before_checking_the_entry() {
    let dir = Fixture::new();
    let root = dir.bundle();
    let manifest = root.join("dur.project");
    for invalid in [
        "name = readiness14\nentry = main.dur\n",
        "name = readiness14\nversion = next\nentry = main.dur\n",
        "name = readiness14\nname = duplicate\nversion = 1.0.0\nentry = main.dur\n",
    ] {
        fs::write(&manifest, invalid).unwrap();
        let out = cli()
            .args(["package", "check-json"])
            .arg(&root)
            .output()
            .unwrap();
        assert!(!out.status.success(), "accepted manifest: {invalid}");
        assert!(
            out.stderr.is_empty(),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        let report = String::from_utf8(out.stdout).unwrap();
        assert_eq!(report.lines().count(), 1, "{report}");
        assert!(
            report.starts_with(r#"{"ok":false,"diagnostic":{"severity":"error","message":"#),
            "{report}"
        );
        assert!(report.trim_end().ends_with("\"}}"), "{report}");
    }
}

#[test]
fn bundle_builds_and_recovers_in_a_native_program_without_network() {
    let dir = Fixture::new();
    let root = dir.bundle();
    success(
        cli()
            .args(["package", "check-json"])
            .arg(&root)
            .current_dir(&dir.0)
            .output()
            .unwrap(),
        r#"{"ok":true,"diagnostic":null}"#,
    );
    let exe = dir
        .0
        .join(format!("readiness output{}", env::consts::EXE_SUFFIX));
    success(
        cli()
            .args(["package", "build"])
            .arg(&root)
            .arg(&exe)
            .current_dir(&dir.0)
            .output()
            .unwrap(),
        "",
    );

    let mut run = Command::new(exe);
    run.env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT")
        .current_dir(&dir.0);
    success(run.output().unwrap(), "141");

    let store = dir.0.join("test storage");
    fs::create_dir(&store).unwrap();
    run.env("DUR_STORAGE_ROOT", &store);
    success(run.output().unwrap(), "141");
    fs::write(store.join("bonus"), [12]).unwrap();
    success(run.output().unwrap(), "149");
}
