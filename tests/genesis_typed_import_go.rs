use durc::next::{genesis_typed as ir, genesis_typed_import_go::import_go, genesis_typed_vm as vm};

#[test]
fn go_boolean_typed_pure_lazy_and_trace() {
    let source = "package main
func inv(a bool) bool { return !a }
func both(a bool,b bool) bool {
    return a && inv(b)
}
func either(a bool,b bool) bool { return a || inv(b); }
func mix(a bool,b bool,c bool) bool {
    var v bool = !a == b
    return v || b && c
}
func neg(a bool,b bool) bool { return !(a || inv(b)) }
func main() int64 {
    var yes bool = both(true,false)
    if yes && !false {
        return -9223372036854775808
    } else {
        return 9223372036854775807
    }
}
";
    let dur = import_go(source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    assert_eq!(import_go(source).unwrap(), dur);
    for a in [false, true] {
        for b in [false, true] {
            for (name, expected, evaluate_rhs) in [
                ("both", a && !b, a),
                ("either", a || !b, !a),
                ("neg", !(a || !b), !a),
            ] {
                let report = vm::execute(
                    &module,
                    name,
                    &[vm::Value::Bool(a), vm::Value::Bool(b)],
                    65536,
                    256,
                )
                .unwrap();
                assert_eq!(
                    report.outcome,
                    vm::Outcome::Value(vm::Value::Bool(expected)),
                    "{name}"
                );
                assert_eq!(
                    report.trace.iter().any(|e| e.function == "inv"),
                    evaluate_rhs,
                    "{name}"
                );
                if !evaluate_rhs {
                    assert_eq!(report.fuel_used, 4);
                }
            }
            for c in [false, true] {
                let report = vm::execute(
                    &module,
                    "mix",
                    &[vm::Value::Bool(a), vm::Value::Bool(b), vm::Value::Bool(c)],
                    65536,
                    0,
                )
                .unwrap();
                assert_eq!(
                    report.outcome,
                    vm::Outcome::Value(vm::Value::Bool(!a == b || b && c))
                );
            }
        }
    }
    assert_eq!(
        vm::execute(&module, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(i64::MIN))
    );
}

#[test]
fn go_semicolon_insertion_and_boundaries() {
    for s in [
        "package main; func main() int64 { return 42; };",
        "package main\nfunc main() int64 { return 42 }",
        "package main\r\nfunc main() int64 {\r\nreturn 42\r\n}\r\n",
        "package main\nfunc cmp(a bool,\nb bool,\n) bool { return a == b }\nfunc main() int64 { if cmp(true,\nfalse,\n) { return -9223372036854775808 } else { return 9223372036854775807 } }",
        "package main\nfunc f(a bool,b bool) bool { return a &&\nb }\nfunc main() int64 { if f(false,true) {return 1} else {return 2} }",
        "package main\nfunc f(a bool,b bool,c bool) bool {return (a==b)==c}\nfunc main() int64 {return 0}",
    ] {
        assert!(import_go(s).is_ok(), "{s}");
    }
    for s in [
        "package main func main() int64 { return 1 }",
        "package main\nfunc main()\nint64 {return 1}",
        "package main\nfunc main() int64\n{return 1}",
        "package main\nfunc main() int64 {return\n1}",
        "package main\nfunc main() int64 {if true\n{return 1}else{return 0}}",
        "package main\nfunc main() int64 {if true{return 1}\nelse{return 0}}",
        "package main\nfunc f(a bool\n) bool{return a}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{return a\n&& b}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{return a==b}\nfunc main() int64{if f(true,\nfalse\n){return 1}else{return 0}}",
        "package main\nfunc f() bool{return true} func main() int64{return 0}",
        "package main\nfunc main() int64{return 1}\n\x0b",
        "package main\rfunc main() int64{return 1}",
    ] {
        assert!(import_go(s).is_err(), "accepted invalid Go {s}");
    }
}

#[test]
fn go_refuses_unsupported_effects_shadowing_types_and_lazy_values() {
    for s in [
        "package other\nfunc main() int64{return 0}",
        "package main\nfunc main(){return}",
        "package main\nfunc main() bool{return true}",
        "package main\nfunc f(a,b bool) bool{return a&&b}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{var x bool=true;return a}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{var x bool=x;return x}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{var a bool=false;return a}\nfunc main() int64{return 0}",
        "package main\nfunc f(true bool) bool{return true}\nfunc main() int64{return 0}",
        "package main\nfunc false(a bool) bool{return a}\nfunc main() int64{return 0}",
        "package main\nfunc init(a bool) bool{return a}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{return a}\nfunc g(f bool) bool{return f}\nfunc main() int64{return 0}",
        "package main\nfunc f(g bool) bool{return g}\nfunc g(a bool) bool{return a}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{return f(a)}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{return g(a)}\nfunc g(a bool) bool{return a}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{return !1}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{return a==0}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{var x bool=a&&b;return x}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{return a}\nfunc g(a bool,b bool) bool{return f(a||b)}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{return (a&&b)==true}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{return a==b!=true}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{return a & b}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool,b bool) bool{var x bool=a;if a{x=b;return x}else{return x}}\nfunc main() int64{return 0}",
        "package main\nfunc f(a bool) bool{println(a);return a}\nfunc main() int64{return 0}",
        "package main\nimport \"fmt\"\nfunc main() int64{return 0}",
        "package main\n//go:linkname f x\nfunc main() int64{return 0}",
        "package main\n/* comment */\nfunc main() int64{return 0}",
        "package main\nfunc main() int64{return 9223372036854775808}",
        "package main\nfunc main() int64{return -9223372036854775809}",
        "package main\nfunc main() int64{return 042}",
        "package main\nfunc main() int64{return 0x42}",
        "package main\nfunc main() int64{return 4_2}",
        "package main\nfunc main() int64{return int64(42)}",
        "package main\nfunc main() int64{return true}",
        "package main\nfunc main() int64{if 1{return 1}else{return 0}}",
        "package main\nfunc main() int64{return 0}\nfunc main() int64{return 1}",
    ] {
        assert!(import_go(s).is_err(), "accepted {s}");
    }
    for op in [" && ", " || "] {
        let condition = std::iter::repeat_n("true", 17).collect::<Vec<_>>().join(op);
        let source = format!(
            "package main\nfunc f() bool{{return {condition}}}\nfunc main() int64{{return 0}}"
        );
        assert!(import_go(&source).is_err());
    }
    assert!(import_go(&" ".repeat(65537)).is_err());
}

#[test]
fn go_explicit_i64_bitwise_comparison_precedence_and_calls() {
    let source = "package main
func clearBits(a int64,b int64) int64 { return a &^ b }
func mix(a int64,b int64,c int64) int64 {
    var v int64 = a | b ^ c &^ a & b
    return ^v
}
func compare(a int64,b int64) bool { return a <= b && clearBits(a,b) != 0 }
func choose(flag bool,x int64) int64 {if flag{return x}else{return ^x}}
func main() int64 {return choose(compare(-1,42),42)}
";
    let dur = import_go(source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    assert_eq!(import_go(source).unwrap(), dur);
    let grid = [i64::MIN, -42, -1, 0, 1, 42, i64::MAX];
    for a in grid {
        for b in grid {
            let args = [vm::Value::Int(a), vm::Value::Int(b)];
            let result = vm::execute(&module, "clearBits", &args, 65536, 0).unwrap();
            assert_eq!(result.outcome, vm::Outcome::Value(vm::Value::Int(a & !b)));
            let result = vm::execute(&module, "compare", &args, 65536, 256).unwrap();
            assert_eq!(
                result.outcome,
                vm::Outcome::Value(vm::Value::Bool(a <= b && (a & !b) != 0))
            );
            assert_eq!(
                result.trace.iter().any(|e| e.function == "clearBits"),
                a <= b
            );
            for c in grid {
                let args = [vm::Value::Int(a), vm::Value::Int(b), vm::Value::Int(c)];
                let result = vm::execute(&module, "mix", &args, 65536, 0).unwrap();
                // Go: & and &^ have multiplicative precedence; | and ^
                // share additive precedence and associate left to right.
                assert_eq!(
                    result.outcome,
                    vm::Outcome::Value(vm::Value::Int(!((a | b) ^ ((c & !a) & b))))
                );
            }
        }
    }
    assert_eq!(
        vm::execute(&module, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn go_literal_only_arithmetic_and_signed_limits() {
    for (expr, expected) in [
        ("1+2*3", 7),
        ("(-7+3)*(2^1)", -12),
        ("2 + 3 & 1", 3),
        ("7 &^ 2 * 3", 15),
        ("^ -9223372036854775808", i64::MAX),
        ("^9223372036854775807", i64::MIN),
        ("-(1+2)", -3),
        ("+(-42)", -42),
        ("- -1", 1),
        ("9223372036854775807-1", i64::MAX - 1),
        ("-9223372036854775808+1", i64::MIN + 1),
        ("(-9223372036854775808) &^ (-1)", 0),
    ] {
        let source = format!(
            "package main
func main() int64 {{return {expr}}}"
        );
        let m = ir::lower(&import_go(&source).unwrap()).unwrap();
        assert_eq!(
            vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(expected)),
            "{expr}"
        );
    }
}

#[test]
fn go_wrap_trap_and_type_mismatch_refusals() {
    for s in [
        "package main
func f(x int64) int64{return x+1}
func main() int64{return 0}",
        "package main
func f(x int64,y int64) int64{return x-y}
func main() int64{return 0}",
        "package main
func f(x int64) int64{return x*0}
func main() int64{return 0}",
        "package main
func f(x int64) int64{return -x}
func main() int64{return 0}",
        "package main
func f(x int64) int64{return +x}
func main() int64{return 0}",
        "package main
func f() int64{return 1}
func main() int64{return f()+1}",
        "package main
func main() int64{var x int64=9223372036854775807;return x+1}",
        "package main
func main() int64{return 9223372036854775807+1}",
        "package main
func main() int64{return (9223372036854775807+1)-1}",
        "package main
func main() int64{return -9223372036854775808-1}",
        "package main
func main() int64{return -(-9223372036854775808)}",
        "package main
func main() int64{return (-9223372036854775808)*(-1)}",
        "package main
func main() int64{return -(9223372036854775808)}",
        "package main
func main() int64{return 1--2}",
        "package main
func main() int64{return 1++2}",
        "package main
func f(x int64) bool{return x}
func main() int64{return 0}",
        "package main
func f(x int64) bool{return x==true}
func main() int64{return 0}",
        "package main
func f(x bool) bool{return x>true}
func main() int64{return 0}",
        "package main
func f(x bool) int64{return ^x}
func main() int64{return 0}",
        "package main
func f(x int64) bool{return !x}
func main() int64{return 0}",
        "package main
func f(x int64) int64{return x}
func main() int64{return f(true)}",
        "package main
func f(x bool) bool{return x}
func main() int64{if f(1){return 1}else{return 0}}",
        "package main
func main() int64{var x bool=1;if x{return 1}else{return 0}}",
        "package main
func main() int64{var x int64=true;return x}",
        "package main
func main() int64{var x int=1;return x}",
        "package main
func f(x uint64) uint64{return x}
func main() int64{return 0}",
        "package main
func f(x int64) bool{return (x==1&&x<2)==true}
func main() int64{return 0}",
        "package main
func main() int64{if 1||2{return 1}else{return 0}}",
    ] {
        assert!(import_go(s).is_err(), "accepted {s}");
    }
}

#[test]
fn go_static_div_rem_signed_shift_exact_semantics() {
    use ir::Op;
    for (expr, want, op) in [
        ("7/3", 2, Op::Div),
        ("-7/3", -2, Op::Div),
        ("7/-3", -2, Op::Div),
        ("-7/-3", 2, Op::Div),
        ("7%3", 1, Op::Rem),
        ("-7%3", -1, Op::Rem),
        ("7%-3", 1, Op::Rem),
        ("-7%-3", -1, Op::Rem),
        ("-9223372036854775808/1", i64::MIN, Op::Div),
        ("-9223372036854775808%1", 0, Op::Rem),
        ("9223372036854775807%-1", 0, Op::Rem),
        ("-7>>1", -4, Op::Shr),
        ("-1>>63", -1, Op::Shr),
        ("-9223372036854775808>>63", -1, Op::Shr),
        ("9223372036854775807>>63", 0, Op::Shr),
        ("-1<<63", i64::MIN, Op::Shl),
        ("0<<63", 0, Op::Shl),
        ("-9223372036854775808<<0", i64::MIN, Op::Shl),
        ("1<<62", 1i64 << 62, Op::Shl),
        ("1+8/3<<2", 9, Op::Shl),
        ("8>>1*2", 8, Op::Shr),
        ("1<<2|3", 7, Op::Shl),
        ("8/3&1", 0, Op::Div),
        ("7&^2<<1", 10, Op::Shl),
    ] {
        let source = format!(
            "package main
func main() int64{{return {expr}}}"
        );
        let dur = import_go(&source).unwrap_or_else(|e| panic!("{expr}: {e}"));
        let module = ir::lower(&dur).unwrap();
        assert_eq!(ir::decode(&module.encode()).unwrap(), module);
        assert!(
            module.functions[0].ops.contains(&op),
            "missing checked op {expr}"
        );
        assert_eq!(
            vm::execute(&module, "main", &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(want)),
            "{expr}"
        );
    }
}

#[test]
fn go_static_div_rem_shift_boundary_matrix() {
    let grid = [i64::MIN, -42, -1, 0, 1, 42, i64::MAX];
    let evaluate = |a: i64, op: &str, b: i64, expected: Option<i64>| {
        let source = format!(
            "package main
func main() int64{{return ({a}) {op} ({b})}}"
        );
        if let Some(want) = expected {
            let dur = import_go(&source).unwrap_or_else(|e| panic!("{a} {op} {b}: {e}"));
            let module = ir::lower(&dur).unwrap();
            assert_eq!(
                vm::execute(&module, "main", &[], 65536, 0).unwrap().outcome,
                vm::Outcome::Value(vm::Value::Int(want)),
                "{source}"
            );
        } else {
            assert!(import_go(&source).is_err(), "admitted discrepancy {source}");
        }
    };
    for a in grid {
        for b in grid {
            evaluate(a, "/", b, a.checked_div(b));
            evaluate(a, "%", b, a.checked_rem(b));
        }
        for b in [-1, 0, 1, 31, 32, 62, 63, 64, i64::MAX] {
            let valid = (0..64).contains(&b);
            evaluate(
                a,
                "<<",
                b,
                if valid {
                    i64::try_from(i128::from(a) << (b as u32)).ok()
                } else {
                    None
                },
            );
            evaluate(a, ">>", b, if valid { Some(a >> (b as u32)) } else { None });
        }
    }
}

#[test]
fn go_static_div_rem_shift_refuses_dynamic_or_discrepant_operands() {
    for s in [
        "package main
func f(a int64) int64{return a/1}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return 1/a}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return a%1}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return 1%a}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return a<<0}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return 0<<a}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return a>>1}
func main() int64{return 0}",
        "package main
