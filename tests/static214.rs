//! Static scalar methods in 2.1.4-dev; this is intentionally not dynamic dispatch.
use std::{
    fs,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
};
static COUNTER: AtomicUsize = AtomicUsize::new(0);
struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "dur214-traits-{}-{}",
            std::process::id(),
            COUNTER.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
const DEMO: &str = include_str!("../examples/static214.dur");
#[test]
fn cli_dispatch_across_files_and_argument_evaluation() {
    let dir = Fixture::new();
    let (decl, main) = DEMO.split_once("int main").unwrap();
    // Load the signatures and implementations from one imported module.
    fs::write(dir.0.join("ranks.dur"), format!("module ranks;\n{decl}")).unwrap();
    let entry = dir.0.join("entry.dur");
    fs::write(&entry, format!("import ranks;\nint main{main}")).unwrap();
    for (command, expected) in [("check", "OK"), ("run", "42")] {
        let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg(command)
            .arg(&entry)
            .output()
            .unwrap();
        assert!(
            out.status.success(),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        if command == "run" {
            assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), expected);
        }
    }
}
#[test]
fn rejects_missing_extra_duplicate_and_wrong_methods_even_if_unused() {
    let def = "trait Rank {static Self rank(Self x);}";
    for (imp,call,reason) in [
        ("impl Rank for int {}","0","missing static method"),
        ("impl Rank for int {static bool rank(int v){return true;}}","0","signature mismatch"),
        ("impl Rank for int {static int rank(bool v){return 1;}}","0","signature mismatch"),
        ("impl Rank for int {static int extra(int v){return v;}}","0","undeclared static"),
        ("impl Rank for int {static int rank(int v){return v;} static int rank(int w){return w;}}","0","duplicate static"),
        ("impl Rank for int {static int rank(int v){return true;}}","0","type mismatch"),
        ("impl Rank for int {static int rank(int v){return v;}}","Rank::bool::rank(true)","unknown function"),
        ("impl Rank for int {static int rank(int v){return v;}}","Rank::int::rank(true)","type mismatch"),
        ("trait Other { static int r(Self v); static int r(Self w); }","0","duplicate static"),
    ] {
        let source=format!("{def} {imp} int main(){{return {call};}}");
        let err=durc::next::check(&source).unwrap_err();
        assert!(err.contains(reason),"{source}: {err}");
    }
}

#[test]
fn cli_inherits_static_defaults_across_files_and_uses_selected_overrides() {
    let dir = Fixture::new();
    let demo = include_str!("../examples/defaults214.dur");
    let (api, main) = demo.split_once("impl Rank for int").unwrap();
    // Import/method resolution must not happen until declarations merge.
    fs::write(dir.0.join("api.dur"), format!("module api;\n{api}")).unwrap();
    let entry = dir.0.join("entry.dur");
    fs::write(&entry, format!("import api;\nimpl Rank for int{main}")).unwrap();
    let mut ok = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    let out = ok.arg("run").arg(&entry).output().unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");

    let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["check-json"])
        .arg(&entry)
        .env("PATH", "")
        .output()
        .unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stdout)
    );
}

#[test]
fn checks_inherited_methods_and_keeps_explicit_coherence() {
    let inherited = "trait R {static Self f(Self x){return x;}}";
    let returns_wrong_concrete_type = "trait R {static Self f(Self x){return 12;}}";
    for (definition, implementation, main, reason) in [
        (inherited, "", "R::int::f(1)", "unknown function"),
        (
            inherited,
            "impl R for int {}",
            "R::Self::f(1)",
            "requires scalar",
        ),
        (
            inherited,
            "impl R for int {} impl R for int64 {}",
            "0",
            "duplicate marker impl",
        ),
        (inherited, "impl R for Bytes {}", "0", "requires a scalar"),
        (
            inherited,
            "impl R for int {static bool f(int x){return true;}}",
            "0",
            "signature mismatch",
        ),
        (
            returns_wrong_concrete_type,
            "impl R for bool {}",
            "0",
            "type mismatch",
        ),
        (
            "trait R { static int f(Self x){return R::Self::g(x);} static int g(Self x); }",
            "impl R for int {}",
            "0",
            "missing static method",
        ),
    ] {
        let source = format!("{definition} {implementation} int main(){{return {main};}}");
        let err = durc::next::check(&source).unwrap_err();
        assert!(err.contains(reason), "{source}: {err}");
    }
    let override_ignores_template = format!("{returns_wrong_concrete_type} impl R for bool {{static bool f(bool x){{return x;}}}} int main(){{return 0;}}");
    durc::next::check(&override_ignores_template).unwrap();
    // Ordinary markers still accept the original Copy domain.
    durc::next::check("trait Mark {} impl Mark for Bytes {} int main(){return 0;}").unwrap();
}
