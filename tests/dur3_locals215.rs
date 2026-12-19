#![forbid(unsafe_code)]

use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

#[test]
fn lexical_shadows_and_loop_refresh_match_independent_integer_oracle() {
    let source = r#"
int main(mut int cursor, mut int accumulator, int threshold) {
    let int base = cursor;
    {
        let int base = base + threshold;
        accumulator = accumulator + base;
    }
    while (cursor < threshold) {
        let int old = cursor;
        let int64 old_alias = old;
        cursor = cursor + 1;
        if (old_alias == 0) { continue; }
        accumulator = accumulator + old_alias;
    }
    return accumulator + base;
}"#;
    let p = verify_dur3(&build_transaction(source).unwrap()).unwrap();
    assert_eq!(p.state_slots(), 3);
    for cursor in [-8, -1, 0, 3, 5] {
        for threshold in [-5, -1, 0, 2, 9] {
            let input = [cursor, 17, threshold];
            let accumulator = 17 + cursor + threshold + (cursor..threshold).sum::<i64>();
            assert_eq!(
                p.execute_transaction(&input, 1000).unwrap().result,
                Dur3Result::Committed {
                    value: accumulator + cursor,
                    state: vec![threshold.max(cursor), accumulator, threshold],
                }
            );
        }
    }

    // "let" remains a contextual identifier when not followed by a type.
    let p = verify_dur3(
        &build_transaction(
            "int main(mut int let,int delta){let int before=let; let=let+delta; return before;}",
        )
        .unwrap(),
    )
    .unwrap();
    assert_eq!(
        p.execute_transaction(&[20, 1], 20).unwrap().result,
        Dur3Result::Committed {
            value: 20,
            state: vec![21, 1]
        }
    );
}

#[test]
fn no_mutable_uninitialized_escaped_or_placeholder_local() {
    for source in [
        "int main(){let int x = x; return x;}",
        "int main(){let int x; return 0;}",
        "int main(){let bool x = 1; return 0;}",
        "int main(){let mut int x = 1; return x;}",
        "int main(){let int x = 1; x=2; return x;}",
        "int main(mut int x){ {let int x=1; x=3;}return x;}",
        "int main(){let int x=1; let int x=2; return x;}",
        "int main(){let int return=1; return 0;}",
        "int main(){if(1){let int y=1;} return y;}",
        "int main(int x){while(x){let int y=x;break;} return y;}",
        "int main(int x){if(x){let int y=1;}else{return y;} return x;}",
        "pure int h(){return 2;} int main(){let int h=1; return h;}",
        "pure int h(){let int a=1;return a;} int main(){return h();}",
        "int main(){int obsolete=1; return obsolete;}",
    ] {
        assert!(build_transaction(source).is_err(), "{source}");
    }
    assert!(build_loop("int main(){let int x=1;return x;}").is_err());
    let defs = (0..64)
        .map(|i| format!("let int v{i}=1;"))
        .collect::<String>();
    assert!(build_transaction(&format!("int main(){{{defs} return v63;}}")).is_ok());
    let oversized = format!("int main(){{{defs} let int too_many=42;return too_many;}}");
    assert_eq!(
        build_transaction(&oversized).unwrap_err().message,
        "transaction local declaration limit"
    );
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-temp-local-{}-{}",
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
fn public_cli_meter_and_rollback_prove_locals_neither_repeat_nor_publish() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(dir.0.join("locals.dur"),
        "pure int twice(int n){return n+n;} int main(mut int balance,int delta){let int amount=twice(delta); balance=balance+amount; return amount+amount;}")
        .unwrap();
    assert!(call(&["check-transaction", "locals.dur"]).status.success());
    assert!(call(&["build-transaction", "locals.dur", "locals.durb"])
        .status
        .success());
    assert_eq!(
        &fs::read(dir.0.join("locals.durb")).unwrap()[..8],
        b"DUR3\x02\0\0\0"
    );
    assert!(call(&["make-dur3-state", "input.d3s", "20", "1"])
        .status
        .success());
    let original = fs::read(dir.0.join("input.d3s")).unwrap();
    let commit = call(&["run-dur3-v1", "locals.durb", "input.d3s", "changed"]);
    assert!(commit.status.success(), "{commit:?}");
    assert_eq!(commit.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"committed\",\"value\":4,\"fuel_used\":7}\n");
    let expected = b"D3S1\x02\0\0\0\x16\0\0\0\0\0\0\0\x01\0\0\0\0\0\0\0";
    assert_eq!(fs::read(dir.0.join("changed")).unwrap(), expected);

    let fuel = call(&[
        "run-dur3-v1",
        "locals.durb",
        "input.d3s",
        "never",
        "--fuel",
        "5",
    ]);
    assert!(fuel.status.success(), "{fuel:?}");
    assert_eq!(fuel.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":1,\"pc\":5,\"offset\":45,\"fuel_used\":5}\n");
    assert!(!dir.0.join("never").exists());

    fs::write(
        dir.0.join("trap.dur"),
        "int main(mut int x,int delta){x=x+1;let int unused=1/0;return x;}",
    )
    .unwrap();
    assert!(call(&["build-transaction", "trap.dur", "trap.durb"])
        .status
        .success());
    for destination in ["changed", "never"] {
        let rollback = call(&["run-dur3-v1", "trap.durb", "input.d3s", destination]);
        assert!(rollback.status.success(), "{rollback:?}");
        assert_eq!(rollback.stdout,
            b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":3,\"pc\":6,\"offset\":58,\"fuel_used\":7}\n");
    }
    assert!(!dir.0.join("never").exists());
    assert_eq!(fs::read(dir.0.join("input.d3s")).unwrap(), original);
    assert_eq!(fs::read(dir.0.join("changed")).unwrap(), expected);
    fs::write(
        dir.0.join("bad.dur"),
        "int main(){let int x=1;x=2;return x;}",
    )
    .unwrap();
    let bad = call(&["build-transaction", "bad.dur", "bad.durb"]);
    assert_eq!(bad.status.code(), Some(1));
    assert!(bad.stdout.is_empty());
    assert!(!dir.0.join("bad.durb").exists());
}
