#![forbid(unsafe_code)]
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let p = std::env::temp_dir().join(format!("dur-run-batch-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn batch_checks_every_entry_before_any_execution_and_stops_after_a_trap() {
    let dir = Temp::new();
    let first = dir.0.join("first.dur");
    let second = dir.0.join("second.dur");
    let third = dir.0.join("third.dur");
    fs::write(&first, "int main(){return 41;}").unwrap();
    fs::write(&second, "int main(){return false;}").unwrap();
    fs::write(&third, "int main(){return 43;}").unwrap();
    let command = || {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cmd.args(["run-batch", "--profile", "debug"])
            .args([&first, &second, &third]);
        cmd
    };
    let failed = command()
        .env("PATH", dir.0.join("not-present"))
        .output()
        .unwrap();
    assert!(!failed.status.success(), "{failed:?}");
    assert!(failed.stdout.is_empty(), "{failed:?}");
    assert!(
        String::from_utf8_lossy(&failed.stderr).contains("run-batch item 2"),
        "{failed:?}"
    );

    fs::write(&second, "int main(){return 42;}").unwrap();
    let good = command().output().unwrap();
    assert!(good.status.success(), "{good:?}");
    assert_eq!(
        String::from_utf8_lossy(&good.stdout).replace("\r\n", "\n"),
        "41\n42\n43\n"
    );

    fs::write(&second, "int main(){return 1/0;}").unwrap();
    let trapped = command().output().unwrap();
    assert!(!trapped.status.success(), "{trapped:?}");
    assert_eq!(
        String::from_utf8_lossy(&trapped.stdout).replace("\r\n", "\n"),
        "41\n"
    );
    let error = String::from_utf8_lossy(&trapped.stderr);
    assert!(
        error.contains("run-batch item 2") && error.contains("division by zero"),
        "{trapped:?}"
    );
}

#[test]
fn successive_hosted_programs_are_not_the_same_executable() {
    let dir = Temp::new();
    let a = dir.0.join("a.dur");
    let b = dir.0.join("b.dur");
    fs::write(
        &a,
        "int main(){return bytes_get(bytes_from_hex(\"2a\"),0);}",
    )
    .unwrap();
    fs::write(
        &b,
        "int main(){return bytes_get(bytes_from_hex(\"63\"),0);}",
    )
    .unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["run-batch", "--profile", "debug"])
        .arg(a)
        .arg(b)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        String::from_utf8_lossy(&result.stdout).replace("\r\n", "\n"),
        "42\n99\n"
    );
}
