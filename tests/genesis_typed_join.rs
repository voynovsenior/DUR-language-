#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
fn run(s: &str) -> vm::Outcome {
    vm::execute(&ir::lower(s).unwrap(), "main", &[], 65536, 0)
        .unwrap()
        .outcome
}

#[test]
fn branch_local_assignment_and_shared_continuation_selected_once() {
    let source = "int twice(int x){return x+x;} bool cond(bool b){return b;} int choose(bool b,int seed){mut int x=seed;mut bool ready=false;int old=x;if(cond(b)){x+=1;ready=true;}else{x-=1;ready=false;}int snapshot=x;x=twice(x);if(ready&&old==20){return x;}else{return snapshot;}} int main(){return choose(true,20);}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
    assert_eq!(
        m.functions
            .iter()
            .filter(|f| f.name.starts_with("genesis_join_"))
            .count(),
        2
    );
    for (flag, expected) in [(true, 42), (false, 19)] {
        let report = vm::execute(
            &m,
            "choose",
            &[vm::Value::Bool(flag), vm::Value::Int(20)],
            65536,
            256,
        )
        .unwrap();
        assert_eq!(report.outcome, vm::Outcome::Value(vm::Value::Int(expected)));
        assert_eq!(
            report
                .trace
                .iter()
                .filter(|e| e.function == "cond" && e.pc == 0 && e.phase == vm::Phase::Before)
                .count(),
            1
        );
        assert_eq!(
            report
                .trace
                .iter()
                .filter(|e| e.function == "twice" && e.pc == 0 && e.phase == vm::Phase::Before)
                .count(),
            1
        );
        let active = report
            .trace
            .iter()
            .filter(|e| e.function.starts_with("genesis_join_"))
            .map(|e| e.function.as_str())
            .collect::<std::collections::BTreeSet<_>>();
        assert_eq!(active.len(), 1);
    }
    assert_eq!(run(source), vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(
        run("int main(){mut int x=40;if(true){x+=2;}return x;}"),
        vm::Outcome::Value(vm::Value::Int(42))
    );
}
#[test]
fn skipped_arm_and_shared_continuation_preserve_first_fault() {
    for flag in [true, false] {
        let source =
            format!("int main(){{mut int x=20;if({flag}){{x+=1;}}else{{x=1/0;}} x*=2;return x;}}");
        let actual = run(&source);
        if flag {
            assert_eq!(actual, vm::Outcome::Value(vm::Value::Int(42)));
        } else {
            let vm::Outcome::Trap(t) = actual else {
                panic!("lost active trap")
            };
            assert_eq!(t.kind, vm::TrapKind::DivisionByZero);
        }
    }
    let a = "int main(){mut int x=1;if(true){x=1/0;}else{x=42;}x=9223372036854775807+1;return x;}";
    let b = "int main(){mut int x=1;if(false){x=1/0;}else{x=42;}x=9223372036854775807+1;return x;}";
    for (s, k) in [
        (a, vm::TrapKind::DivisionByZero),
        (b, vm::TrapKind::Overflow),
    ] {
        let vm::Outcome::Trap(t) = run(s) else {
            panic!("lost join trap")
        };
        assert_eq!(t.kind, k);
    }
}
#[test]
fn bounded_join_rejects_early_returns_nested_joins_aliases_and_capture_overflow() {
    for s in [
        "int main(){mut int x=1;if(true){x=42;return x;}else{x=2;}return x;}",
        "int main(){mut int x=1;if(true){x=2;if(true){x=3;}}else{x=4;}return x;}",
        "int main(){mut int x=1;if(true){x=2;}else{x=3;}if(true){x=4;}else{x=5;}if(true){x=6;}else{x=7;}if(true){x=8;}else{x=9;}return x;}",
        "int main(){mut int x=1;if(true){int y=42;x=y;}else{x=2;}return x;}",
        "int main(){mut int x=1;mut ref int p=mut ref x;if(true){x=42;}else{x=0;}return *p;}",
        "int main(){mut int x=1;if(true){x=true;}else{x=0;}return x;}",
        "int main(){mut auto x=1;if(true){x=42;}else{x=0;}return x;}",
        "int main(){mut int x=1;int genesis_join_0_0=1;if(true){x=42;}else{x=0;}return x;}",
        "int main(){mut int x=1;int genesis_join_arg_0_0_0=1;if(true){x=42;}else{x=0;}return x;}",
        "int main(){mut bool x=false;if(true){x=true&&false;}else{x=true;}if(x){return 1;}else{return 42;}}",
        "int main(){mut int x=1;if(true){x=2;}else{x=3;}while(x<42){x+=1;}return x;}",
    ] {
        assert!(ir::lower(s).is_err(), "admitted unsupported join {s}");
    }
    let source = |n: usize| {
        let mut s = String::from("int main(){mut int x=1;");
        for i in 1..n {
            s.push_str(&format!("int p{i}=0;"));
        }
        s.push_str("if(true){x=42;}else{x=0;}return x;}");
        s
    };
    assert_eq!(run(&source(16)), vm::Outcome::Value(vm::Value::Int(42)));
    assert!(
        ir::lower(&source(17))
            .unwrap_err()
            .contains("capture limit")
    );
    let arm = |n: usize| {
        format!(
            "int main(){{mut int x=0;if(true){{{}}}else{{x=1;}}return x;}}",
            "x+=1;".repeat(n)
        )
    };
    assert_eq!(run(&arm(32)), vm::Outcome::Value(vm::Value::Int(32)));
    assert!(ir::lower(&arm(33)).is_err());
}
#[test]
fn exact_join_inventory_and_generated_function_limits() {
    let source = |joins: usize, fillers: usize| {
        let mut s = String::new();
        for i in 0..joins {
            s.push_str(&format!(
                "int f{i}(){{mut int x=0;if(true){{x=42;}}else{{x=0;}}return x;}}"
            ));
        }
        s.push_str("int main(){return f0();}");
        for i in 0..fillers {
            s.push_str(&format!("int filler{i}(){{return 0;}}"));
        }
        s
    };
    let max = source(8, 0);
    assert_eq!(ir::lower(&max).unwrap().functions.len(), 25);
    assert_eq!(run(&max), vm::Outcome::Value(vm::Value::Int(42)));
    let excess = source(9, 0);
    assert!(durc::next::check(&excess).is_ok());
    assert!(
        ir::lower(&excess)
            .unwrap_err()
            .contains("expansion function limit")
    );
    assert_eq!(ir::lower(&source(8, 103)).unwrap().functions.len(), 128);
    assert!(
        ir::lower(&source(8, 104))
            .unwrap_err()
            .contains("expansion function limit")
    );
}

#[test]
fn three_sequential_joins_only_execute_selected_continuations() {
    let source = "bool cond(bool b){return b;} int finish(int n){return n;} int choose(bool a,bool b,bool c){mut int x=0;if(cond(a)){x+=20;}else{x+=1;}if(cond(b)){x+=20;}else{x+=2;}if(cond(c)){x+=2;}else{x+=4;}return finish(x);} int main(){return choose(true,true,true);}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
    assert_eq!(
        m.functions
            .iter()
            .filter(|f| f.name.starts_with("genesis_join_"))
            .count(),
        14
    );
    for a in [false, true] {
        for b in [false, true] {
            for c in [false, true] {
                let report = vm::execute(
                    &m,
                    "choose",
                    &[vm::Value::Bool(a), vm::Value::Bool(b), vm::Value::Bool(c)],
                    65536,
                    4096,
                )
                .unwrap();
                let expected =
                    (if a { 20 } else { 1 }) + (if b { 20 } else { 2 }) + (if c { 2 } else { 4 });
                assert_eq!(report.outcome, vm::Outcome::Value(vm::Value::Int(expected)));
                assert_eq!(
                    report
                        .trace
                        .iter()
                        .filter(|e| e.function == "cond"
                            && e.pc == 0
                            && e.phase == vm::Phase::Before)
                        .count(),
                    3
                );
                assert_eq!(
                    report
                        .trace
                        .iter()
                        .filter(|e| e.function == "finish"
                            && e.pc == 0
                            && e.phase == vm::Phase::Before)
                        .count(),
                    1
                );
                let active = report
                    .trace
                    .iter()
                    .filter(|e| e.function.starts_with("genesis_join_"))
                    .map(|e| e.function.as_str())
                    .collect::<std::collections::BTreeSet<_>>();
                assert_eq!(active.len(), 3);
            }
        }
    }
    assert_eq!(run(source), vm::Outcome::Value(vm::Value::Int(42)));
    let dependent = "int main(){mut int x=0;if(true){x=20;}else{x=1;}int y=x+1;if(y==21){x+=22;}else{x=0;}return x;}";
    assert_eq!(run(dependent), vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn sequence_traps_prevent_later_condition_and_continuation() {
    let first = "bool cond(){return true;} int finish(int n){return n;} int main(){mut int x=0;if(true){x=1/0;}else{x=1;}if(cond()){x+=2;}else{x+=3;}return finish(x);}";
    let second = "bool cond(){return true;} int finish(int n){return n;} int main(){mut int x=0;if(false){x=1/0;}else{x=1;}if(cond()){x=1/0;}else{x+=3;}return finish(x);}";
    for (s, cond_count) in [(first, 0), (second, 1)] {
        let m = ir::lower(s).unwrap();
        let r = vm::execute(&m, "main", &[], 65536, 4096).unwrap();
        let vm::Outcome::Trap(t) = r.outcome else {
            panic!("lost join trap")
        };
        assert_eq!(t.kind, vm::TrapKind::DivisionByZero);
        assert_eq!(
            r.trace
                .iter()
                .filter(|e| e.function == "cond" && e.pc == 0 && e.phase == vm::Phase::Before)
                .count(),
            cond_count
        );
        assert!(!r.trace.iter().any(|e| e.function == "finish"));
    }
}
#[test]
fn sequence_expanded_decision_budget_and_source_depth() {
    let f = |name: &str, n: usize| {
        format!(
            "int {name}(){{mut int x=0;{}return x;}}",
            "if(true){x+=1;}else{x-=1;}".repeat(n)
        )
    };
    let accepted = format!("{}{}int main(){{return f0();}}", f("f0", 3), f("f1", 1));
    let m = ir::lower(&accepted).unwrap();
    assert_eq!(m.functions.len(), 19);
    assert_eq!(run(&accepted), vm::Outcome::Value(vm::Value::Int(3)));
    let excess = format!("{}{}int main(){{return f0();}}", f("f0", 3), f("f1", 2));
    assert!(
        ir::lower(&excess)
            .unwrap_err()
            .contains("expansion function limit")
    );
    let four = format!("{}int main(){{return f0();}}", f("f0", 4));
    assert!(ir::lower(&four).unwrap_err().contains("three sequential"));
}