func f(a int64) int64{return 0>>a}
func main() int64{return 0}",
        "package main
func main() int64{var a int64=0;return 8/a}",
        "package main
func main() int64{return -9223372036854775808/(-1)}",
        "package main
func main() int64{return -9223372036854775808%(-1)}",
        "package main
func main() int64{return 0/0}",
        "package main
func main() int64{return 0%0}",
        "package main
func main() int64{return 1<<63}",
        "package main
func main() int64{return (1<<63)-1}",
        "package main
func main() int64{return -2<<63}",
        "package main
func main() int64{return 0<<64}",
        "package main
func main() int64{return -1>>64}",
        "package main
func main() int64{return 1>>-1}",
        "package main
func main() int64{return 1<<-1}",
        "package main
func main() int64{return 1<<true}",
        "package main
func main() int64{return true/1}",
        "package main
func main() int64{return 1%false}",
        "package main
func main() int64{return 1//2
}",
        "package main
func main() int64{return 1/*2*/}",
        "package main
func main() int64{if true{return 42}else{return 1/0}}",
        "package main
func f() int64{return 1}
func main() int64{return f()<<1}",
        "package main
func main() int64{var a int64=1;a<<=63;return a}",
    ] {
        assert!(import_go(s).is_err(), "accepted {s}");
    }
}

