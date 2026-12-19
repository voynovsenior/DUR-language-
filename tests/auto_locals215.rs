#![forbid(unsafe_code)]

use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = env::temp_dir().join(format!(
                "dur-auto-{}-{}",
                process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, data: &str) {
        fs::write(self.0.join(name), data).unwrap();
    }

    fn cli(&self, action: &str) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command.current_dir(&self.0).args([action, "main.dur"]);
        if action.starts_with("check") {
            command.env("PATH", self.0.join("no-toolchain"));
        }
        command.output().unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn expect(out: Output, stdout: &str) {
    assert!(out.status.success(), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim_end(), stdout);
}

#[test]
fn scoped_modules_and_generic_call_results_materialize_the_right_local_types() {
    let dir = Fixture::new();
    dir.put(
        "one.dur",
        "module one; pub int value(){auto found=41;return found;}",
    );
    dir.put(
        "two.dur",
        "module two; pub bool present(){auto found=true;return found;}",
    );
    dir.put(
        "main.dur",
        "module app scoped;import one;import two;
                         T keep<T>(T value){auto copy=value;return copy;}
                         int main(){auto value=one.value(); mut auto total=keep::<int>(value);
                                    if(keep::<bool>(two.present())){total+=1;} return total;}",
    );
    expect(dir.cli("check-json"), "{\"ok\":true,\"diagnostic\":null}");
    expect(dir.cli("run"), "42");

    dir.put(
        "main.dur",
        "int main(){mut auto n=1;auto flag=true;
                         if(flag){n+=41;} return n;}",
    );
    expect(dir.cli("check-deterministic"), "OK");
    expect(dir.cli("run-deterministic"), "42");
}

#[test]
fn auto_owned_locals_preserve_existing_move_and_borrow_contracts() {
    let dir = Fixture::new();
    dir.put(
        "main.dur",
        "pure int main(){auto data=own_bytes(bytes_from_hex(\"2a\"));
                         auto alias=ref data; return bytes_get(borrow_bytes(alias),0);}",
    );
    expect(dir.cli("check"), "OK");
    expect(dir.cli("run"), "42");

    for (source, fragment) in [
        (
            "int main(){mut auto x=1;x=false;return x;}",
            "expected Int, found Bool",
        ),
        (
            "int main(){auto x=1;x=2;return x;}",
            "assignment to immutable binding",
        ),
        ("int main(){auto x;return 0;}", "expected '='"),
        (
            "int main(){auto x=own_bytes(bytes_from_hex(\"00\"));auto duplicate=x;return 0;}",
            "requires move or an explicit borrow",
        ),
        ("int main(){auto x=y;return x;}", "unknown variable"),
    ] {
        dir.put("main.dur", source);
        let out = dir.cli("check-json");
        assert_eq!(out.status.code(), Some(1), "{source}: {out:?}");
        assert!(
            String::from_utf8_lossy(&out.stdout).contains(fragment),
            "{source}: {out:?}"
        );
    }
}
