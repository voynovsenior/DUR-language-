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
            "dur-verify-morph-{}-{}",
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
fn prepare(root: &Path, target: &Path, lang: &str) -> String {
    fs::create_dir(root).unwrap();
    fs::write(
        root.join("dur.project"),
        "DURPROJECT 2\nname verify-morph\nversion 1.0.0\nprofile typed\nentry main.dur\n",
    )
    .unwrap();
    fs::write(root.join("main.dur"), "int main(){return 42;}").unwrap();
    typed_command(&["project", "lock", p(root)]).unwrap();
    typed_command(&["project", "build", p(root)]).unwrap();
    let pin = format!(
        "{:x}",
        Sha256::digest(fs::read(root.join("dur.lock")).unwrap())
    );
    typed_command(&[
        "project",
        "convert",
        p(root),
        "--to",
        lang,
        "--lock-sha256",
        &pin,
        "--into",
        p(target),
    ])
    .unwrap();
    pin
}
fn verify(root: &Path, target: &Path, lang: &str, pin: &str) -> Result<String, String> {
    typed_command(&[
        "project",
        "verify-morph",
        p(root),
        "--to",
        lang,
        "--lock-sha256",
        pin,
        "--target-dir",
        p(target),
    ])
}
#[test]
fn exact_artifacts_and_repeatable_report() {
    for lang in ["c", "rust"] {
        let t = Temp::new();
        let root = t.0.join("src");
        let target = t.0.join("target");
        let pin = prepare(&root, &target, lang);
        let first = verify(&root, &target, lang, &pin).unwrap();
        assert_eq!(first, verify(&root, &target, lang, &pin).unwrap());
        for flag in [
            "\"verified\":true",
            "\"exact_membership\":true",
            "\"executed\":false",
            "\"proof\":false",
            "\"wrote_files\":false",
        ] {
            assert!(first.contains(flag));
        }
        assert!(verify(&root, &target, lang, &"0".repeat(64)).is_err());
    }
}
#[test]
fn edited_forged_missing_and_extra_refused_without_writes() {
    let t = Temp::new();
    let root = t.0.join("src");
    let target = t.0.join("target");
    let pin = prepare(&root, &target, "c");
    let f = target.join("dur_entry.c");
    let old = fs::read(&f).unwrap();
    let edited = [old.as_slice(), b"\n"].concat();
    fs::write(&f, &edited).unwrap();
    let meta = target.join("morph.json");
    let original_meta = fs::read(&meta).unwrap();
    let forged = String::from_utf8(original_meta.clone()).unwrap().replace(
        &format!("{:x}", Sha256::digest(&old)),
        &format!("{:x}", Sha256::digest(&edited)),
    );
    fs::write(&meta, &forged).unwrap();
    assert!(verify(&root, &target, "c", &pin).is_err());
    assert_eq!(fs::read(&f).unwrap(), edited);
    assert_eq!(fs::read(&meta).unwrap(), forged.as_bytes());
    fs::write(&f, &old).unwrap();
    fs::write(&meta, &original_meta).unwrap();
    fs::remove_file(&f).unwrap();
    assert!(verify(&root, &target, "c", &pin).is_err());
    assert!(!f.exists());
    fs::write(&f, &old).unwrap();
    let extra = target.join("extra");
    fs::write(&extra, b"extra").unwrap();
    assert!(verify(&root, &target, "c", &pin).is_err());
    assert_eq!(fs::read(&extra).unwrap(), b"extra");
    fs::remove_file(extra).unwrap();
    assert!(verify(&root, &target, "c", &pin).is_ok());
}
