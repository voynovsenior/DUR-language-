#![forbid(unsafe_code)]

use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);
const PROVIDER: &str = "module lib.math; pub pure int answer(int x, bool enabled) { if(enabled){return increment(x);} return 0; } int increment(int x){return x+1;}";

struct Dir(PathBuf);
impl Dir {
    fn new() -> Self {
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-separate-interface-{}-{}",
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

    fn put(&self, name: &str, data: impl AsRef<[u8]>) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, data).unwrap();
        path
    }

    fn cli(&self, operation: &str, args: &[&Path]) -> Output {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg(operation)
            .args(args)
            .env("PATH", self.0.join("no-toolchain"))
            .output()
            .unwrap()
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn passes(value: Output) -> Vec<u8> {
    assert!(value.status.success(), "{value:?}");
    assert!(value.stderr.is_empty(), "{value:?}");
    value.stdout
}
fn fails(value: Output, diagnostic: &str) {
    assert!(!value.status.success(), "{value:?}");
    let text = String::from_utf8_lossy(&value.stderr);
    assert!(text.contains(diagnostic), "expected {diagnostic}: {text}");
}

#[test]
fn separate_provider_and_consumer_need_no_backend_or_provider_source() {
    let dir = Dir::new();
    let provider = dir.put("math.dur", PROVIDER);
    let bytes = passes(dir.cli("emit-interface", &[&provider]));
    assert_eq!(
        bytes,
        b"DUR-PURE-SCALAR-INTERFACE-1\nlib.math\nint answer int bool\n"
    );
    let supplied = dir.put("supplied.duri", bytes.clone());
    let expected = dir.put("expected.duri", bytes);
    passes(dir.cli("verify-interface", &[&provider, &expected]));
    fs::remove_file(provider).unwrap();

    let app = dir.put(
        "main.dur",
        "module app scoped; import lib.math; pure int main(){return lib.math.answer(41,true);}",
    );
    assert_eq!(
        passes(dir.cli("check-with-interfaces", &[&app, &expected, &supplied])),
        b"OK (interface check only)\n"
    );
    fails(dir.cli("emit-rust", &[&app]), "lib.math");
    let wrong = dir.put(
        "main.dur",
        "module app scoped; import lib.math; int main(){return lib.math.answer(true,41);}",
    );
    fails(
        dir.cli("check-with-interfaces", &[&wrong, &expected, &supplied]),
        "type mismatch",
    );
    let private = dir.put(
        "main.dur",
        "module app scoped; import lib.math; int main(){return lib.math.increment(41);}",
    );
    fails(
        dir.cli("check-with-interfaces", &[&private, &expected, &supplied]),
        "increment",
    );
}

#[test]
fn rejects_separately_compiled_incompatible_or_wrong_module_interfaces() {
    let dir = Dir::new();
    let provider = dir.put("math.dur", PROVIDER);
    let expected = dir.put(
        "expected.duri",
        passes(dir.cli("emit-interface", &[&provider])),
    );
    let app = dir.put(
        "app.dur",
        "module app scoped; import lib.math; int main(){return lib.math.answer(41,true);}",
    );

    for different in [
        "module other.math; pub pure int answer(int x,bool enabled){return x;}",
        "module lib.math; pub pure int answer(bool enabled,int x){return x;}",
        "module lib.math; pub pure bool answer(int x,bool enabled){return enabled;}",
    ] {
        dir.put("math.dur", different);
        let supplied = dir.put(
            "supplied.duri",
            passes(dir.cli("emit-interface", &[&provider])),
        );
        fails(
            dir.cli("verify-interface", &[&provider, &expected]),
            "does not match expected interface",
        );
        fails(
            dir.cli("check-with-interfaces", &[&app, &expected, &supplied]),
            "does not match expected interface",
        );
    }
    let corrupt = dir.put(
        "corrupt.duri",
        "DUR-PURE-SCALAR-INTERFACE-1\nlib.math\nint answer int bool\nint answer int bool\n",
    );
    fails(
        dir.cli("check-with-interfaces", &[&app, &expected, &corrupt]),
        "ordered and unique",
    );

    let unused = dir.put("app.dur", "module app scoped; int main(){return 0;}");
    fails(
        dir.cli("check-with-interfaces", &[&unused, &expected, &expected]),
        "unused separate interface",
    );
    let flat = dir.put("app.dur", "module app; int main(){return 0;}");
    fails(
        dir.cli("check-with-interfaces", &[&flat, &expected, &expected]),
        "scoped entry module",
    );
}

#[test]
fn provider_generation_checks_real_bodies_and_export_contracts() {
    let dir = Dir::new();
    for (provider, diagnostic) in [
        (
            "module lib.math; pub pure int bad(){return true;}",
            "type mismatch",
        ),
        (
            "module lib.math; pub pure int bad(){return print_text(\"x\");}",
            "external effect",
        ),
        ("module lib.math; pub int bad(){return 1;}", "must be pure"),
        (
            "module lib.math; import other; pub pure int bad(){return 1;}",
            "no imports",
        ),
    ] {
        let input = dir.put("producer.dur", provider);
        let output = dir.cli("emit-interface", &[&input]);
        assert!(output.stdout.is_empty(), "{output:?}");
        fails(output, diagnostic);
    }
}
