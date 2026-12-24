use durc::next::{
    genesis_typed::{decode, lower, Op},
    genesis_typed_vm::{execute, Outcome, TrapKind, Value},
};

#[test]
fn direct_lazy_return_is_canonical_terminal_tree() {
    let source = "bool both(bool a,bool b){return a&&b;} int main(){return 0;}";
    let module = lower(source).unwrap();
    assert_eq!(
        module.functions[0].ops,
        [
            Op::Arg(0),
            Op::BranchFalse(8),
            Op::Arg(1),
            Op::BranchFalse(6),
            Op::Bool(true),
            Op::Ret,
            Op::Bool(false),
            Op::Ret,
            Op::Bool(false),
            Op::Ret,
        ]
    );
    assert_eq!(decode(&module.encode()).unwrap(), module);
    assert_eq!(lower(source).unwrap().encode(), module.encode());
    for a in [true, false] {
        for b in [true, false] {
            let r = execute(&module, "both", &[Value::Bool(a), Value::Bool(b)], 65536, 0).unwrap();
            assert_eq!(r.outcome, Outcome::Value(Value::Bool(a && b)));
            assert_eq!(r.fuel_used, if a { 6 } else { 4 });
        }
    }
}

#[test]
fn short_circuit_preserves_trap_order_and_fuel() {
    let m = lower("bool divtest(int x){return 1/x>0;} bool andtest(bool x){return x&&divtest(0);} bool ortest(bool x){return x||divtest(0);} bool reverse(bool x){return divtest(0)&&x;} bool nottest(bool x){return !(x&&divtest(0));} int main(){return 0;}").unwrap();
    for (name, arg, result) in [
        ("andtest", false, false),
        ("ortest", true, true),
        ("nottest", false, true),
    ] {
        let r = execute(&m, name, &[Value::Bool(arg)], 65536, 20).unwrap();
        assert_eq!(r.outcome, Outcome::Value(Value::Bool(result)));
        assert_eq!(r.fuel_used, 4);
        assert!(r.trace.iter().all(|e| e.function == name));
    }
    for (name, arg) in [
        ("andtest", true),
        ("ortest", false),
        ("reverse", false),
        ("nottest", true),
    ] {
        let r = execute(&m, name, &[Value::Bool(arg)], 65536, 20).unwrap();
        assert!(
            matches!(r.outcome,Outcome::Trap(ref t) if t.kind==TrapKind::DivisionByZero && t.function=="divtest")
        );
    }
    for fuel in [0, 1, 2, 3] {
        let r = execute(&m, "andtest", &[Value::Bool(false)], fuel, 0).unwrap();
        assert!(matches!(r.outcome,Outcome::Trap(ref t) if t.kind==TrapKind::FuelExhausted));
        assert_eq!(r.fuel_used, fuel);
    }
}

#[test]
fn terminal_nested_bool_returns_and_unsupported_positions() {
    let m = lower("bool choose(bool a,bool b,bool c){if(a){return b||c;}else{return !(b&&c);}} int main(){if(choose(true,false,true)){return 42;}else{return 0;}}").unwrap();
    for a in [true, false] {
        for b in [true, false] {
            for c in [true, false] {
                let r = execute(
                    &m,
                    "choose",
                    &[Value::Bool(a), Value::Bool(b), Value::Bool(c)],
                    65536,
                    0,
                )
                .unwrap();
                assert_eq!(
                    r.outcome,
                    Outcome::Value(Value::Bool(if a { b || c } else { !(b && c) }))
                );
            }
        }
    }
    for source in [
        "bool f(bool a,bool b){bool c=a&&b;return c;} int main(){return 0;}",
        "bool f(bool a){return a;} bool g(bool a,bool b){return f(a&&b);} int main(){return 0;}",
        "bool f(bool a,bool b){return (a&&b)==true;} int main(){return 0;}",
        "int main(){return true&&false;}",
        "bool f(bool a){return a&&1;} int main(){return 0;}",
        "bool f(bool a){return false&&missing();} int main(){return 0;}",
    ] {
        assert!(lower(source).is_err(), "{source}");
    }
    for count in [16, 17] {
        let expr = vec!["a"; count].join("&&");
        let s = format!("bool f(bool a){{return {expr};}} int main(){{return 0;}}");
        assert_eq!(lower(&s).is_ok(), count == 16, "{s}");
    }
}
