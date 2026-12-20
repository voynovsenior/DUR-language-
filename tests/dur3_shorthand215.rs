use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur2Trap, Dur3Result};

#[test]
fn compound_updates_and_branch_chains_emit_the_existing_wire_forms() {
    for op in ['+', '-', '*', '/', '%'] {
        let short = format!("int main(mut int x,int y){{x {op}= y+2; return x;}}");
        let explicit = format!("int main(mut int x,int y){{x=x{op}(y+2);return x;}}");
        assert_eq!(
            build_transaction(&short).unwrap(),
            build_transaction(&explicit).unwrap()
        );
    }
    let short = "int main(mut int out,int n,int d){if(n==1){out+=2;}else if(n==2){out*=3;}else if(n==3){out/=d;}else{out%=5;}return out;}";
    let explicit = "int main(mut int out,int n,int d){if(n==1){out=out+2;}else{if(n==2){out=out*3;}else{if(n==3){out=out/d;}else{out=out%5;}}}return out;}";
    let bytes = build_transaction(short).unwrap();
    assert_eq!(bytes, build_transaction(explicit).unwrap());
    let vm = verify_dur3(&bytes).unwrap();
    for (n, expected) in [(1, 16), (2, 42), (0, 4)] {
        assert_eq!(
            vm.execute_transaction(&[14, n, 0], 500).unwrap().result,
            Dur3Result::Committed {
                value: expected,
                state: vec![expected, n, 0]
            }
        );
    }
    assert!(matches!(
        vm.execute_transaction(&[14, 3, 0], 500).unwrap().result,
        Dur3Result::RolledBack {
            code: Dur2Trap::DivisionByZero,
            ..
        }
    ));
}

#[test]
fn checked_updates_preserve_earlier_state_on_arithmetic_or_fuel_traps() {
    let source = "int main(mut int pending, mut int balance, int delta){pending+=1;balance+=delta;return balance;}";
    let bytes = build_transaction(source).unwrap();
    let vm = verify_dur3(&bytes).unwrap();
    let before = [0, i64::MAX, 1];
    let overflow = vm.execute_transaction(&before, 10).unwrap();
    assert!(matches!(
        overflow.result,
        Dur3Result::RolledBack {
            code: Dur2Trap::IntegerOverflow,
            ..
        }
    ));
    let regular = [0, 41, 1];
    let exhausted = vm.execute_transaction(&regular, 9).unwrap();
    assert!(matches!(
        exhausted.result,
        Dur3Result::RolledBack {
            code: Dur2Trap::FuelExhausted,
            ..
        }
    ));
    let committed = vm.execute_transaction(&regular, 10).unwrap();
    assert_eq!(committed.fuel_used, 10);
    assert_eq!(
        committed.result,
        Dur3Result::Committed {
            value: 42,
            state: vec![1, 42, 1]
        }
    );
    assert_eq!(regular, [0, 41, 1]);
}

#[test]
fn unrecognized_updates_and_deep_branch_chains_are_rejected() {
    let bad = [
        "int main(mut int x){x + = 1;return x;}",
        "int main(mut int x){x +/* gap */= 1;return x;}",
        "int main(int x){x+=1;return x;}",
        "int main(){let int x=1;x+=1;return x;}",
        "int main(mut int x){x&=1;return x;}",
    ];
    for source in bad {
        assert!(build_transaction(source).is_err(), "{source}");
    }
    assert!(build_loop("int main(){mut int x=0;x+=1;return x;}").is_err());
    assert!(
        build_loop("int main(){if(1){return 1;}else if(0){return 0;}else{return 2;}}").is_err()
    );
    let chain = "if(1) {return 1;} else ".repeat(65);
    let source = format!("int main(){{{chain}{{return 0;}}}}");
    assert_eq!(
        build_transaction(&source).unwrap_err().message,
        "loop block nesting limit"
    );
}

#[test]
fn the_readme_progress_example_commits_or_rolls_back_at_its_meter_boundary() {
    let source = include_str!("../examples/dur3_shorthand215/progress.dur");
    let bytes = build_transaction(source).unwrap();
    let vm = verify_dur3(&bytes).unwrap();
    let input = [10, 32];
    let args = [9];
    let complete = vm.execute_with_arguments(&input, &args, 240).unwrap();
    assert_eq!(complete.fuel_used, 240);
    assert_eq!(
        complete.result,
        Dur3Result::Committed {
            value: 42,
            state: vec![42, 0]
        }
    );
    let incomplete = vm.execute_with_arguments(&input, &args, 239).unwrap();
    assert_eq!(incomplete.fuel_used, 239);
    assert!(matches!(
        incomplete.result,
        Dur3Result::RolledBack {
            code: Dur2Trap::FuelExhausted,
            ..
        }
    ));
    assert_eq!(input, [10, 32]);
    assert_eq!(args, [9]);
}
