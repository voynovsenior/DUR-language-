use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command, Output},
    time::{SystemTime, UNIX_EPOCH},
};

struct Fixture(PathBuf);

impl Fixture {
    fn new(name: &str) -> Self {
        let path = env::temp_dir().join(format!(
            "dur-profile-{}-{name}-{}",
            process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
}

fn assert_ok(out: Output, expected: &[u8]) {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(
        String::from_utf8_lossy(&out.stdout).trim().as_bytes(),
        expected
    );
}

#[test]
fn profiles_preserve_result_overflow_and_bounds_and_support_packages() {
    let dir = Fixture::new("program");
    fs::write(
        dir.0.join("dur.project"),
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    )
    .unwrap();
    let main = dir.0.join("main.dur");
    let overflow = dir.0.join("overflow.dur");
    let bounds = dir.0.join("bounds.dur");
    fs::write(
        &main,
        "int mul(int x){return x*6;} int main(){return mul(7);}",
    )
    .unwrap();
    fs::write(
        &overflow,
        "int add(int x){return x+1;} int main(){return add(9223372036854775807);}",
    )
    .unwrap();
    fs::write(
        &bounds,
        "int bad(int i){int[2] a = [2,3];return a[i];} int main(){return bad(2);}",
    )
    .unwrap();
    for p in ["debug", "speed", "size"] {
        let exe = dir.0.join(format!("my {p}{}", env::consts::EXE_SUFFIX));
        assert_ok(
            cli()
                .args(["package", "build", "--profile", p])
                .arg(&dir.0)
                .arg(&exe)
                .output()
                .unwrap(),
            b"",
        );
        assert_ok(Command::new(&exe).output().unwrap(), b"42");
        for (src, error) in [
            (&overflow, "addition overflow"),
            (&bounds, "index out of bounds"),
        ] {
            let out = cli()
                .args(["run", "--profile", p])
                .arg(src)
                .output()
                .unwrap();
            assert!(!out.status.success());
            let err = String::from_utf8_lossy(&out.stderr);
            assert!(err.contains(error), "{p}: {err}");
        }
    }
    assert_ok(
        cli().args(["package", "run"]).arg(&dir.0).output().unwrap(),
        b"42",
    );
}

#[test]
fn wrong_or_missing_profile_fails_before_reading_input() {
    for args in [
        vec!["build", "--profile", "weird", "does-not-exist", "out"],
        vec!["run", "--profile"],
        vec!["package", "run", "--profile", "unknown", "missing"],
    ] {
        let out = cli().args(args).output().unwrap();
        assert!(!out.status.success());
        assert!(String::from_utf8_lossy(&out.stderr)
            .contains("--profile requires one of: debug, speed, size"));
    }
    let out = cli()
        .args(["check", "--profile", "speed", "file.dur"])
        .output()
        .unwrap();
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("usage:"));
}

#[test]
fn host_size_profile_runs_locked_example() {
    let out = cli()
        .args(["run", "--profile", "size"])
        .arg(Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/ownership141.dur"))
        .env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT")
        .output()
        .unwrap();
    assert_ok(out, b"142");
}
