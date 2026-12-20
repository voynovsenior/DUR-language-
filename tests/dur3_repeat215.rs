use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur2Trap, Dur3Result};

#[test]
fn unconditional_transaction_loops_commit_with_exact_jump_fuel_and_rollback_one_short() {
    let source = "
        int main(mut int n) {
            loop {
                if (n) { n = n - 1; continue; }
                break;
            }
            return n;
        }";
    let compiled = build_transaction(source).unwrap();
    let p = verify_dur3(&compiled).unwrap();
    for n in 0..=32 {
        let before = [n];
        let exact = 7 * n as u64 + 5;
        let done = p.execute_transaction(&before, exact).unwrap();
        assert_eq!(done.fuel_used, exact, "{n}");
        assert_eq!(
            done.result,
            Dur3Result::Committed {
                value: 0,
                state: vec![0]
            }
        );
        let short = p.execute_transaction(&before, exact - 1).unwrap();
        assert_eq!(short.fuel_used, exact - 1);
        assert!(matches!(
            short.result,
            Dur3Result::RolledBack {
                code: Dur2Trap::FuelExhausted,
                ..
            }
        ));
        assert_eq!(before, [n]);
    }
}

#[test]
fn loop_break_and_continue_target_the_innermost_construct() {
    let source = "
        int main(mut int total, mut int n) {
            loop {
                if (n == 0) { break; }
                n = n - 1;
                loop {
                    total = total + 2;
                    break;
                }
                continue;
            }
            return total;
        }";
    let compiled = build_transaction(source).unwrap();
    let p = verify_dur3(&compiled).unwrap();
    assert_eq!(
        p.execute_transaction(&[36, 3], 500).unwrap().result,
        Dur3Result::Committed {
            value: 42,
            state: vec![42, 0]
        },
    );
    let reserved = "int main(){mut int loop=1;return loop;}";
    assert!(build_loop(reserved).is_err());
    assert!(build_transaction("int main(int loop){return loop;}").is_err());
    assert!(build_loop("int main(){loop {break;} return 42;}").is_err());
    assert_eq!(
        build_transaction("int main(){loop {continue;} return 42;}")
            .unwrap_err()
            .message,
        "unreachable source statement",
    );
    assert_eq!(
        build_transaction("int main(){loop {break;}}")
            .unwrap_err()
            .message,
        "not all paths provably return",
    );
}

#[test]
fn empty_loop_is_one_metered_back_edge_and_cannot_commit() {
    let compiled = build_transaction("int main(){loop {}}").unwrap();
    assert_eq!(
        compiled,
        [b'D', b'U', b'R', b'3', 0, 0, 0, 0, 5, 0, 0, 0, 0, 0]
    );
    let p = verify_dur3(&compiled).unwrap();
    for fuel in [0, 1, 2, 1000] {
        let out = p.execute_transaction(&[], fuel).unwrap();
        assert_eq!(out.fuel_used, fuel);
        assert_eq!(
            out.result,
            Dur3Result::RolledBack {
                code: Dur2Trap::FuelExhausted,
                pc: 0,
                offset: 8,
            }
        );
    }
}
