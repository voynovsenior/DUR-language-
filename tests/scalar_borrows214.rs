use std::{
    env, fs,
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/scalar-borrows214.dur");
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-scalar-loans-{}-{}-{}",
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
    fn put(&self, name: &str, body: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, body).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(verb: &str, entry: &Path) -> Command {
    let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    cli.arg(verb).arg(entry);
    cli
}

#[test]
fn cli_checks_without_cargo_and_runs_scalar_only_without_host_library() {
    let dir = Fixture::new();
    let entry = dir.put("main.dur", DEMO);
    let checked = cli("check-json", &entry)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let native = cli("run", &entry).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");

    let generated = durc::next::emit_rust(DEMO).unwrap();
    assert!(generated.contains("-> &'dur_origin mut i64"));
    assert!(generated.contains("-> &'dur_origin bool"));
    assert!(!generated.contains("mod dur_host"));
}

#[test]
fn permits_pattern_places_scalar_parameter_reads_and_last_use_across_modules() {
    let dir = Fixture::new();
    dir.put(
        "loans.dur",
        r#"
module loans;
pub mut ref bool relay(mut ref bool source) from source { return source; }
pub int add(int value) {
    match (Option<int>::Some(value)) {
        Option::Some(n) => {
            ref int alias = ref n;
            return *alias + n;
        },
        Option::None => {},
    }
    ref int argument = ref value;
    return *argument;
}
"#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
module app scoped;
import loans;
int main() {
    mut bool flag = false;
    mut ref bool returned = loans.relay(mut ref flag);
    *returned = true;
    if (flag) { return loans.add(21); }
    return 0;
}
"#,
    );
    let native = cli("run", &entry).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");
}

#[test]
fn rejects_borrowing_invalid_types_nonexclusive_writes_rebinding_and_escape() {
    for (source, reason) in [
        ("int main(){ int x=1; mut ref int p=mut ref x; return *p; }","requires a mutable scalar binding"),
        ("int main(){ float64 x=1.0; ref int p=ref x; return *p; }","borrow operand"),
        ("int main(){ int x=1; ref int p=ref x; *p=2; return 0; }","mutable scalar reference"),
        ("int main(){ mut bool x=true; mut ref bool p=mut ref x; *p=2; return 0; }","type mismatch in dereference assignment"),
        ("int main(){ int x=1; ref int p=ref x; mut ref int q=mut ref p; return *q; }","shared scalar reference"),
        ("int main(){ int x=1; return *x; }","dereference requires a named scalar reference"),
        ("int main(){ mut int x=1; mut ref int p=mut ref x; *p+=2; return *p; }","expected '='"),
        ("int main(){ mut int x=1; mut int y=2; mut mut ref int p=mut ref x; p=mut ref y; return *p; }","DUR-O003"),
        ("ref int escape(ref int p){return p;} int main(){return 0;}","requires 'from PARAMETER'"),
        ("ref int escape(int p) from p{return ref p;} int main(){return 0;}","borrowed int parameter"),
        ("ref int escape(ref bool p) from p{return p;} int main(){return 0;}","borrowed int parameter"),
        ("mut ref bool escape(ref bool p) from p{return p;} int main(){return 0;}","mut ref bool parameter"),
        ("ref int escape(ref int p) from p{int local=1;return ref local;} int main(){return 0;}","DUR-O005"),
        ("mut ref int escape(mut ref int p, mut ref int other) from p{return mut ref other;} int main(){return 0;}","DUR-O005"),
        ("struct R{ref int item;} int main(){return 0;}","cannot store scalar references"),
        ("int main(){int x=1; Option<ref int> v=Option<ref int>::None;return 0;}","invalid Option/Result payload"),
    ] {
        let error = durc::next::check(source).unwrap_err();
        assert!(error.contains(reason), "{source}: {error}");
    }
}

#[test]
fn direct_access_and_reference_only_arguments_cannot_bypass_live_loans() {
    for (setup, body) in [
        (
            "int both(mut ref int a, mut ref int b){return *a + *b;}",
            "return both(mut ref word, mut ref word);",
        ),
        (
            "int both(mut ref int a,int b){return *a+b;}",
            "return both(mut ref word, word);",
        ),
        ("", "ref int shared=ref word; word=42; return *shared;"),
        (
            "",
            "mut ref int loan=mut ref word; int read=word; return *loan + read;",
        ),
        (
            "mut ref int view(mut ref int n) from n{return mut ref n;}",
            "mut ref int p=view(mut ref word); ref int q=ref p; *p=42; return *q;",
        ),
        (
            "mut ref int view(mut ref int n) from n{return mut ref n;}",
            "mut ref int p=view(mut ref word); ref int q=ref p; word=42; return *q;",
        ),
    ] {
        let source = format!("{setup}\nint main(){{mut int word=21; {body}}}");
        let error = durc::next::check(&source).unwrap_err();
        assert!(error.contains("DUR-O002"), "{source}: {error}");
    }
    durc::next::check("int main(){int input=21; ref int shared=ref input;return input + *shared;}")
        .unwrap();
}
