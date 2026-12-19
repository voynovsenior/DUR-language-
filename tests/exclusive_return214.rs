use std::{
    env, fs,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/exclusive-return214.dur");
const HELPERS: &str = r#"
mut ref Bytes view(mut ref Bytes owner) from owner { return mut ref owner; }
mut ref Bytes relay(mut ref Bytes owner) from owner { return view(owner); }
ref Bytes share(mut ref Bytes owner) from owner { return ref owner; }
int take(own Bytes owner) { return 0; }
int overlap(mut ref Bytes first, mut ref Bytes second) { return 0; }
"#;
const OWNER: &str = r#"mut own Bytes owner = own_bytes(bytes_from_hex("2a"));"#;
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-exclusive-return-{}-{}-{}",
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
fn cli_checks_without_toolchain_and_native_replacement_preserves_old_snapshot() {
    let dir = Fixture::new();
    let entry = dir.0.join("main.dur");
    fs::write(&entry, DEMO).unwrap();
    let binary = env!("CARGO_BIN_EXE_dur-next");
    let checked = Command::new(binary)
        .arg("check-json")
        .arg(&entry)
        .env("PATH", &dir.0)
        .env("TEMP", dir.0.join("missing"))
        .env("TMPDIR", dir.0.join("missing"))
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
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "142");
    let output = durc::next::emit_rust(DEMO).unwrap();
    assert!(output.contains("-> &'dur_origin mut dur_host::ownership::OwnBytes"));
    assert!(output.contains(": &dur_host::ownership::OwnBytes"));
}

#[test]
fn validates_each_return_against_exclusive_input_identity() {
    for (definition, expected) in [
        ("mut ref Bytes bad(mut ref Bytes p){return p;}", "requires 'from PARAMETER'"),
        ("mut ref Bytes bad(mut ref Bytes p) from missing{return p;}", "mut ref Bytes parameter"),
        ("mut ref Bytes bad(ref Bytes p) from p{return p;}", "mut ref Bytes parameter"),
        ("mut ref Bytes bad(own Bytes p) from p{return mut ref p;}", "mut ref Bytes parameter"),
        ("mut ref Bytes bad(mut ref Bytes p) from p{return ref p;}", "type mismatch in return"),
        ("mut ref Bytes bad(mut ref Bytes p) from p{mut own Bytes local = own_bytes(bytes_from_hex(\"2a\")); return mut ref local;}", "DUR-O005"),
        ("mut ref Bytes bad(mut ref Bytes p) from p{{mut own Bytes p = own_bytes(bytes_from_hex(\"2a\"));return mut ref p;}}", "DUR-O005"),
        ("mut ref Bytes bad(mut ref Bytes p, mut ref Bytes q) from p{return relay(mut ref q);}", "DUR-O005"),
        ("mut ref Bytes bad(bool flag, mut ref Bytes p, mut ref Bytes q) from p{if(flag){return p;}return q;}", "DUR-O005"),
        ("mut ref Bytes bad(mut ref Bytes p, mut ref Bytes q) from p{return p; return q;}", "DUR-O005"),
    ] {
        let source = format!("{HELPERS}\n{definition}\nint main(){{return 0;}}");
        let err = durc::next::check(&source).unwrap_err();
        assert!(err.contains(expected), "{definition}: {err}");
        assert!(durc::next::emit_rust(&source).is_err());
    }
}

#[test]
fn suspends_ancestor_and_owner_while_exclusive_or_shared_descendant_lives() {
    for definition in [
        "mut ref Bytes active = view(mut ref owner); return bytes_len(borrow_bytes(ref owner)) + bytes_len(borrow_bytes(ref active));",
        "mut ref Bytes active = view(mut ref owner); int moved = take(move owner); return bytes_len(borrow_bytes(ref active));",
        "return overlap(view(mut ref owner), relay(mut ref owner));",
        r#"mut ref Bytes active = view(mut ref owner); ref Bytes child = share(active); int touched = replace_bytes(active, bytes_from_hex("00")); return bytes_len(borrow_bytes(child));"#,
        r#"mut ref Bytes active = view(mut ref owner); ref Bytes child = share(active); int touched = replace_bytes(mut ref owner, bytes_from_hex("00")); return bytes_len(borrow_bytes(child));"#,
        "mut ref Bytes active = view(mut ref owner); while (true) {int old = take(move owner); if (true) {return bytes_len(borrow_bytes(ref active));}} return 0;",
    ] {
        let source = format!("{HELPERS}\nint main(){{{OWNER} {definition}}}");
        let err = durc::next::check(&source).unwrap_err();
        assert!(err.contains("DUR-O002"), "{definition}: {err}");
    }
}

#[test]
fn allows_aliases_after_last_use_and_accepts_relay_through_loop_and_recursion() {
    let source = format!(
        "{HELPERS}\n{}",
        r#"
mut ref Bytes recursive(bool done, mut ref Bytes origin) from origin {
    if (done) { return mut ref origin; }
    return recursive(true, origin);
}
int main() {
    mut own Bytes owner = own_bytes(bytes_from_hex("01"));
    mut int i = 0;
    while (i < 2) {
        mut ref Bytes active = recursive(false, relay(mut ref owner));
        int changed = replace_bytes(active, bytes_from_hex("2a"));
        ref Bytes nested = share(active);
        int n = bytes_len(borrow_bytes(nested));
        i += n;
    }
    Bytes current = borrow_bytes(ref owner);
    int consumed = take(move owner);
    return bytes_get(current, 0);
}
"#
    );
    durc::next::check(&source).unwrap();
    assert!(durc::next::emit_rust(&source).is_ok());
}

#[test]
fn rust_backend_accepts_conditional_whole_place_returns_in_loops() {
    let dir = Fixture::new();
    let entry = dir.0.join("main.dur");
    fs::write(&entry, include_str!("../examples/byte-loop-return214.dur")).unwrap();
    let binary = env!("CARGO_BIN_EXE_dur-next");
    let checked = Command::new(binary)
        .arg("check-json")
        .arg(&entry)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let run = Command::new(binary)
        .arg("run")
        .arg(&entry)
        .output()
        .unwrap();
    assert!(
        run.status.success(),
        "{}",
        String::from_utf8_lossy(&run.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42");
}
