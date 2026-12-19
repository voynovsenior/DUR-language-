use durc::next;
use std::{env, fs, process::Command};

const OWNER: &str = "mut own Bytes x = own_bytes(bytes_from_hex(\"2a\"));";
const PRE: &str = "int pair(mut ref Bytes a, mut ref Bytes b) { return 1; }
int both(ref Bytes a, ref Bytes b) { return 1; }
int mix(ref Bytes a, mut ref Bytes b) { return 1; }
int take(own Bytes v) { return 1; }";
fn src(body: &str) -> String {
    format!("{PRE} int main() {{ {OWNER} {body} }}")
}
fn pass(body: &str) {
    next::check(&src(body)).unwrap_or_else(|e| panic!("{body}: {e}"))
}
fn fail(body: &str, needle: &str) {
    let error = next::check(&src(body)).unwrap_err();
    assert!(error.contains(needle), "{body}: {error}");
}

#[test]
fn joins_reinitialization_and_shadowing() {
    pass("if (true) { own Bytes y = move x; x = own_bytes(bytes_from_hex(\"aa\")); } return take(move x);");
    fail(
        "if (true) { own Bytes y = move x; } return take(move x);",
        "DUR-O001",
    );
    pass("{ own Bytes x = own_bytes(bytes_from_hex(\"ab\")); own Bytes y = move x; } return take(move x);");
    pass("if (true) { return take(move x); } return take(move x);");
}
#[test]
fn loops_and_short_circuit() {
    fail(
        "while (true) { int n = take(move x); continue; } return 0;",
        "DUR-O001",
    );
    fail(
        "while (true) { int n = take(move x); break; } return take(move x);",
        "DUR-O001",
    );
    pass("while (true) { int n = take(move x); x = own_bytes(bytes_from_hex(\"01\")); continue; } return take(move x);");
    fail(
        "bool a = false && take(move x) == 1; return take(move x);",
        "DUR-O001",
    );
    pass("while (true) { return take(move x); } return take(move x);");
}
#[test]
fn call_argument_and_last_use_loans() {
    pass("mut ref Bytes r = mut ref x; int a = replace_bytes(r, bytes_from_hex(\"00\")); int b = replace_bytes(r, bytes_from_hex(\"aa\")); return take(move x);");
    fail("return mix(ref x, mut ref x);", "DUR-O002");
    fail("mut ref Bytes r = mut ref x; return pair(r,r);", "DUR-O002");
    pass("return both(ref x,ref x);");
    fail(
        "ref Bytes r = ref x; int a = take(move x); return bytes_get(borrow_bytes(r),0);",
        "DUR-O002",
    );
    fail("ref Bytes r = ref x; x = own_bytes(bytes_from_hex(\"00\")); return bytes_get(borrow_bytes(r),0);","DUR-O002");
    pass("ref Bytes r = ref x; ref Bytes r2 = r; int a = both(r,r2); return take(move x);");
    fail(
        "mut mut ref Bytes r = mut ref x; r = mut ref x; return 0;",
        "DUR-O003",
    );
}
#[test]
fn nested_mutable_reborrows_check_live_ancestors_siblings_and_owner() {
    let setup = "mut ref Bytes parent = mut ref x; mut ref Bytes child = parent; mut ref Bytes leaf = child;";
    let use_leaf = r#"int first = replace_bytes(leaf, bytes_from_hex("01"));"#;
    let use_parent = r#"int last = replace_bytes(parent, bytes_from_hex("02"));"#;
    pass(&format!(
        "{setup} {use_leaf} {use_parent} return take(move x);"
    ));
    fail(
        &format!("{setup} {use_parent} {use_leaf} return 0;"),
        "DUR-O002",
    );
    fail(
        &format!("{setup} mut ref Bytes sibling = child; {use_leaf} return 0;"),
        "DUR-O002",
    );
    fail(
        &format!("{setup} int moved = take(move x); {use_leaf} return 0;"),
        "DUR-O002",
    );
    fail(
        &format!(
            r#"{setup} int replaced = replace_bytes(mut ref x, bytes_from_hex("03")); {use_leaf} return 0;"#
        ),
        "DUR-O002",
    );
    fail(
        &format!(
            r#"{setup} while (true) {{ {use_leaf} int second = replace_bytes(parent, bytes_from_hex("02")); }} return 0;"#
        ),
        "DUR-O002",
    );
    pass(&format!(
        r#"{setup} while (true) {{ {use_leaf} break; }} {use_parent} return 0;"#
    ));
    pass(&format!(
        r#"{setup} if (true) {{ {use_leaf} return 1; }} {use_parent} return 0;"#
    ));
    pass(
        r#"mut ref Bytes parent = mut ref x; { mut ref Bytes child = parent; int wrote = replace_bytes(child, bytes_from_hex("42")); } return replace_bytes(parent, bytes_from_hex("07"));"#,
    );
    next::check(
        r#"
        int write(mut ref Bytes incoming) {
            mut ref Bytes child = incoming;
            return replace_bytes(child, bytes_from_hex("21"));
        }
        int main() {
            mut own Bytes x = own_bytes(bytes_from_hex("2a"));
            return write(mut ref x);
        }
    "#,
    )
    .unwrap();
}
#[test]
fn loop_carried_loan_and_short_lived_calls() {
    fail("ref Bytes r = ref x; while (true) { Bytes a = borrow_bytes(r); mut ref Bytes b = mut ref x; } return 0;","DUR-O002");
    pass("ref Bytes r = ref x; while (true) { Bytes a = borrow_bytes(r); mut ref Bytes b = mut ref x; break; } return 0;");
    pass("mut ref Bytes r = mut ref x; int n = replace_bytes(r, bytes_from_hex(\"aa\")); return bytes_get(borrow_bytes(ref x),0);");
    pass("ref Bytes r = ref x; if (false) { return bytes_get(borrow_bytes(r),0); } else { return take(move x); }");
}
#[test]
fn release_binary_check_without_backend_on_path() {
    let dir = env::temp_dir().join(format!("dur-214-no-tools-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let fixture = dir.join("main.dur");
    let manifest = dir.join("dur.project");
    fs::write(
        &manifest,
        "name = Sample\nversion = 1.0.0\nentry = main.dur\n",
    )
    .unwrap();
    for (good, source) in [
        (
            true,
            include_str!("../examples/ownership141.dur").to_owned(),
        ),
        (false, src("int n = take(move x); return take(move x);")),
    ] {
        fs::write(&fixture, &source).unwrap();
        for args in [
            vec!["check", fixture.to_str().unwrap()],
            vec!["check-json", fixture.to_str().unwrap()],
            vec!["package", "check", dir.to_str().unwrap()],
            vec!["package", "check-json", dir.to_str().unwrap()],
        ] {
            let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
                .args(&args)
                .env("PATH", &dir)
                .env("TEMP", dir.join("does-not-exist"))
                .env("TMPDIR", dir.join("does-not-exist"))
                .output()
                .unwrap();
            let text = format!(
                "{}{}",
                String::from_utf8_lossy(&out.stdout),
                String::from_utf8_lossy(&out.stderr)
            );
            assert_eq!(out.status.success(), good, "{args:?}: {text}");
            if !good {
                assert!(text.contains("DUR-O001"), "{args:?}: {text}");
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}
