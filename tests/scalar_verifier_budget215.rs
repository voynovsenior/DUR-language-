#![forbid(unsafe_code)]

use std::fmt::Write as _;
use std::fs;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

// A valid source project at exactly the verifier's published bound, and the
// identical project with a single additional unary IR instruction.
#[test]
fn cli_admits_exactly_the_linked_budget_and_rejects_one_more_unit() {
    let dir = std::env::temp_dir().join(format!(
        "dur-scalar-budget-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    fs::create_dir(&dir).unwrap();
    struct Cleanup(std::path::PathBuf);
    impl Drop for Cleanup {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }
    let _cleanup = Cleanup(dir.clone());
    let mut imports = String::new();
    let mut body = String::new();
    for i in 0..512 {
        write!(body, "int v{i}=0;").unwrap();
    }
    body.push_str(&"if(true){}".repeat(1000));
    // With L locals, W=ceil(L/64) and N empty diamonds, each function costs
    // 4 + 2W + 3L + N*(12+7W). Each helper here costs 69,556 units.
    for i in 0..15 {
        write!(imports, "import m{i};").unwrap();
        fs::write(
            dir.join(format!("m{i}.dur")),
            format!("module m{i};int f{i}(){{{body}return 0;}}"),
        )
        .unwrap();
    }
    let src = dir.join("main.dur");
    let empty = dir.join("no-toolchain");
    fs::create_dir(&empty).unwrap();
    let diamonds = "if(true){}".repeat(436);
    let check = |command: &str| {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .env("PATH", &empty)
            .arg(command)
            .arg(&src)
            .output()
            .unwrap()
    };
    // 15 * 69556 + (4 + 436 * 12) = 1048576.
    fs::write(&src, format!("{imports}int main(){{{diamonds}return 0;}}")).unwrap();
    let ok = check("check-deterministic");
    assert!(
        ok.status.success(),
        "{}",
        String::from_utf8_lossy(&ok.stderr)
    );
    fs::write(
        &src,
        format!("{imports}int main(){{{diamonds}return -(0);}}"),
    )
    .unwrap();
    let ordinary = check("check");
    assert!(
        ordinary.status.success(),
        "{}",
        String::from_utf8_lossy(&ordinary.stderr)
    );
    for command in ["check-deterministic", "emit-rust-deterministic"] {
        let rejected = check(command);
        assert_eq!(rejected.status.code(), Some(1));
        assert!(rejected.stdout.is_empty());
        assert!(String::from_utf8_lossy(&rejected.stderr)
            .contains("scalar verification work limit (1048576)"));
    }
}
