use durc::next;
use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

const EXAMPLE: &str = include_str!("../examples/lifetime214.dur");
const HELPERS: &str = r#"
ref Bytes direct(ref Bytes p) from p { return ref p; }
ref Bytes alias(ref Bytes p) from p { ref Bytes q = direct(p); return q; }
ref Bytes inspect(mut ref Bytes p) from p { return ref p; }
int take(own Bytes v) { return 0; }
int both(ref Bytes a, mut ref Bytes b) { return replace_bytes(b,borrow_bytes(a)); }
"#;
const OWNER: &str = r#"mut own Bytes owner = own_bytes(bytes_from_hex("2a"));"#;

fn as_main(body: &str) -> String {
    format!("{HELPERS}\nint main() {{ {OWNER} {body} }}")
}

#[test]
fn tracks_caller_lifetimes_through_nested_calls_and_last_use() {
    for case in [
        "ref Bytes x = alias(direct(ref owner)); int old = bytes_len(borrow_bytes(x)); return take(move owner);",
        r#"ref Bytes x = inspect(mut ref owner); int old = bytes_len(borrow_bytes(x)); return replace_bytes(mut ref owner,bytes_from_hex("7f"));"#,
        "ref Bytes x = alias(ref owner); if (true) {return bytes_len(borrow_bytes(x));} return take(move owner);",
        "ref Bytes x = inspect(mut ref owner); while (false) { int n = bytes_len(borrow_bytes(x)); break; } return take(move owner);",
    ] {
        next::check(&as_main(case)).unwrap_or_else(|e| panic!("{case}: {e}"));
    }
    let recursive = r#"
ref Bytes view(bool flag, ref Bytes p) from p {
    if (flag) { return p; }
    return view(true,p);
}
int main() { own Bytes x = own_bytes(bytes_from_hex("2a")); return bytes_len(borrow_bytes(view(false,ref x))); }
"#;
    next::check(recursive).unwrap();
    let generic = r#"
ref Bytes view<T>(T unused, ref Bytes p) from p { return p; }
int main() { own Bytes x = own_bytes(bytes_from_hex("2a")); return bytes_len(borrow_bytes(view(1,ref x))); }
"#;
    next::check(generic).unwrap();
    assert!(next::emit_rust(generic).unwrap().contains("<'dur_origin,"));
}

#[test]
fn checks_declared_return_origins_before_codegen() {
    for bad in [
        "ref Bytes leak(ref Bytes p) from p { own Bytes local = own_bytes(bytes_from_hex(\"2a\")); return ref local; }",
        "ref Bytes leak(ref Bytes p) from p { { own Bytes p = own_bytes(bytes_from_hex(\"2a\")); return ref p; } }",
        "ref Bytes leak(ref Bytes p,ref Bytes q) from p { return q; }",
        "ref Bytes leak(ref Bytes p,ref Bytes q) from p { return alias(direct(q)); }",
        "ref Bytes leak(ref Bytes p,ref Bytes q) from p { if (true) { return p; } return q; }",
        "ref Bytes leak(ref Bytes p, own Bytes q) from p { return alias(ref q); }",
    ] {
        let source = format!("{HELPERS}\n{bad}\nint main() {{ return 0; }}");
        let error = next::check(&source).unwrap_err();
        assert!(error.contains("DUR-O005"), "{bad}: {error}");
        assert!(next::emit_rust(&source).is_err());
    }
}

#[test]
fn call_result_keeps_origin_and_exclusive_guard_live() {
    for bad in [
        "ref Bytes x = alias(ref owner); int old = take(move owner); return bytes_len(borrow_bytes(x));",
        r#"ref Bytes x = alias(ref owner); int old = replace_bytes(mut ref owner,bytes_from_hex("01")); return bytes_len(borrow_bytes(x));"#,
        "ref Bytes x = inspect(mut ref owner); return bytes_len(borrow_bytes(ref owner)) + bytes_len(borrow_bytes(x));",
        "return both(alias(ref owner),mut ref owner);",
        "ref Bytes x = inspect(mut ref owner); while (true) {int n = bytes_len(borrow_bytes(x)); int status = take(move owner);} return 0;",
    ] {
        let error = next::check(&as_main(bad)).unwrap_err();
        assert!(error.contains("DUR-O002"), "{bad}: {error}");
    }
}

#[test]
fn rejects_missing_misplaced_and_unsupported_annotations() {
    for (bad, expected) in [
        (
            "ref Bytes f(ref Bytes p){return p;}",
            "requires 'from PARAMETER'",
        ),
        (
            "ref Bytes f(ref Bytes p) from u{return p;}",
            "borrowed Bytes parameter",
        ),
        (
            "ref Bytes f(own Bytes p) from p{return ref p;}",
            "borrowed Bytes parameter",
        ),
        (
            "mut ref Bytes f(ref Bytes p) from p{return p;}",
            "mut ref Bytes parameter",
        ),
        (
            "int f(ref Bytes p) from p{return 0;}",
            "requires a 'ref Bytes' or 'mut ref Bytes' result",
        ),
    ] {
        let full = format!("{bad}\nint main() {{ return 0; }}");
        let error = next::check(&full).unwrap_err();
        assert!(error.contains(expected), "{bad}: {error}");
    }
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = env::temp_dir().join(format!("dur-lifetime214-{}-{stamp}", process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[test]
fn cli_reports_lifetime_errors_without_a_host_toolchain() {
    let dir = Temp::new();
    let file = dir.0.join("main.dur");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (source, want) in [
        (EXAMPLE, r#"{"ok":true,"diagnostic":null}"#),
        (
            "ref Bytes leak(ref Bytes p,ref Bytes q) from p {return q;} int main(){return 0;}",
            "DUR-O005",
        ),
        (
            "ref Bytes no_origin(ref Bytes p){return p;} int main(){return 0;}",
            "DUR-E-TYPE",
        ),
    ] {
        fs::write(&file, source).unwrap();
        let result = Command::new(cli)
            .arg("check-json")
            .arg(&file)
            .env("PATH", &dir.0)
            .env("TEMP", dir.0.join("nonexistent"))
            .env("TMPDIR", dir.0.join("nonexistent"))
            .output()
            .unwrap();
        let report = String::from_utf8_lossy(&result.stdout);
        assert!(
            result.stderr.is_empty(),
            "{}",
            String::from_utf8_lossy(&result.stderr)
        );
        assert_eq!(
            result.status.success(),
            want.contains("\"ok\":true"),
            "{report}"
        );
        assert!(report.contains(want), "{report}");
    }
}
