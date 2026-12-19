use std::{
    env, fs,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/enums214.dur");
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-enum-{}-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
            SEQUENCE.fetch_add(1, Ordering::Relaxed),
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

#[test]
fn cli_checks_and_runs_imported_enum_with_no_toolchain_for_check() {
    let dir = Fixture::new();
    let (definition, source) = DEMO.split_once("Status example").unwrap();
    fs::write(
        dir.0.join("types.dur"),
        format!("module types;\n{definition}"),
    )
    .unwrap();
    let entry = dir.0.join("main.dur");
    fs::write(&entry, format!("import types;\nStatus example{source}")).unwrap();
    let binary = env!("CARGO_BIN_EXE_dur-next");
    let checked = Command::new(binary)
        .arg("check-json")
        .arg(&entry)
        .env("PATH", "")
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let out = Command::new(binary)
        .arg("run")
        .arg(&entry)
        .output()
        .unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");
}

#[test]
fn rejects_bad_enum_declarations_patterns_and_constructor_arguments() {
    let declaration = "enum E { Empty, Value(int, bool) }";
    for (extra, body, expected) in [
        ("", "E e = E::Value(true, true); return 0;", "type mismatch in payload"),
        ("", "E e = E::Value(1); return 0;", "wrong payload arity"),
        ("", "E e = E::None; return 0;", "unknown variant"),
        ("", "E e = E::Empty(1); return 0;", "wrong payload arity"),
        ("", "match (E::Empty) { E::Empty => {return 1;} }", "non-exhaustive match"),
        ("", "match (E::Empty) { E::Empty => {return 1;}, E::Empty => {return 2;} }", "duplicate match arm"),
        ("enum D { Empty }", "match (D::Empty) { E::Empty => {return 1;} }", "wrong enum in match pattern"),
        ("", "match (E::Empty) { E::Empty => {return 1;}, E::Value(value) => {return 2;} }", "wrong match payload arity"),
        ("", "match (E::Empty) { E::Empty => {return 1;}, E::Value(value, value) => {return 2;} }", "duplicate local"),
        ("", "match (E::Empty) { E::Empty => {return 1;}, E::Value(value, okay) => {} } return value;", "unknown variable"),
        ("", "match (E::Empty) { E::Empty => {return 1;}, E::Value(value, okay) => {value = 0;} } return 0;", "immutable binding"),
        ("", "match (E::Empty) { E::Empty => {return 1;}, E::Value(value, okay) => {} }", "not all paths"),
        ("", "match (0) { E::Empty => {return 1;} }", "requires a user-defined enum"),
        ("struct E { int n; }", "return 0;", "duplicate top-level name"),
        ("enum C { A, A }", "return 0;", "duplicate enum variant"),
        ("enum C { A(own Bytes) }", "return 0;", "unsupported payload"),
        ("enum C { A(C) }", "return 0;", "unsupported payload"),
        ("enum C { A(E) }", "return 0;", "unsupported payload"),
    ] {
        let src = format!("{declaration} {extra} int main(){{ {body} }}");
        let err = durc::next::check(&src).unwrap_err();
        assert!(err.contains(expected), "{src}: {err}");
    }
}

#[test]
fn ownership_joins_match_arms_and_checks_unselected_bodies() {
    let source = r#"
enum Choice { Left, Right }
int probe(Choice choice) {
    own Bytes owner = own_bytes(bytes_from_hex("2a"));
    match (choice) {
        Choice::Left => { own Bytes other = move owner; },
        Choice::Right => {},
    }
    return bytes_get(borrow_bytes(ref owner), 0);
}
int main() {return probe(Choice::Right);}
"#;
    let err = durc::next::check(source).unwrap_err();
    assert!(err.contains("DUR-O001"), "{err}");

    let source = r#"
enum Choice { Left, Right }
int main() {
    match (Choice::Left) {
        Choice::Left => { return 42; },
        Choice::Right => {
            own Bytes owner = own_bytes(bytes_from_hex("2a"));
            own Bytes other = move owner;
            return bytes_get(borrow_bytes(ref owner), 0);
        },
    }
}
"#;
    let err = durc::next::check(source).unwrap_err();
    assert!(err.contains("DUR-O001"), "{err}");
}
