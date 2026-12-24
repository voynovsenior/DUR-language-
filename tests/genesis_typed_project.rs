#![forbid(unsafe_code)]
use durc::next::genesis_project::{command, test_project, typed_command, typed_test_project};
use durc::next::genesis_typed;
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
static UID: AtomicU64 = AtomicU64::new(0);

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "genesis-typed-dpm-{}-{}",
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
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn contents(root: &Path) -> Vec<(String, Vec<u8>)> {
    let mut files = fs::read_dir(root)
        .unwrap()
        .map(|e| {
            let e = e.unwrap();
            (
                e.file_name().into_string().unwrap(),
                fs::read(e.path()).unwrap(),
            )
        })
        .collect::<Vec<_>>();
    files.sort();
    files
}

#[test]
fn typed_lifecycle_canonical_hashes_and_no_overwrite() {
    let tmp = Temp::new();
    let root = tmp.0.join("typed-demo");
    let arg = p(&root);
    assert_eq!(
        typed_command(&["new", arg]).unwrap(),
        "Created typed project typed-demo\n"
    );
    let manifest = fs::read(root.join("dur.project")).unwrap();
    let source = fs::read(root.join("main.dur")).unwrap();
    assert_eq!(
        manifest,
        b"DURPROJECT 2\nname typed-demo\nversion 0.1.0\nprofile typed\nentry main.dur\n"
    );
    assert_eq!(source,b"bool ready(bool value) { return value; }\nint main() { if (ready(true)) { return 42; } else { return 0; } }\n");
    assert!(!root.join("dur.lock").exists());
    for operation in ["check", "build", "run"] {
        assert!(typed_command(&["project", operation, arg]).is_err());
    }
    assert!(typed_test_project(arg).is_err());
    assert_eq!(
        typed_command(&["project", "lock", arg]).unwrap(),
        "Locked typed project typed-demo\n"
    );
    assert!(typed_command(&["project", "check", arg])
        .unwrap()
        .contains("DURIR 8 i64-bool-checked"));
    assert_eq!(
        typed_command(&["project", "build", arg]).unwrap(),
        "Built project.durir\n"
    );
    let ir = fs::read(root.join("project.durir")).unwrap();
    assert!(typed_ir(&ir));
    let lock = fs::read_to_string(root.join("dur.lock")).unwrap();
    assert_eq!(
        lock,
        format!(
            "DURLOCK 2\nprofile typed\nmanifest {}\nsource {}\nir {}\n",
            digest(&manifest),
            digest(&source),
            digest(&ir)
        )
    );
    let before = contents(&root);
    let r = typed_command(&["project", "run", arg]).unwrap();
    assert!(
        r.contains(r#""profile":"genesis-typed-vm-v1","outcome":"returned","value":{"int":"42"}"#)
    );
    assert!(typed_test_project(arg).is_err()); // no vacuous suite success
    assert!(typed_command(&["new", arg]).is_err());
    assert!(typed_command(&["project", "lock", arg]).is_err());
    assert!(typed_command(&["project", "build", arg]).is_err());
    assert_eq!(before, contents(&root));
}

fn typed_ir(bytes: &[u8]) -> bool {
    std::str::from_utf8(bytes).is_ok_and(|text| {
        text.starts_with("DURIR 8 i64-bool-checked\n") && genesis_typed::decode(text).is_ok()
    })
}

#[test]
fn explicit_profile_rejects_mixed_manifest_and_lock_no_fallback() {
    let tmp = Temp::new();
    let old = tmp.0.join("legacy");
    let new = tmp.0.join("typed");
    command(&["new", p(&old)]).unwrap();
    typed_command(&["new", p(&new)]).unwrap();
    for op in ["lock", "check", "build", "run"] {
        assert!(typed_command(&["project", op, p(&old)]).is_err());
        assert!(command(&["project", op, p(&new)]).is_err());
    }
    assert!(typed_test_project(p(&old)).is_err());
    assert!(test_project(p(&new)).is_err());
    command(&["project", "lock", p(&old)]).unwrap();
    typed_command(&["project", "lock", p(&new)]).unwrap();
    let old_lock = fs::read(old.join("dur.lock")).unwrap();
    assert!(old_lock.starts_with(b"DURLOCK 1\n"));
    let old_before = contents(&old);
    assert!(typed_command(&["project", "run", p(&old)]).is_err());
    assert_eq!(contents(&old), old_before);
    fs::write(new.join("dur.lock"), old_lock).unwrap();
    let stale = contents(&new);
    for op in ["check", "build", "run"] {
        assert!(typed_command(&["project", op, p(&new)])
            .unwrap_err()
            .contains("lock mismatch"));
    }
    assert!(typed_test_project(p(&new)).is_err());
    assert_eq!(contents(&new), stale);
    assert!(command(&["project", "run", p(&new)]).is_err());
}

#[test]
fn typed_suite_sorted_int_tests_and_traps_without_mutation() {
    let tmp = Temp::new();
    let root = tmp.0.join("suite");
    let arg = p(&root);
    typed_command(&["new", arg]).unwrap();
    fs::write(root.join("main.dur"),
        "bool flip(bool b){return !b;} int test_z(){if(flip(false)){return 0;}else{return 9;}} int test_c(){return 1/0;} int test_b(){return -3;} int test_a(){return 0;} int main(){return 0;}").unwrap();
    typed_command(&["project", "lock", arg]).unwrap();
    let before = contents(&root);
    let r = typed_test_project(arg).unwrap();
    assert!(!r.passed);
    assert!(r
        .json
        .contains(r#""profile":"genesis-typed-project-test-v1""#));
    assert!(r
        .json
        .contains(r#""status":"failed","total":4,"passed":2,"failed":2"#));
    assert!(r
        .json
        .contains(r#""name":"test_b","status":"failed","outcome":"returned","value":"-3""#));
    assert!(r.json.contains(
        r#""name":"test_c","status":"failed","outcome":"trapped","trap":{"kind":"division_by_zero""#
    ));
    assert!(r.json.contains(r#""name":"test_z","status":"passed""#));
    assert_eq!(r.json, typed_test_project(arg).unwrap().json);
    assert_eq!(contents(&root), before);
    fs::write(
        root.join("main.dur"),
        "int test_ok(){return 0;} int main(){return 0;}",
    )
    .unwrap();
    let stale = contents(&root);
    assert!(typed_test_project(arg)
        .err()
        .unwrap()
        .contains("lock mismatch"));
    assert_eq!(contents(&root), stale);
}

#[test]
fn typed_test_preflight_type_arity_count_and_resource_bounds() {
    let tmp = Temp::new();
    for (i, source) in [
        "bool test_bad(){return true;} int test_ok(){return 0;} int main(){return 0;}",
        "int test_bad(bool x){if(x){return 1;}else{return 0;}} int main(){return 0;}",
        "int main(){return 0;}",
    ]
    .iter()
    .enumerate()
    {
        let root = tmp.0.join(format!("project{i}"));
        let arg = p(&root);
        typed_command(&["new", arg]).unwrap();
        fs::write(root.join("main.dur"), source).unwrap();
        typed_command(&["project", "lock", arg]).unwrap();
        let before = contents(&root);
        assert!(typed_test_project(arg).is_err());
        assert_eq!(contents(&root), before);
    }
    for n in [32, 33] {
        let root = tmp.0.join(format!("count{n}"));
        let arg = p(&root);
        typed_command(&["new", arg]).unwrap();
        let mut source = String::from("int main(){return 0;}");
        for i in 0..n {
            source.push_str(&format!("int test_{i:02}(){{return 0;}}"));
        }
        fs::write(root.join("main.dur"), source).unwrap();
        typed_command(&["project", "lock", arg]).unwrap();
        let r = typed_test_project(arg);
        assert_eq!(r.is_ok(), n == 32);
        if n == 32 {
            let r = r.unwrap();
            assert!(r.passed);
            assert!(r.json.contains(r#""total":32,"passed":32,"failed":0"#));
        }
    }
}

#[test]
fn typed_manifest_refuses_traversal_unknown_profile_and_partial_existing_directory() {
    let tmp = Temp::new();
    let root = tmp.0.join("sample");
    let arg = p(&root);
    fs::create_dir(&root).unwrap();
    fs::write(root.join("keep"), b"untouched").unwrap();
    assert!(typed_command(&["new", arg]).is_err());
    assert_eq!(fs::read(root.join("keep")).unwrap(), b"untouched");
    for content in [
        "DURPROJECT 1\nname sample\nversion 0.1.0\nentry main.dur\n",
        "DURPROJECT 2\nname sample\nversion 0.1.0\nprofile legacy\nentry main.dur\n",
        "DURPROJECT 2\nname sample\nversion 0.1.0\nprofile typed\nentry ../main.dur\n",
        "DURPROJECT 2\nname sample\nversion 00.1.0\nprofile typed\nentry main.dur\n",
        "DURPROJECT 2\nname sample\nversion 0.1.0\nprofile typed\nentry con.dur\n",
        "DURPROJECT 2\nname sample\nversion 0.1.0\nprofile typed\nentry main.dur",
        "DURPROJECT 2\r\nname sample\r\nversion 0.1.0\r\nprofile typed\r\nentry main.dur\r\n",
    ] {
        fs::write(root.join("dur.project"), content).unwrap();
        assert!(
            typed_command(&["project", "lock", arg]).is_err(),
            "{content}"
        );
        assert!(!root.join("dur.lock").exists());
    }
    assert!(typed_command(&["project", "run", arg, "--out", "bad"]).is_err());
}

#[cfg(unix)]
#[test]
fn typed_paths_reject_symlinked_entry_lock_root_and_artifact() {
    use std::os::unix::fs::symlink;
    let tmp = Temp::new();
    let root = tmp.0.join("sample");
    let arg = p(&root);
    typed_command(&["new", arg]).unwrap();
    let outside = tmp.0.join("outside.dur");
    fs::write(&outside, b"int main(){return 7;}\n").unwrap();
    fs::remove_file(root.join("main.dur")).unwrap();
    symlink(&outside, root.join("main.dur")).unwrap();
    assert!(typed_command(&["project", "lock", arg]).is_err());
    fs::remove_file(root.join("main.dur")).unwrap();
    fs::write(root.join("main.dur"), b"int main(){return 7;}\n").unwrap();
    typed_command(&["project", "lock", arg]).unwrap();
    let alias = tmp.0.join("alias");
    symlink(&root, &alias).unwrap();
    for tail in ["", "/", "/."] {
        assert!(typed_command(&["project", "run", &format!("{}{tail}", alias.display())]).is_err());
    }
    symlink(&outside, root.join("project.durir")).unwrap();
    assert!(typed_command(&["project", "build", arg]).is_err());
    assert_eq!(fs::read(&outside).unwrap(), b"int main(){return 7;}\n");
    let backup = tmp.0.join("saved.lock");
    fs::rename(root.join("dur.lock"), &backup).unwrap();
    symlink(backup, root.join("dur.lock")).unwrap();
    assert!(typed_command(&["project", "run", arg]).is_err());
}
