#![forbid(unsafe_code)]

use std::{
    collections::BTreeMap,
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);
const TYPES: &str = "struct Outer{Leaf child;} struct Leaf{int[2] cells;}";
const BOUNDS: &[u8] = b"DUR: execution trap: index out of bounds\n";
const OVERFLOW: &[u8] = b"DUR: arithmetic trap: addition overflow\n";
const EXHAUSTED: &[u8] = b"DUR: execution limit: statement and loop budget exhausted\n";

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-projected-array-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("create test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, body: &str) {
        fs::write(self.0.join(name), body).unwrap();
    }

    fn cli(&self, arguments: &[&str], no_toolchain: bool) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command.current_dir(&self.0).args(arguments);
        if no_toolchain {
            let missing = self.0.join("no-toolchain");
            command
                .env("PATH", &missing)
                .env("CARGO", missing.join("cargo"))
                .env("RUSTC", missing.join("rustc"));
        }
        command.output().unwrap()
    }

    fn render(&self, name: &str) -> String {
        let out = self.cli(&["emit-rust", name], true);
        assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
        String::from_utf8(out.stdout).unwrap()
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
        .unwrap_or_else(|| panic!("{marker}"));
    let (body, _) = after.split_once("\n}\n").unwrap();
    body.contains("enum DurBlock")
}

fn observe(out: Output, stdout: &[u8], stderr: &[u8]) {
    assert_eq!(
        out.status.code(),
        Some(i32::from(!stderr.is_empty())),
        "{out:?}"
    );
    assert_eq!(out.stdout, stdout, "{out:?}");
    assert_eq!(out.stderr, stderr, "{out:?}");
}

#[test]
fn projected_arrays_preserve_the_exact_nested_scope_fuel_boundary() {
    let d = Fixture::new();
    for (extra, expected, stderr) in [("", &b"42\n"[..], &b""[..]), ("{", &b""[..], EXHAUSTED)] {
        for (file, gate_type, gate_expr, verified) in [
            ("verified.dur", "bool gate=seed;", "gate", true),
            ("checked.dur", "ref bool gate=ref seed;", "*gate", false),
        ] {
            let excess_close = if extra.is_empty() { "" } else { "}" };
            d.put(
                file,
                &format!(
                    "{TYPES} int main(){{
                        mut Outer r=Outer{{child:Leaf{{cells:[20,22]}}}};
                        bool seed=true; {gate_type} mut int n=0;
                        while({gate_expr} && n<499994){{n+=1;}}
                        {extra}{{{{{{r.child.cells[0]+=r.child.cells[1];return r.child.cells[0];}}}}}}{excess_close}
                    }}"
                ),
            );
            assert_eq!(projects(&d.render(file), "main"), verified);
            // Entry + four declarations + while statement + 499,995
            // tests + 499,994 increments + three blocks + store + return
            // = 1,000,000. The extra block prevents only the final tick.
            // Run the executable itself: `dur-next run` adds a CLI
            // wrapper diagnostic after the runtime's nonzero exit.
            let name = format!("{file}-{}.exe", extra.len());
            let built = d.cli(&["build", "--profile", "speed", file, &name], false);
            assert!(built.status.success(), "{built:?}");
            observe(
                Command::new(d.0.join(name)).output().unwrap(),
                expected,
                stderr,
            );
        }
    }
}

#[test]
fn projected_array_effect_order_is_visible_across_both_emitters() {
    let d = Fixture::new();
    d.put(
        "main.dur",
        &format!(
            r#"{TYPES}
            int index() {{
                if(store_write_new("index",bytes_from_utf8("i"))) {{
                    return bytes_get(store_read("mode"),0)-48;
                }}
                return 9;
            }}
            int rhs() {{
                if(!store_exists("index")){{return 1/0;}}
                if(store_write_new("rhs",bytes_from_utf8("r"))){{return 22;}}
                return 1/0;
            }}
            Outer from_ast(int a,int b) {{
                ref int first=ref a;
                return Outer{{child:Leaf{{cells:[*first,b]}}}};
            }}
            int main() {{
                mut Outer r=from_ast(20,9223372036854775807);
                Outer saved=r;
                {{r.child.cells[index()]+=rhs();}}
                if(saved.child.cells[0]==20){{return r.child.cells[0];}}
                return 1/0;
            }}"#
        ),
    );
    let generated = d.render("main.dur");
    assert!(projects(&generated, "main"));
    for name in ["index", "rhs", "from_ast"] {
        assert!(!projects(&generated, name), "{name}");
    }
    let bin = if cfg!(windows) { "proof.exe" } else { "proof" };
    let built = d.cli(&["build", "--profile", "debug", "main.dur", bin], false);
    assert!(built.status.success(), "{built:?}");
    for (mode, wanted_stdout, wanted_stderr, rhs_ran) in [
        ("0", &b"42\n"[..], &b""[..], true),
        ("1", &b""[..], OVERFLOW, true),
        ("2", &b""[..], BOUNDS, false),
    ] {
        let root = d.0.join(format!("mode-{mode}"));
        fs::create_dir(&root).unwrap();
        fs::write(root.join("mode"), mode.as_bytes()).unwrap();
        fs::write(root.join("sentinel"), b"keep").unwrap();
        let out = Command::new(d.0.join(bin))
            .current_dir(&d.0)
            .env("DUR_STORAGE_ROOT", &root)
            .env_remove("DUR_NET_ADDR")
            .output()
            .unwrap();
        observe(out, wanted_stdout, wanted_stderr);
        let mut expected = BTreeMap::from([
            ("index".to_owned(), b"i".to_vec()),
            ("mode".to_owned(), mode.as_bytes().to_vec()),
            ("sentinel".to_owned(), b"keep".to_vec()),
        ]);
        if rhs_ran {
            expected.insert("rhs".to_owned(), b"r".to_vec());
        }
        let actual: BTreeMap<_, _> = fs::read_dir(root)
            .unwrap()
            .map(|entry| {
                let item = entry.unwrap();
                assert!(item.file_type().unwrap().is_file(), "{item:?}");
                (
                    item.file_name().into_string().unwrap(),
                    fs::read(item.path()).unwrap(),
                )
            })
            .collect();
        assert_eq!(actual, expected, "storage for mode {mode}");
    }
}

#[test]
fn composed_array_writes_add_no_admission_to_deterministic_entry_points() {
    let d = Fixture::new();
    d.put(
        "main.dur",
        &format!("{TYPES} int main(){{mut Outer r=Outer{{child:Leaf{{cells:[20,22]}}}};r.child.cells[0]+=r.child.cells[1];return r.child.cells[0];}}"),
    );
    d.put(
        "dur.project",
        "name=projected_array_proof\nversion=1.0.0\nentry=main.dur\n",
    );
    let checked = d.cli(&["check-json", "main.dur"], true);
    observe(checked, b"{\"ok\":true,\"diagnostic\":null}\n", b"");
    let bin = if cfg!(windows) { "proof.exe" } else { "proof" };
    for arguments in [
        vec!["check-deterministic", "main.dur"],
        vec!["emit-rust-deterministic", "main.dur"],
        vec!["build-deterministic", "main.dur", bin],
        vec!["package", "check-deterministic", "."],
        vec!["package", "build-deterministic", ".", bin],
    ] {
        observe(
            d.cli(&arguments, true),
            b"",
            b"DUR Next: deterministic profile: struct declarations are not allowed\n",
        );
        assert!(!d.0.join(bin).exists());
    }
}
