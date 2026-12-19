#![forbid(unsafe_code)]

use durc::bytecode::{build_transaction, verify_dur3, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

const SOURCE: &str = "
    pure int margin(int x){return triple(x)+1;}
    pure int triple(int x){return x*3;}
    int main(mut int balance,int delta){balance=balance+margin(delta);return balance;}
";

#[test]
fn forward_calls_and_chained_reuse_match_integer_oracle() {
    let code = build_transaction(SOURCE).unwrap();
    let p = verify_dur3(&code).unwrap();
    assert_eq!(p.state_slots(), 2);
    for balance in [-1000, -20, 0, 20, 1000] {
        for delta in [-40, -1, 0, 1, 40] {
            let input = [balance, delta];
            let after = balance + 3 * delta + 1;
            let out = p.execute_transaction(&input, 20).unwrap();
            assert_eq!(out.fuel_used, 10);
            assert_eq!(
                out.result,
                Dur3Result::Committed {
                    value: after,
                    state: vec![after, delta]
                }
            );
        }
    }
}

#[test]
fn check_all_graphs_and_bound_depth_per_call_and_whole_main_expansions() {
    for (program, expected) in [
        ("pure int a(int x){return a(x);} int main(){return 0;}", "recursive transaction helper call"),
        ("pure int a(int x){return b(x);} pure int b(int x){return a(x);} int main(){return 0;}", "recursive transaction helper call"),
        ("pure int a(int x){return nonexistent(x);} int main(){return 0;}", "unknown transaction helper"),
        ("pure int a(int x){return b();} pure int b(int x){return x;} int main(){return 0;}", "wrong transaction helper argument count"),
        ("pure int a(int x){return b(balance);} pure int b(int x){return x;} int main(int balance){return 0;}", "pure helper can only read its own parameters"),
    ] {
        assert_eq!(build_transaction(program).unwrap_err().message, expected, "{program}");
    }
    let chain = |len, branching| {
        let mut s = "pure int h0(int n){return n;}\n".to_string();
        for i in 1..len {
            let prev = format!("h{}", i - 1);
            let expression = if branching {
                format!("{prev}({prev}(n))")
            } else {
                format!("{prev}(n)")
            };
            s.push_str(&format!("pure int h{i}(int n){{return {expression};}}\n"));
        }
        s
    };
    assert!(build_transaction(&(chain(8, false) + "int main(){return h7(42);}")).is_ok());
    assert_eq!(
        build_transaction(&(chain(9, false) + "int main(){return 0;}"))
            .unwrap_err()
            .message,
        "transaction helper call depth limit"
    );
    let leaves = (0..32).map(|_| "n").collect::<Vec<_>>().join("+");
    let broad = format!(
        "pure int p(int n){{return {leaves};}} \
         pure int q(int n){{return p(p(p(p(n))));}} \
         pure int r(int n){{return q(q(q(q(n))));}} int main(){{return 0;}}"
    );
    assert_eq!(
        build_transaction(&broad).unwrap_err().message,
        "transaction helper expansion limit"
    );
    let calls = |n| (0..n).map(|_| "h7(1)").collect::<Vec<_>>().join("+");
    let code =
        build_transaction(&(chain(8, true) + &format!("int main(){{return {};}}", calls(19))))
            .unwrap();
    assert_eq!(
        verify_dur3(&code)
            .unwrap()
            .execute_transaction(&[], 50)
            .unwrap()
            .result,
        Dur3Result::Committed {
            value: 19,
            state: vec![]
        }
    );
    let large = chain(8, true) + &format!("int main(){{return {};}}", calls(20));
    assert_eq!(
        build_transaction(&large).unwrap_err().message,
        "transaction helper total expansion limit"
    );
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-helper-chain-{}-{}",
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
fn public_cli_checks_unused_chains_and_exact_metered_rollback() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(dir.0.join("chain.dur"), SOURCE).unwrap();
    assert!(call(&["check-transaction", "chain.dur"]).status.success());
    assert!(call(&["build-transaction", "chain.dur", "chain.durb"])
        .status
        .success());
    assert_eq!(
        &fs::read(dir.0.join("chain.durb")).unwrap()[..8],
        b"DUR3\x02\0\0\0"
    );
    assert!(call(&["make-dur3-state", "input.d3s", "35", "2"])
        .status
        .success());
    let original = fs::read(dir.0.join("input.d3s")).unwrap();
    let commit = call(&["run-dur3-v1", "chain.durb", "input.d3s", "out"]);
    assert!(commit.status.success(), "{commit:?}");
    assert_eq!(commit.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"committed\",\"value\":42,\"fuel_used\":10}\n");
    let expected = b"D3S1\x02\0\0\0\x2a\0\0\0\0\0\0\0\x02\0\0\0\0\0\0\0";
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), expected);

    let trapped = call(&[
        "run-dur3-v1",
        "chain.durb",
        "input.d3s",
        "never",
        "--fuel",
        "8",
    ]);
    assert!(trapped.status.success(), "{trapped:?}");
    assert_eq!(trapped.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":1,\"pc\":8,\"offset\":72,\"fuel_used\":8}\n");

    fs::write(dir.0.join("badarg.dur"),
        "pure int wrap(int a,int b){return take(a,1/(b-b));} pure int take(int a,int b){return a;} int main(mut int x,int p){x=x+1;return wrap(x,p);}")
        .unwrap();
    assert!(call(&["build-transaction", "badarg.dur", "badarg.durb"])
        .status
        .success());
    for destination in ["out", "never"] {
        let roll = call(&["run-dur3-v1", "badarg.durb", "input.d3s", destination]);
        assert!(roll.status.success(), "{roll:?}");
        assert_eq!(roll.stdout,
            b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":3,\"pc\":8,\"offset\":68,\"fuel_used\":9}\n");
    }

    fs::write(
        dir.0.join("cycle.dur"),
        "pure int a(int n){return b(n);} pure int b(int n){return a(n);} int main(){return 0;}",
    )
    .unwrap();
    let rejected = call(&["build-transaction", "cycle.dur", "cycle.durb"]);
    assert_eq!(rejected.status.code(), Some(1));
    assert!(rejected.stdout.is_empty());
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("recursive transaction helper call"));
    assert!(!dir.0.join("cycle.durb").exists());
    assert!(!dir.0.join("never").exists());
    assert_eq!(fs::read(dir.0.join("input.d3s")).unwrap(), original);
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), expected);
}
