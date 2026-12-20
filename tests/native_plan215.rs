#![forbid(unsafe_code)]

use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        loop {
            let folder = std::env::temp_dir().join(format!(
                "dur-native-plan-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&folder) {
                Ok(()) => return Self(folder),
                Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(err) => panic!("create fixture: {err}"),
            }
        }
    }

    fn put(&self, name: &str, body: &str) {
        fs::write(self.0.join(name), body).unwrap();
    }

    fn run(&self, args: &[&str]) -> Output {
        let none = self.0.join("no-toolchain");
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .current_dir(&self.0)
            .env("PATH", &none)
            .env("CARGO", none.join("cargo"))
            .env("RUSTC", none.join("rustc"))
            .args(args)
            .output()
            .unwrap()
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn source_and_package_use_the_same_real_native_selection_no_toolchain() {
    let dir = Fixture::new();
    dir.put(
        "dur.project",
        "name=observe\nversion=1.0.0\nentry=main.dur\n",
    );
    dir.put(
        "main.dur",
        "string hosted_result(){return \"one\";} int hosted_body(){if(text_eq(\"a\",\"a\")){return 1;}return 0;}int inline_tuple(){return ((20,22),true).0.1;}int main(){return 42;}",
    );
    let expected = concat!(
        r#"{"schema":1,"report":{"ok":true,"diagnostic":null},"functions":["#,
        r#"{"name":"hosted_result","lowering":"checked-ast","reason":"unsupported-signature"},"#,
        r#"{"name":"hosted_body","lowering":"checked-ast","reason":"unsupported-body"},"#,
        r#"{"name":"inline_tuple","lowering":"checked-ast","reason":"unsupported-tuple"},"#,
        r#"{"name":"main","lowering":"verified-ir","reason":null}]}"#,
        "\n"
    );
    for args in [
        &["plan-native-json", "main.dur"][..],
        &["package", "plan-native-json", "."][..],
    ] {
        let out = dir.run(args);
        assert_eq!(out.status.code(), Some(0), "{args:?} {out:?}");
        assert_eq!(out.stdout, expected.as_bytes(), "{args:?} {out:?}");
        assert!(out.stderr.is_empty(), "{args:?} {out:?}");
    }
    let code = dir.run(&["emit-rust", "main.dur"]);
    assert!(code.status.success(), "{code:?}");
    let rust = String::from_utf8(code.stdout).unwrap();
    for (encoded, verified) in [
        ("686f737465645f726573756c74", false),
        ("686f737465645f626f6479", false),
        ("696e6c696e655f7475706c65", false),
        ("6d61696e", true),
    ] {
        let marker = format!("fn dur_fn_{encoded}(");
        let body = rust
            .split_once(&marker)
            .unwrap()
            .1
            .split_once("\n}\n")
            .unwrap()
            .0;
        assert_eq!(body.contains("enum DurBlock"), verified, "{marker}");
    }
}

#[test]
fn errors_return_the_existing_checked_diagnostic_and_no_partial_plan() {
    let dir = Fixture::new();
    let no_manifest = dir.run(&["package", "plan-native-json", "."]);
    assert_eq!(no_manifest.status.code(), Some(1), "{no_manifest:?}");
    assert!(no_manifest.stderr.is_empty(), "{no_manifest:?}");
    let package_error = String::from_utf8(no_manifest.stdout).unwrap();
    assert!(package_error.contains(r#""stage":"project","code":"DUR-E-PROJECT""#));
    assert!(package_error.ends_with("\"functions\":null}\n"));

    for (program, stage) in [
        ("int main(){return ;", "load"),
        ("int main(){return false;}", "type"),
        (
            r#"int used(own Bytes v){return 1;}int main(){own Bytes x=own_bytes(bytes_from_hex("2a"));int consumed=used(move x);return used(move x);}"#,
            "ownership",
        ),
    ] {
        dir.put("main.dur", program);
        let before = dir.run(&["check-json", "main.dur"]);
        let report = dir.run(&["plan-native-json", "main.dur"]);
        assert_eq!(before.status.code(), Some(1), "{before:?}");
        assert_eq!(report.status.code(), Some(1), "{report:?}");
        assert!(report.stderr.is_empty(), "{report:?}");
        let diagnostic = String::from_utf8(before.stdout).unwrap();
        assert!(
            diagnostic.contains(&format!(r#""stage":"{stage}""#)),
            "{diagnostic}"
        );
        let expected = format!(
            r#"{{"schema":1,"report":{},"functions":null}}"#,
            diagnostic.trim_end()
        );
        assert_eq!(report.stdout, format!("{expected}\n").into_bytes());
    }
}
