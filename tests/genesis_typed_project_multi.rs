#![forbid(unsafe_code)]
use durc::next::{
    genesis_project::{command, typed_command, typed_test_project},
    genesis_typed,
};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
static UID: AtomicU64 = AtomicU64::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "genesis-typed-dpm-multi-{}-{}",
            std::process::id(),
            UID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn p(path: &Path) -> &str {
    path.to_str().unwrap()
}
fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
const HEADER: &str = "DURPROJECT 3\nname sample\nversion 0.1.0\nprofile typed\nentry main.dur\n";
fn write(root: &Path, entries: &[(&str, &str)]) {
    for (name, body) in entries {
        fs::write(root.join(name), body).unwrap();
    }
}
fn lock(root: &Path) -> Result<String, String> {
    typed_command(&["project", "lock", p(root)])
}
#[test]
fn exact_flattening_lock_cross_file_generic_and_tests() {
    let t = Temp::new();
    let r = &t.0;
    let manifest = format!("{HEADER}module lib.dur\nmodule test.dur\n");
    let main = "int main(){if(flag::<bool>(true)){return answer();}else{return 0;}}";
    let lib = "T flag<T>(T a){return a;} int answer(){return 42;} // final comment";
    let tests = "int test_a(){return answer()-42;} int test_z(){if(flag::<bool>(false)){return 1;}else{return 0;}}";
    write(
        r,
        &[
            ("dur.project", &manifest),
            ("main.dur", main),
            ("lib.dur", lib),
            ("test.dur", tests),
            ("unlisted.dur", "invalid text"),
        ],
    );
    assert!(command(&["project", "lock", p(r)]).is_err());
    lock(r).unwrap();
    typed_command(&["project", "check", p(r)]).unwrap();
    typed_command(&["project", "build", p(r)]).unwrap();
    let ir = fs::read_to_string(r.join("project.durir")).unwrap();
    assert_eq!(
        ir,
        genesis_typed::lower(&format!("{main}\n{lib}\n{tests}"))
            .unwrap()
            .encode()
    );
    let expected = format!(
        "DURLOCK 3\nprofile typed\nmanifest {}\nsource main.dur {}\nsource lib.dur {}\nsource test.dur {}\nir {}\n",
        sha(manifest.as_bytes()),
        sha(main.as_bytes()),
        sha(lib.as_bytes()),
        sha(tests.as_bytes()),
        sha(ir.as_bytes())
    );
    assert_eq!(fs::read_to_string(r.join("dur.lock")).unwrap(), expected);
    assert!(
        typed_command(&["project", "run", p(r)])
            .unwrap()
            .contains(r#""value":{"int":"42"}"#)
    );
    let suite = typed_test_project(p(r)).unwrap();
    assert!(suite.passed);
    assert!(suite.json.contains(r#""total":2,"passed":2,"failed":0"#));
    assert!(lock(r).is_err());
    assert!(typed_command(&["project", "build", p(r)]).is_err());
    fs::write(r.join("lib.dur"), format!("{lib}\n")).unwrap();
    for op in ["check", "run", "build"] {
        assert!(
            typed_command(&["project", op, p(r)])
                .unwrap_err()
                .contains("lock mismatch")
        );
    }
    assert!(
        typed_test_project(p(r))
            .err()
            .unwrap()
            .contains("lock mismatch")
    );
    assert_eq!(fs::read_to_string(r.join("dur.lock")).unwrap(), expected);
    assert_eq!(fs::read_to_string(r.join("project.durir")).unwrap(), ir);
}
#[test]
fn canonical_manifest_and_file_boundaries_fail_closed() {
    let t = Temp::new();
    let r = &t.0;
    write(
        r,
        &[
            ("main.dur", "int main(){return f();}"),
            ("lib.dur", "int f(){return 42;}"),
        ],
    );
    for tail in [
        "",
        "module lib.dur",
        "module lib.dur\n\n",
        "module lib.dur\nmodule lib.dur\n",
        "module main.dur\n",
        "module z.dur\nmodule lib.dur\n",
        "module ../lib.dur\n",
        "module /lib.dur\n",
        "module dir/lib.dur\n",
        "module lib\\x.dur\n",
        "module con.dur\n",
        "module Lib.dur\n",
        "module lib.dur\r\n",
        "module lib.dur \n",
        "module missing.dur\n",
    ] {
        fs::write(r.join("dur.project"), format!("{HEADER}{tail}")).unwrap();
        assert!(lock(r).is_err(), "admitted tail {tail:?}");
        assert!(!r.join("dur.lock").exists());
    }
    fs::write(r.join("dur.project"), format!("{HEADER}module lib.dur\n")).unwrap();
    for (a, b) in [
        ("int main(){return", "42;} int f(){return 1;}"),
        ("int main(){return 1;}", "int main(){return 2;}"),
        ("int f(){return 1;}", "int main(){return 2;}"),
        (
            "int main(){return f();} int f(){return 0;}",
            "int f(){return 1;}",
        ),
        (
            "int main(){return 0;}",
            "int dead(){return no_such_function();}",
        ),
        (
            "int main(){return f();}",
            "int f(){return g();} int g(){return f();}",
        ),
        ("int main(){return 0;}", "// no declarations"),
        (
            "int main(){return 0;}",
            "struct X {int x;} int f(){return 1;}",
        ),
    ] {
        write(r, &[("main.dur", a), ("lib.dur", b)]);
        assert!(lock(r).is_err(), "admitted {a} | {b}");
        assert!(!r.join("dur.lock").exists());
    }
}
#[test]
fn aggregate_size_and_module_count_bounds() {
    let t = Temp::new();
    let r = &t.0;
    let main = "int main(){return 42;}";
    let lib = "int f(){return 0;}";
    let lib = format!("{lib}{}", " ".repeat(65536 - main.len() - lib.len() - 1));
    write(
        r,
        &[
            ("dur.project", &format!("{HEADER}module lib.dur\n")),
            ("main.dur", main),
            ("lib.dur", &lib),
        ],
    );
    lock(r).unwrap();
    fs::remove_file(r.join("dur.lock")).unwrap();
    fs::write(r.join("lib.dur"), format!("{lib} ")).unwrap();
    assert!(lock(r).is_err());
    let mut manifest = HEADER.to_owned();
    for i in 0..7 {
        let f = format!("{}.dur", format!("module{i}").repeat(8));
        manifest.push_str(&format!("module {f}\n"));
        fs::write(r.join(f), format!("int f{i}(){{return {i};}}")).unwrap();
    }
    fs::write(r.join("dur.project"), &manifest).unwrap();
    lock(r).unwrap();
    typed_command(&["project", "check", p(r)]).unwrap();
    fs::remove_file(r.join("dur.lock")).unwrap();
    manifest.push_str("module z.dur\n");
    fs::write(r.join("z.dur"), "int z(){return 1;}").unwrap();
    fs::write(r.join("dur.project"), manifest).unwrap();
    assert!(lock(r).is_err());
}
#[cfg(unix)]
#[test]
fn rejects_symlink_aux_and_lock_without_modifying_external_file() {
    use std::os::unix::fs::symlink;
    let t = Temp::new();
    let r = &t.0;
    write(
        r,
        &[
            ("dur.project", &format!("{HEADER}module lib.dur\n")),
            ("main.dur", "int main(){return f();}"),
            ("outside.dur", "int f(){return 42;}"),
        ],
    );
    symlink(r.join("outside.dur"), r.join("lib.dur")).unwrap();
    assert!(lock(r).is_err());
    fs::remove_file(r.join("lib.dur")).unwrap();
    fs::copy(r.join("outside.dur"), r.join("lib.dur")).unwrap();
    lock(r).unwrap();
    fs::remove_file(r.join("lib.dur")).unwrap();
    symlink(r.join("outside.dur"), r.join("lib.dur")).unwrap();
    assert!(typed_command(&["project", "run", p(r)]).is_err());
    assert_eq!(
        fs::read_to_string(r.join("outside.dur")).unwrap(),
        "int f(){return 42;}"
    );
}