#[test]
fn go_known_i64_local_witnesses_preserve_operations_and_bindings() {
    let source = "package main
func main() int64 {
    var a int64 = 20 + 1
    var b int64 = a * 2
    var c int64 = b / a
    var d int64 = b % a
    var shift int64 = c - 1
    var shifted int64 = a << shift
    var restored int64 = shifted >> shift
    return -(-restored) + (b - a) + d
}";
    let text = import_go(source).unwrap();
    let m = ir::lower(&text).unwrap();
    let f = &m.functions[0];
    assert_eq!(
        f.ops
            .iter()
            .filter(|o| matches!(o, ir::Op::Bind(_)))
            .count(),
        7
    );
    for op in [
        ir::Op::Add,
        ir::Op::Sub,
        ir::Op::Mul,
        ir::Op::Div,
        ir::Op::Rem,
        ir::Op::Shl,
        ir::Op::Shr,
        ir::Op::Neg,
        ir::Op::Local(0),
    ] {
        assert!(f.ops.contains(&op), "lost {op:?}");
    }
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    assert_eq!(text, import_go(source).unwrap());
}
#[test]
fn go_witnesses_refuse_wrap_unknown_and_ambiguous_shift_context() {
    for src in [
        "func main() int64 {var x int64=9223372036854775807;return x+1}",
        "func main() int64 {var x int64=-9223372036854775808;return -x}",
        "func main() int64 {var x int64=-9223372036854775808;return x/-1}",
        "func main() int64 {var x int64=-9223372036854775808;return x%-1}",
        "func main() int64 {var x int64=0;return 7/x}",
        "func main() int64 {var x int64=1;var n int64=63;return x<<n}",
        "func main() int64 {var x int64=1;var n int64=64;return x>>n}",
        "func main() int64 {var x int64=1;var n int64=-1;return x>>n}",
        "func main() int64 {var n int64=2;return 1<<n}",
        "func main() int64 {var n int64=2;if (1<<n)==4{return 42}else{return 0}}",
        "func main() int64 {var n int64=2;return (1+1)<<(n+1)}",
        "func f(a int64) int64 {var x int64=a;return x+1}\nfunc main() int64{return f(1)}",
        "func f() int64{return 1}\nfunc main() int64 {var x int64=f();return x+1}",
        "func main() int64 {var x int64=1;x=9223372036854775807;return x+1}",
        "func main() int64 {var x int64=1;var x int64=2;return x}",
        "func main() int64 {var x int64=0;if true{return 42}else{return 1/x}}",
        "func f() int64 {var x int64=1;return x}\nfunc main() int64{return x+1}",
    ] {
        let source = format!("package main\n{src}");
        assert!(import_go(&source).is_err(), "admitted {src}");
    }
}
#[test]
fn go_typed_known_local_boundary_operations() {
    for (a, b, op, expected) in [
        (-7, 3, "/", -2),
        (-7, 3, "%", -1),
        (i64::MIN, 63, ">>", -1),
        (-1, 63, "<<", i64::MIN),
        (i64::MAX, 0, "<<", i64::MAX),
        (i64::MAX, 1, "-", i64::MAX - 1),
        (0, 63, "<<", 0),
        (42, 3, "&^", 40),
    ] {
        let source = format!(
            "package main\nfunc main() int64 {{var a int64={a};var b int64={b};return a {op} b}}"
        );
        let m = ir::lower(&import_go(&source).unwrap()).unwrap();
        assert_eq!(
            vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(expected))
        );
    }
}

