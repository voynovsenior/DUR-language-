#![forbid(unsafe_code)]

use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

const DECLARATIONS: &str = r#"
module lib.codec;
pub enum Frame { Data(int), Empty }
enum Hidden { Key(int) }
pub struct Point { int x; }
struct HiddenPoint { int x; }
pub Frame header() { return Frame::Data(secret()); }
int secret() {
    Hidden h = Hidden::Key(41);
    match (h) { Hidden::Key(n) => { return n; } }
}
"#;

const ENTRY: &str = r#"
module app scoped;
import lib.codec;
int main() {
    lib.codec.Frame payload = lib.codec.header();
    lib.codec.Point point = lib.codec.Point { x: 1 };
    Option<lib.codec.Frame> wrapped = Option<lib.codec.Frame>::Some(payload);
    match (wrapped) {
        Option::Some(frame) => {
            match (frame) {
                lib.codec.Frame::Data(n) => { return n + point.x; },
                lib.codec.Frame::Empty => { return 0; }
            }
        },
        Option::None => { return 0; }
    }
}
"#;

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-scoped-types-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, data: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(&path, data).unwrap();
        path
    }

    fn main(&self, source: &str) -> PathBuf {
        self.put("main.dur", source)
    }

    fn reject(&self, source: &str, expected: &str) {
        let result = cli("check", &self.main(source));
        assert_eq!(result.status.code(), Some(1), "{result:?}");
        assert!(result.stdout.is_empty(), "{result:?}");
        let stderr = String::from_utf8_lossy(&result.stderr);
        assert!(stderr.contains(expected), "{stderr:?} lacked {expected:?}");
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(command: &str, path: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg(command)
        .arg(path)
        .output()
        .unwrap()
}

#[test]
fn actual_native_public_enum_record_and_wrapped_qualified_matches() {
    let f = Fixture::new();
    f.put("lib/codec.dur", DECLARATIONS);
    let path = f.main(ENTRY);
    let checked = cli("check", &path);
    assert!(checked.status.success(), "{checked:?}");
    let execution = cli("run", &path);
    assert!(execution.status.success(), "{execution:?}");
    assert_eq!(execution.stdout, b"42\n");
}

#[test]
fn respects_private_unqualified_and_forged_names_in_every_type_position() {
    let f = Fixture::new();
    f.put("lib/codec.dur", DECLARATIONS);
    for (body, expected) in [
        ("lib.codec.Hidden h = lib.codec.Hidden::Key(1); return 42;", "type 'lib.codec.Hidden' is private"),
        ("lib.codec.Frame h = lib.codec.Hidden::Key(1); return 42;", "enum 'lib.codec.Hidden' is private"),
        ("lib.codec.Point p = lib.codec.HiddenPoint { x: 1 }; return 42;", "struct 'lib.codec.HiddenPoint' is private"),
        ("lib.codec.Frame f = lib.codec.header(); match (f) { lib.codec.Hidden::Key(x) => { return x; } }", "enum 'lib.codec.Hidden' is private"),
        ("Option<lib.codec.Frame> f = Option<lib.codec.Hidden>::None; return 42;", "type 'lib.codec.Hidden' is private"),
        ("Frame f = lib.codec.Frame::Data(42); return 42;", "unknown local type 'Frame'"),
        ("__dur_module_6c69622e636f646563_48696464656e f = lib.codec.Frame::Data(42); return 42;", "unknown local type '__dur_module_"),
    ] {
        f.reject(
            &format!("module app scoped; import lib.codec; int main() {{ {body} }}"),
            expected,
        );
    }
    let negative = f.main("module app scoped; import lib.codec; int main() { lib.codec.Hidden h = lib.codec.Hidden::Key(42); return 42; }");
    let emission = cli("emit-rust", &negative);
    assert_eq!(emission.status.code(), Some(1));
    assert!(emission.stdout.is_empty(), "{emission:?}");
}

#[test]
fn public_interfaces_cannot_leak_private_data_types() {
    let f = Fixture::new();
    let main = "module app scoped; import lib.codec; int main() { return 42; }";
    for declaration in [
        "pub Hidden expose() { return Hidden::Key(1); }",
        "pub int expose(Hidden argument) { return 42; }",
        "pub Option<Hidden> expose() { return Option<Hidden>::None; }",
        "pub int expose(Result<int, Option<Hidden>> argument) { return 42; }",
        "pub int expose(Hidden[2] argument) { return 42; }",
        "pub enum Wrapper { Leaks(Hidden) }",
        "pub struct Wrapper { Hidden point; }",
        "pub HiddenPoint expose() { return HiddenPoint { x: 1 }; }",
    ] {
        f.put("lib/codec.dur", &format!("{DECLARATIONS}\n{declaration}"));
        f.reject(main, "public declaration exposes private type");
    }
}

#[test]
fn no_transitive_type_reexports_and_nominal_identities_are_distinct() {
    let f = Fixture::new();
    f.put("lib/codec.dur", DECLARATIONS);
    f.put("relay.dur", "module relay; import lib.codec; pub lib.codec.Frame relay() { return lib.codec.header(); }");
    f.reject(
        "module app scoped; import relay; int main() { lib.codec.Frame f = relay.relay(); return 42; }",
        "module 'lib.codec' is not directly imported",
    );
    let accepted = f.main(
        "module app scoped; import relay; import lib.codec; int main() { lib.codec.Frame f = relay.relay(); return 42; }",
    );
    let checked = cli("check", &accepted);
    assert!(checked.status.success(), "{checked:?}");

    f.put(
        "other.dur",
        "module other; pub enum Frame { Data(int), Empty }",
    );
    f.reject(
        "module app scoped; import lib.codec; import other; int main() { other.Frame frame = lib.codec.header(); return 42; }",
        "type mismatch in initializer frame",
    );
    f.reject(
        "module app scoped; struct Local { int x; } enum Local { Empty } int main() { return 42; }",
        "duplicate declaration 'Local'",
    );
    f.reject(
        "module app scoped; enum T { Empty } T identity<T>(T value) { return value; } int main() { return 42; }",
        "type parameter T shadows a type",
    );
    f.reject(
        "module app scoped; enum Local { Empty } int main() { int Local = 42; return Local; }",
        "binding shadows type name: Local",
    );
}

#[test]
fn legacy_flat_type_linking_is_unchanged() {
    let f = Fixture::new();
    f.put(
        "legacy.dur",
        "enum Legacy { Data(int) } struct Old { int x; }",
    );
    let entry = f.main("module app; import legacy; int main() { Legacy f = Legacy::Data(41); Old p = Old { x: 1 }; match (f) { Legacy::Data(v) => { return v + p.x; } } }");
    let execution = cli("run", &entry);
    assert!(execution.status.success(), "{execution:?}");
    assert_eq!(execution.stdout, b"42\n");
}

#[test]
fn explicit_private_scoped_declarations_stay_local() {
    let f = Fixture::new();
    let local = "module lib.data; private /* local */ struct Boxed { int value; }
        private enum Choice { Pick(int) } private trait Mark {} impl Mark for int {}
        int id<T: Mark>(int x, T tag) { return x; }
        pub int answer() { Boxed b = Boxed { value: 42 }; Choice c = Choice::Pick(b.value);
            match (c) { Choice::Pick(n) => { return id(n, n); } } }";
    f.put("lib/data.dur", local);
    let main = "module app scoped; import lib.data; int main() { return lib.data.answer(); }";
    let out = cli("check", &f.main(main));
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"OK\n");

    let run = cli("run", &f.main(main));
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");

    for (body, reason) in [
        (
            "lib.data.Boxed b = lib.data.Boxed { value: 9 }; return b.value;",
            "type 'lib.data.Boxed' is private",
        ),
        (
            "lib.data.Choice c = lib.data.Choice::Pick(2); return 0;",
            "type 'lib.data.Choice' is private",
        ),
    ] {
        f.reject(
            &format!("module app scoped; import lib.data; int main() {{ {body} }}"),
            reason,
        );
    }
    f.reject(
        "module app scoped; import lib.data; impl lib.data.Mark for bool {} int main(){return 0;}",
        "trait 'lib.data.Mark' is private",
    );
    for (added, reason) in [
        (
            "pub Boxed leak() { return Boxed { value: 0 }; }",
            "public declaration exposes private type",
        ),
        (
            "pub Choice leak() { return Choice::Pick(2); }",
            "public declaration exposes private type",
        ),
        (
            "pub T leak<T: Mark>(T x) { return x; }",
            "public declaration exposes private trait",
        ),
    ] {
        f.put("lib/data.dur", &format!("{local} {added}"));
        f.reject(main, reason);
    }
    for (from, to, reason) in [
        (
            "private enum",
            "private pub enum",
            "duplicate or conflicting visibility modifier",
        ),
        (
            "private trait",
            "pure private trait",
            "pure modifier requires a function",
        ),
        (
            "impl Mark",
            "private impl Mark",
            "trait implementations cannot be declared private",
        ),
    ] {
        f.put("lib/data.dur", &local.replace(from, to));
        f.reject(main, reason);
    }
    for source in [
        "private struct X { int n; }",
        "private enum X { A }",
        "private trait X {}",
    ] {
        let out = cli(
            "check",
            &f.main(&format!("{source} int main() {{ return 1; }}")),
        );
        assert_eq!(out.status.code(), Some(1), "{out:?}");
    }
}
