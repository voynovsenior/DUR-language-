#![forbid(unsafe_code)]

use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

#[test]
fn nested_helpers_keep_parameter_schema_and_match_integer_oracle() {
    let source = "
        pure int twice(int n) { return n + n; }
        pure int combine(int a, int b) { return a*3 + b; }
        pure int constant() { return 7; }
        int main(mut int balance, int delta) {
            balance = combine(twice(balance), twice(delta));
            if (balance >= 0 && constant() == 7) { return balance; }
            return -balance;
        }";
    let p = verify_dur3(&build_transaction(source).unwrap()).unwrap();
    assert_eq!(p.state_slots(), 2);
    for balance in [-1000, -1, 0, 1, 1000] {
        for delta in [-800, -1, 0, 1, 800] {
            let input = [balance, delta];
            let after = 6 * balance + 2 * delta;
            assert_eq!(
                p.execute_transaction(&input, 100).unwrap().result,
                Dur3Result::Committed {
                    value: after.abs(),
                    state: vec![after, delta]
                }
            );
        }
    }
}

#[test]
fn helper_boundaries_fail_closed_even_for_unused_or_skipped_code() {
    for source in [
        "pure int bad(int n) { return state; } int main(int state){return state;}",
        "pure int recurse(int n) { return recurse(n); } int main(){return 0;}",
        "pure int other(int a) { return a; } pure int bad(int a) { return other(a); } int main(){return 0;}",
        "pure int helper(mut int n) { return n; } int main(){return 0;}",
        "pure int helper(int n) { n = 1; return n; } int main(){return 0;}",
        "pure int helper(int n) { return n; } pure int helper(){return 0;} int main(){return 0;}",
        "pure int helper(int n, int n) { return n; } int main(){return 0;}",
        "pure int helper(int n) { return n; } int main(int helper){return helper;}",
        "pure int main() { return 1; } int main(){return 0;}",
        "pure int helper(int n) { return n; } int main(){return helper();}",
        "pure int helper(int n) { return n; } int main(){return helper(1,2);}",
        "pure int helper(int n) { return n; } int main(){if(true || helper()){return 1;} return 0;}",
        "int main(){if(true || absent(0)){return 1;} return 0;}",
        "int main(){return 0;} pure int trailing(){return 0;}",
    ] {
        assert!(build_transaction(source).is_err(), "{source}");
    }
    assert!(build_loop("pure int helper(){return 0;} int main(){return helper();}").is_err());
    let defs = (0..17)
        .map(|i| format!("pure int h{i}(){{return 0;}}"))
        .collect::<String>();
    assert_eq!(
        build_transaction(&(defs + "int main(){return 0;}"))
            .unwrap_err()
            .message,
        "transaction helper count limit"
    );
    let body = (0..66).map(|_| "1").collect::<Vec<_>>().join("+");
    let oversized = format!("pure int large(){{return {body};}} int main(){{return 0;}}");
    assert_eq!(
        build_transaction(&oversized).unwrap_err().message,
        "transaction helper body limit"
    );
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-pure-helper-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }
}
impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn public_cli_inlines_once_checks_both_arguments_and_rolls_back() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(dir.0.join("helper.dur"),
        "pure int twice(int n){return n+n;} pure int bias(){return 3;} int main(mut int balance,int delta){balance=balance+twice(delta);return twice(balance)+bias();}")
        .unwrap();
    assert!(call(&["check-transaction", "helper.dur"]).status.success());
    assert!(call(&["build-transaction", "helper.dur", "helper.durb"])
        .status
        .success());
    assert!(call(&["make-dur3-state", "input.d3s", "20", "1"])
        .status
        .success());
    let commit = call(&["run-dur3-v1", "helper.durb", "input.d3s", "changed"]);
    assert!(commit.status.success(), "{commit:?}");
    assert_eq!(commit.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"committed\",\"value\":47,\"fuel_used\":10}\n");
    assert_eq!(
        fs::read(dir.0.join("changed")).unwrap(),
        b"D3S1\x02\0\0\0\x16\0\0\0\0\0\0\0\x01\0\0\0\0\0\0\0"
    );

    let original = fs::read(dir.0.join("input.d3s")).unwrap();
    let fuel = call(&[
        "run-dur3-v1",
        "helper.durb",
        "input.d3s",
        "never",
        "--fuel",
        "5",
    ]);
    assert!(fuel.status.success(), "{fuel:?}");
    assert_eq!(fuel.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":1,\"pc\":5,\"offset\":45,\"fuel_used\":5}\n");
    assert!(!dir.0.join("never").exists());
    for (name, body, pc, offset, used) in [
        ("ordered", "return pick(7/0, -d);", 6, 58, 7),
        ("ignored", "return pick(9, 1/(d-d));", 9, 77, 10),
    ] {
        let input = format!("{name}.dur");
        let binary = format!("{name}.durb");
        let source = format!(
            "pure int pick(int a,int b){{return a;}} int main(mut int x,int d){{x=x+1;{body}}}"
        );
        fs::write(dir.0.join(&input), source).unwrap();
        assert!(call(&["build-transaction", &input, &binary])
            .status
            .success());
        let rollback = call(&["run-dur3-v1", &binary, "input.d3s", "never"]);
        assert!(rollback.status.success(), "{rollback:?}");
        assert_eq!(
            String::from_utf8_lossy(&rollback.stdout).trim_end(),
            format!(
                r#"{{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":3,"pc":{pc},"offset":{offset},"fuel_used":{used}}}"#
            )
        );
        assert!(!dir.0.join("never").exists());
    }
    assert_eq!(fs::read(dir.0.join("input.d3s")).unwrap(), original);
    fs::write(
        dir.0.join("bad.dur"),
        "pure int helper(){return 1;} int main(){return helper(2);}",
    )
    .unwrap();
    let reject = call(&["build-transaction", "bad.dur", "bad.durb"]);
    assert_eq!(reject.status.code(), Some(1));
    assert!(reject.stdout.is_empty());
    assert!(!dir.0.join("bad.durb").exists());
}
