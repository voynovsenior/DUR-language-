#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
static NEXT: AtomicU64 = AtomicU64::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let p = std::env::temp_dir().join(format!(
            "dur-go-project-morph-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&p).unwrap();
        Self(p)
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
#[test]
fn platform_neutral_units_and_exact_go_provenance() {
    let t = Temp::new();
    let root = t.0.join("src");
    let out = t.0.join("go");
    fs::create_dir(&root).unwrap();
    fs::write(root.join("dur.project"),"DURPROJECT 3\nname go-project\nversion 1.2.3\nprofile typed\nentry main.dur\nmodule test.dur\nmodule windows.dur\n").unwrap();
    fs::write(root.join("main.dur"), "int main(){return answer();}\n").unwrap();
    fs::write(
        root.join("test.dur"),
        "int test_sample(){return answer()-42;}\n",
    )
    .unwrap();
    fs::write(root.join("windows.dur"), "int answer(){return 42;}\n").unwrap();
    typed_command(&["project", "lock", p(&root)]).unwrap();
    typed_command(&["project", "build", p(&root)]).unwrap();
    let pin = format!(
        "{:x}",
        Sha256::digest(fs::read(root.join("dur.lock")).unwrap())
    );
    let report = typed_command(&[
        "project",
        "convert",
        p(&root),
        "--to",
        "go",
        "--lock-sha256",
        &pin,
        "--into",
        p(&out),
    ])
    .unwrap();
    assert_eq!(report.as_bytes(), fs::read(out.join("morph.json")).unwrap());
    assert_eq!(
        fs::read(out.join("go.mod")).unwrap(),
        b"module dur-morph.local/go-project\n\ngo 1.22\n"
    );
    for f in [
        "unit_00_main_durunit.go",
        "unit_01_test_durunit.go",
        "unit_02_windows_durunit.go",
        "dur_runtime.go",
        "dur_entry.go",
    ] {
        assert!(fs::read_to_string(out.join(f))
            .unwrap()
            .contains("package main"));
    }
    let check = |lang: &str| {
        typed_command(&[
            "project",
            "verify-morph",
            p(&root),
            "--to",
            lang,
            "--lock-sha256",
            &pin,
            "--target-dir",
            p(&out),
        ])
    };
    assert!(check("go").unwrap().contains("\"verified\":true"));
    assert!(check("rust").is_err());
    let old = fs::read(out.join("go.mod")).unwrap();
    let edited = [old.as_slice(), b"\n"].concat();
    fs::write(out.join("go.mod"), &edited).unwrap();
    assert!(check("go").is_err());
    assert_eq!(fs::read(out.join("go.mod")).unwrap(), edited);
    fs::write(out.join("go.mod"), old).unwrap();
    assert!(check("go").is_ok());
}
