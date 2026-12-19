use durc::next;
use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command},
    time::{SystemTime, UNIX_EPOCH},
};

const EXAMPLE: &str = include_str!("../examples/reborrow214.dur");
const PREFIX: &str = r#"
int combine(ref Bytes lhs, ref Bytes rhs) {
    return bytes_get(borrow_bytes(lhs), 0) + bytes_get(borrow_bytes(rhs), 0);
}
int mixed(ref Bytes lhs, mut ref Bytes rhs) {
    return replace_bytes(rhs, borrow_bytes(lhs));
}
int move_only(own Bytes value) { return 0; }
int main() {
    mut own Bytes owner = own_bytes(bytes_from_hex("2a"));
    mut ref Bytes parent = mut ref owner;
"#;
const EXCLUSIVE_LEAF: &str = "mut ref Bytes child = mut ref parent;";
const SHARED_LEAF: &str = "ref Bytes view = ref child;";

fn source(body: &str) -> String {
    format!("{PREFIX}{body}\n}}\n")
}

#[test]
fn shared_reborrows_coexist_through_the_same_exclusive_path() {
    for valid in [
        "ref Bytes a = ref parent; ref Bytes b = ref parent; return combine(a,b);",
        "ref Bytes a = ref parent; ref Bytes b = ref a; return combine(a,b);",
        "return combine(ref parent,ref parent);",
        "mut ref Bytes child = mut ref parent; ref Bytes a = ref child; ref Bytes b = ref child; return combine(a,b);",
        "mut ref Bytes child = mut ref parent; ref Bytes a = ref child; Bytes snapshot = borrow_bytes(a); return replace_bytes(parent,snapshot);",
        "mut ref Bytes child = mut ref parent; ref Bytes a = ref child; if (true) {return bytes_len(borrow_bytes(a));} return replace_bytes(parent,bytes_from_hex(\"fd\"));",
    ] {
        next::check(&source(valid)).unwrap_or_else(|e| panic!("{valid}: {e}"));
    }
}

#[test]
fn shared_reborrows_retain_active_exclusive_ancestors() {
    for invalid in [
        r#"int status = replace_bytes(child, bytes_from_hex("00")); return bytes_len(borrow_bytes(view));"#,
        r#"int status = replace_bytes(parent, bytes_from_hex("00")); return bytes_len(borrow_bytes(view));"#,
        "return combine(ref owner,view);",
        "return combine(ref parent,view);",
        "int moved = move_only(move owner); return bytes_len(borrow_bytes(view));",
        "return mixed(view, mut ref child);",
        r#"while (true) { int n = bytes_len(borrow_bytes(view)); int m = replace_bytes(parent, bytes_from_hex("22")); } return 0;"#,
    ] {
        let input = source(&format!("{EXCLUSIVE_LEAF}{SHARED_LEAF}{invalid}"));
        let error = next::check(&input).unwrap_err();
        assert!(error.contains("DUR-O002"), "{invalid}: {error}");
    }
}

#[test]
fn shared_bytes_cannot_be_upgraded_to_exclusive() {
    for invalid in [
        "ref Bytes view = ref owner; mut ref Bytes upgraded = mut ref view; return 0;",
        "ref Bytes view = ref parent; return replace_bytes(mut ref view, bytes_from_hex(\"00\"));",
    ] {
        let error = next::check(&source(invalid)).unwrap_err();
        assert!(
            error.contains("mutable borrow operand"),
            "{invalid}: {error}"
        );
    }
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path =
            env::temp_dir().join(format!("dur-214-mixed-reborrow-{}-{stamp}", process::id()));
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
fn cli_checks_mixed_borrows_without_rust_or_cargo() {
    let dir = Temp::new();
    let file = dir.0.join("main.dur");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (good, program) in [
        (true, EXAMPLE.to_owned()),
        (
            false,
            source(&format!(
                "{EXCLUSIVE_LEAF}{SHARED_LEAF}return combine(ref parent,view);"
            )),
        ),
    ] {
        fs::write(&file, program).unwrap();
        let output = Command::new(cli)
            .arg("check-json")
            .arg(&file)
            .env("PATH", &dir.0)
            .env("TEMP", dir.0.join("nonexistent"))
            .env("TMPDIR", dir.0.join("nonexistent"))
            .output()
            .unwrap();
        let report = String::from_utf8_lossy(&output.stdout);
        assert!(
            output.stderr.is_empty(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        assert_eq!(output.status.success(), good, "{report}");
        if !good {
            assert!(
                report.contains("DUR-E-OWNERSHIP") && report.contains("DUR-O002"),
                "{report}"
            );
        }
    }
}