#[test]
#[ignore = "requires actual Go compiler; explicit native differential gate"]
fn go_linear_mutation_witness_vm_and_native() {
    use std::{fs, process::Command};
    #[path = "support/temp_dir.rs"]
    mod temp;
    let mut source = String::from("package main\n");
    let mut cases = Vec::new();
    for (i, (a, op, b)) in [
        (20, "+=", 22),
        (45, "-=", 3),
        (21, "*=", 2),
        (84, "/=", 2),
        (85, "%=", 43),
        (43, "&=", 42),
        (40, "|=", 2),
        (40, "^=", 2),
        (21, "<<=", 1),
        (84, ">>=", 1),
        (43, "&^=", 1),
    ]
    .into_iter()
    .enumerate()
    {
        let n = format!("f{i}");
        source.push_str(&format!(
            "func {n}() int64{{var x int64={a};x {op} {b};return x}}\n"
        ));
        cases.push((n, 42i64));
    }
    source.push_str(
        "func prior() int64{var x int64=20;var old int64=x;x+=1;x*=2;x=x-old;x+=old;return x}\n",
    );
    cases.push(("prior".into(), 42));
    source.push_str("func bits(x int64) int64 {var y int64=x;y^=1;y|=2;y&=7;y&^=1;return y}\n");
    source.push_str("func boolmain() int64{var b bool=false;b=!b;var old bool=b;b=false;if old&&!b{return 42}else{return 0}}\n");
    cases.push(("boolmain".into(), 42));
    source.push_str("func main() int64{var x int64=bits(9);x=21;x*=2;return x}\n");
    cases.push(("main".into(), 42));
    let dur = import_go(&source).unwrap();
    assert!(dur.contains("mut int x"));
    assert!(dur.contains("int old = x;"));
    assert!(!dur.contains("mut int old"));
    for op in ["+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="] {
        assert!(dur.contains(op), "{op}");
    }
    assert!(dur.contains("x &= (~1);"));
    let m = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
    let mut native = source.replace("func main() int64", "func dur_fragment_main() int64");
    native = native.replacen("package main\n", "package main\nimport \"fmt\"\n", 1);
    native.push_str("\nfunc main(){\n");
    let mut expected = String::new();
    for (name, want) in cases {
        assert_eq!(
            vm::execute(&m, &name, &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(want))
        );
        let name = if name == "main" {
            "dur_fragment_main"
        } else {
            &name
        };
        native.push_str(&format!("fmt.Println({name}())\n"));
        expected.push_str(&format!("{want}\n"));
    }
    for x in [i64::MIN, -42, -1, 0, 1, 42, i64::MAX] {
        let want = (((x ^ 1) | 2) & 7) & !1;
        assert_eq!(
            vm::execute(&m, "bits", &[vm::Value::Int(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Int(want))
        );
        native.push_str(&format!("fmt.Println(bits({x}))\n"));
        expected.push_str(&format!("{want}\n"));
    }
    native.push_str("}\n");
    // Pure scalar used only for a compound statement is considered used
    // by Go (whereas a plain assignment-only local remains invalid).
    let native_only = "package main\nfunc main() int64{var x int64=42;x+=1;return 0}";
    assert!(import_go(native_only).is_ok());
    assert!(import_go("package main\nfunc main() int64{var x int64=42;x=1;return 0}").is_err());
    let root = temp::reserve("typed-go-mutation");
    let file = root.join("native.go");
    fs::write(&file, native).unwrap();
    let exe = root.join(format!("native{}", std::env::consts::EXE_SUFFIX));
    let built = Command::new("go")
        .args(["build", "-trimpath", "-o"])
        .arg(&exe)
        .arg(&file)
        .env("GOTOOLCHAIN", "local")
        .env("GO111MODULE", "off")
        .env("GOPROXY", "off")
        .env("GOSUMDB", "off")
        .env(
            "GOCACHE",
            std::env::var_os("GOCACHE")
                .map(std::path::PathBuf::from)
                .unwrap_or_else(|| root.join("cache")),
        )
        .output()
        .unwrap();
    assert!(
        built.status.success(),
        "{}",
        String::from_utf8_lossy(&built.stderr)
    );
    let actual = Command::new(&exe).output().unwrap();
    assert!(actual.status.success());
    assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn go_linear_mutation_refusal_and_newline_placement() {
    for body in [
        "var x int64=9223372036854775807;x+=1;x=42;return x",
        "var x int64=-9223372036854775808;x/=-1;return x",
        "var x int64=-9223372036854775808;x%=-1;return x",
        "var x int64=42;x/=0;return x",
        "var x int64=42;x%=0;return x",
        "var x int64=1;x<<=63;return x",
        "var x int64=0;x>>=64;return x",
        "var x int64=0;x<<=-1;return x",
        "var x int64=42;x=true;return x",
        "var x bool=true;x&=false;return 0",
        "var x int64=42;x=1;var x int64=0;return x",
        "var x int64=42;if true{x=0;return x}else{return x}",
        "var x int64=42;x++;return x",
        "var x int64=42;x--;return x",
        "x:=42;x=0;return x",
        "var x int64=42;var y int64=1;x,y=0,0;return x+y",
        "var x int64=42;x\n+=1;return x",
        "var x int64=42;x\n=1;return x",
        "var x int64=42;x=42;x+=9223372036854775807;return x",
        "var x int64=42;x=0;for true{x=42};return x",
        "var x int64;x=42;return x",
        "var x int64=1;x=1;return 0",
    ] {
        let s = format!("package main\nfunc main() int64{{{body}}}");
        assert!(import_go(&s).is_err(), "admitted unsupported mutation {s}");
    }
    for s in [
        "func f(x int64) int64{x=42;return x}\nfunc main() int64{return f(0)}",
        "func f(a int64) int64{var x int64=42;x=a;x+=1;return x}\nfunc main() int64{return f(0)}",
        "func f(a int64) int64{var x int64=42;x^=a;x+=1;return x}\nfunc main() int64{return f(0)}",
        "func f() int64{return 42}\nfunc main() int64{var x int64=1;x=f();x*=0;return x}",
    ] {
        assert!(
            import_go(&format!("package main\n{s}")).is_err(),
            "admitted unsupported mutation {s}"
        );
    }
    let source = "package main\nfunc main() int64 {\nvar x int64=20\nx +=\n22\nreturn x\n}";
    let m = ir::lower(&import_go(source).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}
