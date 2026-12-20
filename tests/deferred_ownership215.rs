use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static NEXT: AtomicUsize = AtomicUsize::new(0);
const EXAMPLE: &str = include_str!("../examples/deferred-owner215.dur");
const VALUE: &str = "own_bytes(bytes_from_hex(\"2a\"))";
const PRELUDE: &str = r#"
int read(ref Bytes value) { return bytes_get(borrow_bytes(value), 0); }
int consume(own Bytes value) { return read(ref value); }
own Bytes duplicate(ref Bytes value) { return own_bytes(borrow_bytes(value)); }
"#;

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-deferred-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed),
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn program(&self, source: &str) -> PathBuf {
        let path = self.0.join("main.dur");
        fs::write(&path, source).unwrap();
        path
    }

    fn silent_check(&self, path: &Path) -> Output {
        command("check-json", path)
            .env("PATH", &self.0)
            .output()
            .unwrap()
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn command(verb: &str, path: &Path) -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    command.arg(verb).arg(path);
    command
}

#[test]
fn deferred_owner_initializes_on_each_reachable_path_and_runs_natively() {
    let dir = Fixture::new();
    let cases = [
        EXAMPLE.to_owned(),
        format!("{PRELUDE} int ready(bool skip){{mut own Bytes v; if(skip){{return 0;}} v={VALUE}; return consume(move v);}} int main(){{return ready(false);}}"),
        format!("{PRELUDE} int main(){{mut own Bytes v; Option<int> tag=Option<int>::Some(7); match(tag){{Option::Some(n)=>{{v={VALUE};}},Option::None=>{{v={VALUE};}},}} return read(ref v);}}"),
        format!("{PRELUDE} int main(){{mut own Bytes v; {{mut own Bytes v; v={VALUE}; int used=consume(move v);}} v={VALUE}; v=move v; return read(ref v);}}"),
        format!("{PRELUDE} int main(){{mut int i=0; mut int total=0; while(i<3){{i+=1; mut own Bytes v; if(i==2){{continue;}} v=own_bytes(bytes_from_hex(\"15\")); total+=consume(move v);}} return total;}}"),
    ];
    let mut native = PRELUDE.to_owned();
    for (index, source) in cases.iter().enumerate() {
        let path = dir.program(source);
        let checked = dir.silent_check(&path);
        assert!(checked.status.success(), "{source}: {checked:?}");
        assert_eq!(checked.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
        let body = source.strip_prefix(PRELUDE).unwrap_or(source);
        assert!(body.contains("int main()"));
        native.push_str(&body.replacen("int main()", &format!("int deferred_case_{index}()"), 1));
        native.push('\n');
    }
    // Build the host runtime only once per runner, but check each case's
    // value independently: a different negative sentinel identifies a failure.
    native.push_str("int main() {\n");
    for index in 0..cases.len() {
        native.push_str(&format!(
            "if (deferred_case_{index}() != 42) {{ return -{}; }}\n",
            index + 1
        ));
    }
    native.push_str("return 42; }\n");
    let run = command("run", &dir.program(&native)).output().unwrap();
    assert!(
        run.status.success(),
        "native cases: {}",
        String::from_utf8_lossy(&run.stderr)
    );
    assert_eq!(
        run.stdout, b"42\n",
        "native case returned a failure sentinel"
    );
}

#[test]
fn any_reachable_initialization_gap_is_rejected_without_rust_or_cargo() {
    let dir = Fixture::new();
    for (body, expected) in [
        ("mut own Bytes v; return consume(move v);".into(), "DUR-O006"),
        ("mut own Bytes v; ref Bytes r=ref v; return 0;".into(), "DUR-O006"),
        (format!("mut own Bytes v; if(true){{v={VALUE};}} return read(ref v);"), "DUR-O006"),
        (format!("mut own Bytes v; while(true){{v={VALUE}; break;}} return read(ref v);"), "DUR-O006"),
        (format!("mut own Bytes v; {{mut own Bytes v; v={VALUE};}} return read(ref v);"), "DUR-O006"),
        ("mut own Bytes v; v=duplicate(ref v); return read(ref v);".into(), "DUR-O006"),
        ("mut own Bytes v; v=move v; return read(ref v);".into(), "DUR-O006"),
        (format!("mut own Bytes v; v={VALUE}; int n=consume(move v); return read(ref v)+n;"), "DUR-O001"),
        (format!("mut int i=0; while(i<2){{mut own Bytes v; if(i==0){{v={VALUE}; i+=1; continue;}} return read(ref v);}} return 0;"), "DUR-O006"),
        (format!("mut own Bytes v; mut int i=0; while(i<2){{if(i==1){{break;}} v={VALUE}; i+=1;}} return read(ref v);"), "DUR-O006"),
        (format!("mut own Bytes v; Option<int> tag=Option<int>::Some(1); match(tag){{Option::Some(n)=>{{v={VALUE};}},Option::None=>{{}},}} return read(ref v);"), "DUR-O006"),
    ] {
        let source = format!("{PRELUDE} int main(){{{body}}}");
        let path = dir.program(&source);
        let checked = dir.silent_check(&path);
        let doc = String::from_utf8_lossy(&checked.stdout);
        assert_eq!(checked.status.code(), Some(1), "{source}: {doc}");
        assert!(doc.contains(r#""stage":"ownership""#) && doc.contains(expected), "{source}: {doc}");
    }
}

#[test]
fn deferred_storage_is_not_general_and_never_admitted_to_scalar_profiles() {
    let dir = Fixture::new();
    for declaration in [
        "own Bytes value;",
        "mut Bytes value;",
        "mut ref Bytes value;",
        "mut int value;",
        "mut bool value;",
    ] {
        let path = dir.program(&format!("int main(){{{declaration} return 0;}}"));
        let checked = dir.silent_check(&path);
        let doc = String::from_utf8_lossy(&checked.stdout);
        assert_eq!(checked.status.code(), Some(1), "{declaration}: {doc}");
        assert!(doc.contains("expected '='"), "{declaration}: {doc}");
    }
    let path = dir
        .program("int deferred(){mut own Bytes unused; return 0;} int main(){return deferred();}");
    assert!(dir.silent_check(&path).status.success());
    let deterministic = command("check-deterministic", &path)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert_eq!(deterministic.status.code(), Some(1));
    let native_dir = dir.0.join("no-output");
    for options in [
        vec!["build-c", path.to_str().unwrap(), "deferred"],
        vec![
            "build-freestanding",
            "--target",
            "x86_64-unknown-none",
            path.to_str().unwrap(),
            "deferred",
        ],
    ] {
        let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(options)
            .arg(&native_dir)
            .env("PATH", &dir.0)
            .output()
            .unwrap();
        let err = String::from_utf8_lossy(&out.stderr);
        assert_eq!(out.status.code(), Some(1), "{err}");
        assert!(err.contains("non-scalar statements"), "{err}");
        assert!(!native_dir.exists());
    }
}

#[test]
fn never_calls_remove_only_the_nonreturning_ownership_edge() {
    let dir = Fixture::new();
    let prelude = format!("{PRELUDE} never halt(){{loop{{}}}} void resume(){{return;}} never pair(own Bytes a,own Bytes b){{loop{{}}}} never clash(ref Bytes a, mut ref Bytes b){{loop{{}}}}");
    for (body, expected) in [
        (format!("own Bytes v={VALUE};if(stop){{int n=consume(move v);halt();}}return consume(move v);"), None),
        (format!("mut own Bytes v;if(stop){{halt();}}else{{v={VALUE};}}return read(ref v);"), None),
        (format!("own Bytes v={VALUE};if(stop){{int n=consume(move v);resume();}}return consume(move v);"), Some("DUR-O001")),
        (format!("mut own Bytes v;if(stop){{resume();}}else{{v={VALUE};}}return read(ref v);"), Some("DUR-O006")),
        (format!("own Bytes v={VALUE};if(stop){{int n=consume(move v);int k=consume(move v);halt();}}return 42;"), Some("DUR-O001")),
        (format!("own Bytes v={VALUE};if(stop){{pair(move v,move v);}}return 42;"), Some("DUR-O001")),
        (format!("mut own Bytes v={VALUE};if(stop){{clash(ref v,mut ref v);}}return 42;"), Some("DUR-O002")),
        (format!("own Bytes v={VALUE};if(stop){{int n=consume(move v);halt();}}else{{int k=consume(move v);}}return consume(move v);"), Some("DUR-O001")),
    ] {
        let path = dir.program(&format!("{prelude} int choice(bool stop){{{body}}} int main(){{return choice(false);}}"));
        let check = dir.silent_check(&path);
        let output = String::from_utf8_lossy(&check.stdout);
        if let Some(code) = expected {
            assert_eq!(check.status.code(), Some(1), "{body}: {output}");
            assert!(output.contains(code), "{body}: {output}");
        } else {
            assert!(check.status.success(), "{body}: {output}");
        }
    }
    let body = format!(
        "own Bytes v={VALUE};if(stop){{int taken=consume(move v);halt();}}return consume(move v);"
    );
    let file = dir.program(&format!(
        "{prelude} int choice(bool stop){{{body}}} int main(){{return choice(false);}}"
    ));
    let run = command("run", &file).output().unwrap();
    assert!(
        run.status.success(),
        "native: {}",
        String::from_utf8_lossy(&run.stderr)
    );
    assert_eq!(run.stdout, b"42\n");
}
