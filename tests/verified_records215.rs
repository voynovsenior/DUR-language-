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
                "dur-verified-records-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&folder) {
                Ok(()) => return Self(folder),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("fixture directory: {e}"),
            }
        }
    }

    fn put(&self, filename: &str, body: &str) {
        fs::write(self.0.join(filename), body).unwrap();
    }

    fn cli(&self, arguments: &[&str], no_toolchain: bool) -> Output {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cmd.current_dir(&self.0).args(arguments);
        if no_toolchain {
            let absent = self.0.join("no-toolchain");
            cmd.env("PATH", &absent)
                .env("CARGO", absent.join("cargo"))
                .env("RUSTC", absent.join("rustc"));
        }
        cmd.output().unwrap()
    }

    fn render(&self) -> String {
        let output = self.cli(&["emit-rust", "main.dur"], true);
        assert!(output.status.success(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
        String::from_utf8(output.stdout).unwrap()
    }

    fn native_42_in_all_profiles(&self) {
        for profile in ["debug", "speed", "size"] {
            let out = self.cli(&["run", "--profile", profile, "main.dur"], false);
            assert!(out.status.success(), "{profile}: {out:?}");
            assert_eq!(out.stdout, b"42\n", "{profile}: {out:?}");
            assert!(out.stderr.is_empty(), "{profile}: {out:?}");
        }
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn projects(source: &str, function: &str) -> bool {
    let encoded = function
        .bytes()
        .map(|byte| format!("{byte:02x}"))
        .collect::<String>();
    let marker = format!("fn dur_fn_{encoded}(");
    let (_, after) = source
        .split_once(&marker)
        .unwrap_or_else(|| panic!("missing marker {marker}"));
    let (body, _) = after.split_once("\n}\n").unwrap();
    body.contains("enum DurBlock")
}

#[test]
fn nested_and_mixed_aggregate_sums_select_at_512_fall_back_at_513() {
    let d = Fixture::new();
    let fields = (0..32).map(|i| format!("int f{i};")).collect::<String>();
    let initializers = (0..32)
        .map(|i| format!("f{i}:1"))
        .collect::<Vec<_>>()
        .join(",");
    let array = std::iter::repeat_n("1", 32).collect::<Vec<_>>().join(",");
    let nested = std::iter::repeat_n("v.child.f0", 7)
        .collect::<Vec<_>>()
        .join("+");
    let mixed = std::iter::repeat_n("(v.f0 + items[0])", 7)
        .collect::<Vec<_>>()
        .join("+");
    let program = format!(
        "struct Outer{{ Leaf child; }}
        struct Leaf{{ {fields} }}
        struct One{{ int leaf; }}
        int child_exact(Outer v, Leaf unused) {{return {nested};}}
        int child_one_over(Outer v, Leaf unused, One one) {{return {nested};}}
        int mixed_exact(Leaf v, int[32] items) {{return {mixed};}}
        int mixed_one_over(Leaf v, int[32] items, One one) {{return {mixed};}}
        int main(){{
            Leaf unit=Leaf{{{initializers}}};
            Outer v=Outer{{child:unit}};
            One one=One{{leaf:0}};
            int[32] items=[{array}];
            return child_exact(v,unit)+child_one_over(v,unit,one)+
                mixed_exact(unit,items)+mixed_one_over(unit,items,one);
        }}"
    );
    d.put("main.dur", &program);
    let rendered = d.render();
    // Child: 64 parameter cells + 7 * (32 parent read + 32 child
    // projection). Mixed: 64 parameters + 7 * (32 record + 32 array read).
    // An additional one-cell record parameter changes each total to 513.
    assert!(projects(&rendered, "child_exact"));
    assert!(!projects(&rendered, "child_one_over"));
    assert!(projects(&rendered, "mixed_exact"));
    assert!(!projects(&rendered, "mixed_one_over"));
    d.native_42_in_all_profiles();
}

#[test]
fn checked_ast_provider_returns_exact_nested_nominal_values_into_ir_consumers() {
    let d = Fixture::new();
    d.put(
        "main.dur",
        r#"
struct Outer { Inner item; }
struct Inner { int n; }
Outer from_ast(int input) {
    ref int hold=ref input;
    return Outer{item:Inner{n:*hold}};
}
int decode(Inner n, bool choose) {
    if(choose){return n.n;}
    return 0;
}
int main(){return decode(from_ast(42).item,true||false);}
"#,
    );
    let rendered = d.render();
    assert!(!projects(&rendered, "from_ast"));
    assert!(projects(&rendered, "decode"));
    assert!(projects(&rendered, "main"));
    d.native_42_in_all_profiles();
}

#[test]
fn checked_source_and_packages_do_not_extend_explicit_deterministic_support() {
    let d = Fixture::new();
    d.put(
        "dur.project",
        "name=verified_records\nversion=1.0.0\nentry=main.dur\n",
    );
    d.put(
        "main.dur",
        "struct Outer{Part inner;} struct Part{int n;} int main(){return Outer{inner:Part{n:42}}.inner.n;}",
    );
    let ordinary = d.cli(&["check-json", "main.dur"], true);
    assert!(ordinary.status.success(), "{ordinary:?}");
    assert_eq!(ordinary.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    assert!(ordinary.stderr.is_empty(), "{ordinary:?}");
    let name = if cfg!(windows) { "proof.exe" } else { "proof" };
    for commands in [
        vec!["check-deterministic", "main.dur"],
        vec!["emit-rust-deterministic", "main.dur"],
        vec!["build-deterministic", "main.dur", name],
        vec!["package", "check-deterministic", "."],
        vec!["package", "build-deterministic", ".", name],
    ] {
        let actual = d.cli(&commands, true);
        assert_eq!(actual.status.code(), Some(1), "{commands:?}: {actual:?}");
        assert!(actual.stdout.is_empty(), "{commands:?}: {actual:?}");
        assert_eq!(
            actual.stderr,
            b"DUR Next: deterministic profile: struct declarations are not allowed\n",
            "{commands:?}: {actual:?}"
        );
        assert!(!d.0.join(name).exists(), "{commands:?}");
    }
}
