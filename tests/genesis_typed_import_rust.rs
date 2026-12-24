#[path = "support/temp_dir.rs"]
mod temp;
use durc::next::{
    genesis_typed as ir, genesis_typed_import_rust::import_rust, genesis_typed_vm as vm,
};

#[test]
fn bool_signatures_locals_and_equality() {
    let source = "fn inv(x:bool)->bool{!x}
fn eq(a:bool,b:bool)->bool{return a == b;}
fn mixed(x:i64,b:bool)->i64 { let same:bool = eq(inv(b), false); if same { x } else { -42i64 } }
fn main()->i64 { mixed(42i64,true) }";
    let dur = import_rust(source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(
        module
            .functions
            .iter()
            .find(|f| f.name == "inv")
            .unwrap()
            .ops,
        [ir::Op::Arg(0), ir::Op::Not, ir::Op::Ret]
    );
    assert_eq!(
        module
            .functions
            .iter()
            .find(|f| f.name == "eq")
            .unwrap()
            .ops,
        [ir::Op::Arg(0), ir::Op::Arg(1), ir::Op::Eq, ir::Op::Ret]
    );
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    assert_eq!(import_rust(source).unwrap(), dur);
    let r = vm::execute(&module, "main", &[], 65536, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    for b in [true, false] {
        for a in [true, false] {
            let r = vm::execute(
                &module,
                "eq",
                &[vm::Value::Bool(a), vm::Value::Bool(b)],
                65536,
                0,
            )
            .unwrap();
            assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Bool(a == b)));
        }
        let r = vm::execute(
            &module,
            "mixed",
            &[vm::Value::Int(i64::MIN), vm::Value::Bool(b)],
            65536,
            0,
        )
        .unwrap();
        assert_eq!(
            r.outcome,
            vm::Outcome::Value(vm::Value::Int(if b { i64::MIN } else { -42 }))
        );
    }
}

#[test]
fn typed_rust_refuses_unproven_or_nonrust_constructs() {
    for s in [
        "fn main()->i64{1}",
        "fn main()->i64{true}",
        "fn main()->i64{if 1i64{1i64}else{0i64}}",
        "fn main()->i64{!(true)}",
        "fn main()->i64{if true == 0i64{1i64}else{0i64}}",
        "fn main()->i64{if true == true == false{1i64}else{0i64}}",
        "fn f(x:i64)->i64{x+2i64} fn main()->i64{f(1i64)}",
        "fn main()->i64{1i64.checked_add(2i64).unwrap()}",
        "fn main()->i64{let b = true; if b{1i64}else{0i64}}",
        "fn main()->i64{let mut b:bool=true; if b{b=false;1i64}else{0i64}}",
        "fn main()->i64{let b:bool=b; if b{1i64}else{0i64}}",
        "fn main()->i64{let b:bool=true; let b:bool=false; if b{1i64}else{0i64}}",
        "fn main()->i64{if true{1i64}else{missing()}}",
        "fn main()->i64{if true{1i64}else{2i64};}",
        "fn main()->i64{main()}",
        "fn main()->i64{unsafe{42i64}}",
        "pub fn main()->i64{42i64}",
        "fn main()->i64{42i64}\nfn unused(x:u64)->bool{true}",
        "fn main()->i64{42i64}\nfn unused(x:bool)->bool{!1i64}",
        "fn main()->i64{42i64}\nfn type(x:bool)->bool{x}",
        "fn main()->i64{9223372036854775808i64}",
        "fn main()->i64{let b:bool=true; 42i64}\nfn b()->bool{true}",
        "fn main()->i64{if true{42i64}else{0i64}} garbage",
    ] {
        assert!(import_rust(s).is_err(), "accepted {s}");
    }
}

#[test]
fn exact_i64_boundaries_and_resource_guards() {
    for s in [
        "fn main()->i64{-9223372036854775808i64}",
        "fn main()->i64{9223372036854775807i64}",
        "fn main()->i64{if (true != false) == true{1i64}else{0i64}}",
    ] {
        assert!(import_rust(s).is_ok(), "{s}");
    }
    for s in [
        format!(
            "fn main()->i64{{if {}true{{1i64}}else{{0i64}}}}",
            "!".repeat(33)
        ),
        format!(
            "fn main()->i64{{{}42i64{}}}",
            "(".repeat(33),
            ")".repeat(33)
        ),
        " ".repeat(65537),
        format!("fn main()->i64{{42i64}} {}", "x ".repeat(8200)),
    ] {
        assert!(import_rust(&s).is_err());
    }
}

#[test]
fn rust_lazy_terminal_returns_conditions_and_precedence() {
    let source = "fn right(x:bool)->bool{!x}
fn both(a:bool,b:bool)->bool{a && right(b)}
fn either(a:bool,b:bool)->bool{return a || right(b);}
fn neg(a:bool,b:bool)->bool{!(a && right(b))}
fn mix(a:bool,b:bool,c:bool)->bool{!a == b || b && c}
fn cond(a:bool,b:bool,c:bool)->i64{if a || b && c{42i64}else{0i64}}
fn main()->i64{cond(false,true,true)}";
    let dur = import_rust(source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    assert_eq!(import_rust(source).unwrap(), dur);
    for a in [false, true] {
        for b in [false, true] {
            for (name, expected, evaluate_rhs) in [
                ("both", a && !b, a),
                ("either", a || !b, !a),
                ("neg", !(a && !b), a),
            ] {
                let r = vm::execute(
                    &module,
                    name,
                    &[vm::Value::Bool(a), vm::Value::Bool(b)],
                    65536,
                    256,
                )
                .unwrap();
                assert_eq!(
                    r.outcome,
                    vm::Outcome::Value(vm::Value::Bool(expected)),
                    "{name}"
                );
                assert_eq!(
                    r.trace.iter().any(|e| e.function == "right"),
                    evaluate_rhs,
                    "{name}"
                );
                if !evaluate_rhs {
                    assert_eq!(r.fuel_used, 4);
                }
            }
            for c in [false, true] {
                let args = &[vm::Value::Bool(a), vm::Value::Bool(b), vm::Value::Bool(c)];
                let r = vm::execute(&module, "mix", args, 65536, 0).unwrap();
                assert_eq!(
                    r.outcome,
                    vm::Outcome::Value(vm::Value::Bool(!a == b || b && c))
                );
                let r = vm::execute(&module, "cond", args, 65536, 0).unwrap();
                assert_eq!(
                    r.outcome,
                    vm::Outcome::Value(vm::Value::Int(if a || b && c { 42 } else { 0 }))
                );
            }
        }
    }
    let r = vm::execute(&module, "main", &[], 65536, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(42)));
}

#[test]
fn rust_lazy_scope_and_resource_refusals() {
    for s in [
        "fn main()->i64{true && false}",
        "fn main()->i64{if 1i64 && true{1i64}else{0i64}}",
        "fn f(a:bool,b:bool)->bool{let y:bool=a && b;y} fn main()->i64{0i64}",
        "fn f(a:bool)->bool{a} fn g(a:bool,b:bool)->bool{f(a || b)} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{(a && b)==true} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{true != (a || b)} fn main()->i64{0i64}",
        "fn main()->i64{if !(true && false)==true{1i64}else{0i64}}",
        "fn f(a:bool,b:bool)->bool{a & b} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{a | b} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{a && || b} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{a || b &&} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{a == b != true && false} fn main()->i64{0i64}",
        "fn f(a:bool,b:bool)->bool{a || 2i64} fn main()->i64{0i64}",
    ] {
        assert!(import_rust(s).is_err(), "accepted {s}");
    }
    for op in [" && ", " || "] {
        let condition = std::iter::repeat_n("true", 17).collect::<Vec<_>>().join(op);
        let source = format!("fn f()->bool{{{condition}}} fn main()->i64{{0i64}}");
        assert!(import_rust(&source).is_err(), "accepted unbounded tree");
    }
}

#[test]
fn signed_i64_operations_and_native_debug_release_differential() {
    use std::{fs, process::Command};
    let source = r#"
fn mix(x:i64,y:i64)->i64{ let z:i64 = !x & y ^ x | y; z }
fn cmp(x:i64,y:i64,b:bool)->bool{ x < y && !b || x >= y && b }
fn bit(x:i64)->i64{!x}
fn forward(x:i64)->i64{!later(x)}
fn later(x:i64)->i64{x ^ 42i64}
fn consts()->i64{-(2i64 + 3i64 * (4i64 - 1i64)) + !0i64}
fn bounds()->i64{(-9223372036854775808i64) | 9223372036854775807i64}
fn main()->i64{if cmp(-7i64,2i64,false){forward(mix(12i64,-5i64))}else{consts()}}
"#;
    let translated = import_rust(source).unwrap();
    let module = ir::lower(&translated).unwrap();
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    let op = |name| {
        &module
            .functions
            .iter()
            .find(|f| f.name == name)
            .unwrap()
            .ops
    };
    assert!(op("mix").contains(&ir::Op::BitAnd));
    assert!(op("mix").contains(&ir::Op::BitXor));
    assert!(op("mix").contains(&ir::Op::BitOr));
    assert!(op("bit").contains(&ir::Op::BitNot));
    assert!(op("consts").contains(&ir::Op::Add));
    assert!(op("consts").contains(&ir::Op::Mul));
    assert!(op("consts").contains(&ir::Op::Neg));
    let mut driver = source.replace("fn main()", "fn dur_fragment_main()");
    driver.push_str("\nfn main(){\n");
    let mut expected = String::new();
    let mut check = |name: &str, args: &[vm::Value], rust_call: String| {
        let result = vm::execute(&module, name, args, 65536, 0).unwrap();
        match result.outcome {
            vm::Outcome::Value(vm::Value::Int(v)) => expected.push_str(&format!("{v}\n")),
            vm::Outcome::Value(vm::Value::Bool(v)) => expected.push_str(&format!("{v}\n")),
            other => panic!("unexpected outcome {other:?}"),
        }
        driver.push_str(&format!("println!(\"{{}}\", {rust_call});\n"));
    };
    for &x in &[i64::MIN, -9, 0, 7, i64::MAX] {
        check("bit", &[vm::Value::Int(x)], format!("bit({x}i64)"));
        check("forward", &[vm::Value::Int(x)], format!("forward({x}i64)"));
        for &y in &[i64::MIN, -1, 0, 42, i64::MAX] {
            check(
                "mix",
                &[vm::Value::Int(x), vm::Value::Int(y)],
                format!("mix({x}i64,{y}i64)"),
            );
            for b in [false, true] {
                check(
                    "cmp",
                    &[vm::Value::Int(x), vm::Value::Int(y), vm::Value::Bool(b)],
                    format!("cmp({x}i64,{y}i64,{b})"),
                );
            }
        }
    }
    check("consts", &[], "consts()".into());
    check("bounds", &[], "bounds()".into());
    check("main", &[], "dur_fragment_main()".into());
    driver.push_str("}\n");
    let path = std::env::temp_dir().join(format!("dur-typed-rust-phase30-{}", std::process::id()));
    fs::create_dir(&path).unwrap();
    let file = path.join("driver.rs");
    fs::write(&file, driver).unwrap();
    for (name, flags) in [
        ("debug", ["-C", "overflow-checks=yes"]),
        ("release", ["-C", "overflow-checks=no"]),
    ] {
        let exe = path.join(format!("{name}{}", std::env::consts::EXE_SUFFIX));
        let build = Command::new("rustc")
            .args(flags)
            .arg(&file)
            .arg("-o")
            .arg(&exe)
            .output()
            .unwrap();
        assert!(
            build.status.success(),
            "{}",
            String::from_utf8_lossy(&build.stderr)
        );
        let actual = Command::new(&exe).output().unwrap();
        assert!(
            actual.status.success(),
            "{}",
            String::from_utf8_lossy(&actual.stderr)
        );
        assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    }
    fs::remove_dir_all(path).unwrap();
}

#[test]
fn rust_i64_refuses_dynamic_or_overflowing_arithmetic_and_other_syntax() {
    for s in [
        "fn main()->i64{9223372036854775807i64+1i64}",
        "fn main()->i64{(-9223372036854775808i64)-1i64}",
        "fn main()->i64{-(-9223372036854775808i64)}",
        "fn main()->i64{9223372036854775807i64*2i64}",
        "fn main()->i64{(9223372036854775807i64+1i64)-1i64}",
        "fn f(x:i64)->i64{x*0i64} fn main()->i64{f(42i64)}",
        "fn f(x:i64)->i64{-x} fn main()->i64{f(42i64)}",
        "fn f(a:i64)->i64{let x:i64=a;x+2i64} fn main()->i64{f(1i64)}",
        "fn f(x:i64)->i64{x<<2i64} fn main()->i64{f(1i64)}",
        "fn f(x:i64)->i64{1i64>>x} fn main()->i64{f(2i64)}",
        "fn f(x:i64)->i64{x/2i64} fn main()->i64{f(1i64)}",
        "fn f(x:i64)->i64{1i64%x} fn main()->i64{f(2i64)}",
        "fn main()->i64{1i64 as i64}",
        "fn main()->i64{1u64}",
        "fn main()->i64{if true<false{1i64}else{0i64}}",
        "fn main()->i64{true & false}",
        "fn main()->i64{1i64|false}",
        "fn main()->i64{if 1i64<2i64<3i64{1i64}else{0i64}}",
        "fn f(x:i64)->i64{ f(x) } fn main()->i64{0i64}",
    ] {
        assert!(import_rust(s).is_err(), "accepted {s}");
    }
}

#[test]
fn static_signed_division_remainder_and_shifts_native_differential() {
    use std::{fs, process::Command};
    let expressions = [
        "-7i64 / 3i64",
        "7i64 / -3i64",
        "-7i64 / -3i64",
        "7i64 / 3i64",
        "-7i64 % 3i64",
        "7i64 % -3i64",
        "-7i64 % -3i64",
        "7i64 % 3i64",
        "-9223372036854775808i64 / 1i64",
        "-9223372036854775808i64 % 3i64",
        "9223372036854775807i64 / -1i64",
        "9223372036854775807i64 % -1i64",
        "-1i64 << 63i64",
        "1i64 << 62i64",
        "-9223372036854775808i64 >> 63i64",
        "-7i64 >> 1i64",
        "0i64 << 63i64",
        "9223372036854775807i64 >> 63i64",
        "-9223372036854775808i64 << 0i64",
        "-9223372036854775808i64 >> 0i64",
        "2i64 + 3i64 << 1i64 + 1i64",
        "64i64 >> 2i64 >> 1i64",
        "12i64 / 3i64 * 2i64 + 5i64 % 3i64",
        "2i64 << 2i64 & 7i64 | 1i64",
        "-8i64 >> 1i64 ^ 3i64",
        "!0i64 << (3i64 / 3i64)",
        "1i64 << (6i64 % 4i64)",
        "(1i64 << 62i64) / (1i64 << 31i64)",
        "-9i64 / 2i64 % 3i64",
    ];
    let mut source = String::new();
    let mut driver = String::new();
    for (i, e) in expressions.iter().enumerate() {
        let fun = format!("fn f{i}()->i64{{{e}}}\n");
        source.push_str(&fun);
        driver.push_str(&fun);
    }
    source.push_str("fn main()->i64{0i64}\n");
    driver.push_str("fn main(){\n");
    let dur = import_rust(&source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    let mut expected = String::new();
    for (i, expression) in expressions.iter().enumerate() {
        let name = format!("f{i}");
        let r = vm::execute(&module, &name, &[], 65536, 0).unwrap();
        let vm::Outcome::Value(vm::Value::Int(value)) = r.outcome else {
            panic!("{expression}");
        };
        expected.push_str(&format!("{value}\n"));
        driver.push_str(&format!("println!(\"{{}}\", {name}());\n"));
    }
    driver.push_str("}\n");
    for op in [ir::Op::Div, ir::Op::Rem, ir::Op::Shl, ir::Op::Shr] {
        assert!(
            module.functions.iter().any(|f| f.ops.contains(&op)),
            "missing {op:?}"
        );
    }
    let path = std::env::temp_dir().join(format!("dur-typed-rust-phase31-{}", std::process::id()));
    fs::create_dir(&path).unwrap();
    let file = path.join("driver.rs");
    fs::write(&file, driver).unwrap();
    for (name, flags) in [
        ("debug", ["-C", "overflow-checks=yes"]),
        ("release", ["-C", "overflow-checks=no"]),
    ] {
        let exe = path.join(format!("{name}{}", std::env::consts::EXE_SUFFIX));
        let build = Command::new("rustc")
            .args(flags)
            .arg(&file)
            .arg("-o")
            .arg(&exe)
            .output()
            .unwrap();
        assert!(
            build.status.success(),
            "{}",
            String::from_utf8_lossy(&build.stderr)
        );
        let actual = Command::new(&exe).output().unwrap();
        assert!(
            actual.status.success(),
            "{}",
            String::from_utf8_lossy(&actual.stderr)
        );
        assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    }
    fs::remove_dir_all(path).unwrap();
}

#[test]
fn rust_static_div_rem_shift_refuses_unsafe_or_dynamic_operands() {
    for e in [
        "1i64 / 0i64",
        "1i64 % 0i64",
        "-9223372036854775808i64 / -1i64",
        "-9223372036854775808i64 % -1i64",
        "1i64 << 63i64",
        "2i64 << 62i64",
        "-2i64 << 63i64",
        "9223372036854775807i64 << 1i64",
        "1i64 << -1i64",
        "1i64 >> -1i64",
        "0i64 << 64i64",
        "0i64 >> 64i64",
        "1i64 << 9223372036854775807i64",
        "(1i64 << 63i64) >> 63i64",
        "1i64 / (2i64 - 2i64)",
        "1i64 << (9223372036854775807i64 + 1i64)",
        "1i64 << true",
        "1i64 >> 1u32",
        "1i64 / 1",
        "1i64 % false",
        "1i64 /* block comment */ + 1i64",
        "1i64 <<= 1i64",
        "1i64 >>= 1i64",
    ] {
        let s = format!("fn main()->i64{{{e}}}");
        assert!(import_rust(&s).is_err(), "accepted {s}");
    }
    for e in [
        "x / 1i64",
        "1i64 / x",
        "x % 1i64",
        "1i64 % x",
        "x << 0i64",
        "0i64 << x",
        "x >> 0i64",
        "0i64 >> x",
    ] {
        let s = format!("fn f(x:i64)->i64{{{e}}} fn main()->i64{{f(42i64)}}");
        assert!(import_rust(&s).is_err(), "accepted {s}");
    }
}

#[test]
fn immutable_local_witnesses_preserve_evaluation_and_match_native_rust() {
    use std::{fs, process::Command};
    let bodies = [
        "let x:i64=1i64; x+2i64",
        "let n:i64=-7i64;let d:i64=3i64;let q:i64=n/d;let r:i64=n%d;(q<<d)+r",
        "let a:i64=-1i64;let b:i64=63i64; a<<b",
        "let a:i64=-9223372036854775808i64;let b:i64=63i64; a>>b",
        "let n:i64=9223372036854775807i64;let d:i64=-1i64;n/d",
        "let n:i64=-9223372036854775808i64;let d:i64=3i64;n%d",
        "let a:i64=2i64;let b:i64=a;let c:i64=b;-(c*3i64)",
        "let x:i64=!0i64;let n:i64=x & 63i64; x<<n",
        "let n:i64=4i64;let d:i64=2i64;let x:i64=n/d;1i64<<x",
        "let a:i64=3i64;let b:i64=2i64;let c:i64=a+b; c<<b+1i64",
        "let a:i64=1i64;let b:i64=62i64;let c:i64=a<<b; c>>b",
        "let a:i64=7i64;let b:i64=3i64;let c:i64=a%b; c<<1i64",
        "let x:i64=1i64;let y:i64=x-2i64;let z:i64=y; !z",
        "let x:i64=4i64;let y:i64=2i64;if x>y{x/y}else{x+y}",
        "let x:i64=4i64;let y:i64=2i64;let z:bool=x>y;if z{x/y}else{x+y}",
        "let n:i64=63i64;let zero:i64=0i64; zero<<n",
    ];
    let mut source = String::new();
    let mut driver = String::new();
    for (i, body) in bodies.iter().enumerate() {
        let fun = format!("fn f{i}()->i64{{{body}}}\n");
        source.push_str(&fun);
        driver.push_str(&fun);
    }
    source.push_str("fn main()->i64{f1()}\n");
    driver.push_str("fn main(){\n");
    let dur = import_rust(&source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(
        module
            .functions
            .iter()
            .find(|f| f.name == "f0")
            .unwrap()
            .ops,
        [
            ir::Op::Const(1),
            ir::Op::Bind(0),
            ir::Op::Local(0),
            ir::Op::Const(2),
            ir::Op::Add,
            ir::Op::Ret
        ]
    );
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    let mut expected = String::new();
    for (i, body) in bodies.iter().enumerate() {
        let name = format!("f{i}");
        let r = vm::execute(&module, &name, &[], 65536, 0).unwrap();
        let vm::Outcome::Value(vm::Value::Int(value)) = r.outcome else {
            panic!("{body}");
        };
        expected.push_str(&format!("{value}\n"));
        driver.push_str(&format!("println!(\"{{}}\", {name}());\n"));
    }
    driver.push_str("}\n");
    let path = std::env::temp_dir().join(format!("dur-typed-rust-phase32-{}", std::process::id()));
    fs::create_dir(&path).unwrap();
    let file = path.join("driver.rs");
    fs::write(&file, driver).unwrap();
    for (name, flags) in [
        ("debug", ["-C", "overflow-checks=yes"]),
        ("release", ["-C", "overflow-checks=no"]),
    ] {
        let exe = path.join(format!("{name}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new("rustc")
            .args(flags)
            .arg(&file)
            .arg("-o")
            .arg(&exe)
            .output()
            .unwrap();
        assert!(
            built.status.success(),
            "{}",
            String::from_utf8_lossy(&built.stderr)
        );
        let actual = Command::new(&exe).output().unwrap();
        assert!(
            actual.status.success(),
            "{}",
            String::from_utf8_lossy(&actual.stderr)
        );
        assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    }
    fs::remove_dir_all(path).unwrap();
}

#[test]
fn immutable_local_proof_refuses_unknown_overflow_shadowing_and_mutation() {
    for body in [
        "let a:i64=9223372036854775807i64; a+1i64",
        "let a:i64=-9223372036854775808i64; -a",
        "let a:i64=-9223372036854775808i64;let b:i64=-1i64; a/b",
        "let a:i64=-9223372036854775808i64;let b:i64=-1i64; a%b",
        "let a:i64=0i64;1i64/a",
        "let a:i64=0i64;1i64%a",
        "let a:i64=63i64;1i64<<a",
        "let a:i64=64i64;0i64>>a",
        "let a:i64=-1i64;0i64<<a",
        "let a:i64=9223372036854775807i64;let b:i64=a+1i64;b-1i64",
        "let a:i64=1i64;let a:i64=2i64;a+1i64",
        "let a:i64=a; a+1i64",
        "let a:i64=b;let b:i64=1i64;a+1i64",
        "let mut a:i64=1i64; if true {a=2i64;a} else {a}",
        "let a:i64=1i64;a=2i64;a+1i64",
        "let a=1i64;a+1i64",
        "let a:bool=true;a+1i64",
        "let a:i64=true;a+1i64",
    ] {
        let s = format!("fn main()->i64{{{body}}}");
        assert!(import_rust(&s).is_err(), "accepted {s}");
    }
    for body in [
        "let y:i64=x;y+1i64",
        "let y:i64=x;y<<0i64",
        "let y:i64=x;1i64/y",
        "let y:i64=x;let z:i64=y;z*0i64",
        "let a:i64=1i64;let y:i64=x&0i64; a+y",
    ] {
        let s = format!("fn f(x:i64)->i64{{{body}}} fn main()->i64{{f(42i64)}}");
        assert!(import_rust(&s).is_err(), "accepted {s}");
    }
    for s in [
        "fn f()->i64{42i64} fn main()->i64{let x:i64=f();x+1i64}",
        "fn f()->i64{let x:i64=1i64;x} fn g(x:i64)->i64{x+1i64} fn main()->i64{g(42i64)}",
    ] {
        assert!(import_rust(s).is_err(), "accepted {s}");
    }
}

#[test]
fn rust_fixed_arrays_native_debug_release_and_vm() {
    use std::{fs, process::Command};
    let vals = (0..64)
        .map(|i| format!("{i}i64"))
        .collect::<Vec<_>>()
        .join(",");
    let source = format!(
        r#"
fn inv(x:bool)->bool{{!x}}
fn signed(x:i64,b:bool)->i64 {{
  let a:[i64;2]=[x,!x];
  let flags:[bool;2]=[inv(b),b,];
  let copy:[i64;2]=[a[0], a[1]];
  if flags[0] && !flags[1] {{copy[0]}} else {{copy[1]}}
}}
fn proof()->i64 {{
  let a:[i64;3]=[-6i64,2i64,42i64];
  let b:[i64;2]=[a[0]/a[1],a[2]];
  b[0]<<a[1]
}}
fn max()->i64{{let a:[i64;64]=[{vals}];a[63]}}
fn main()->i64{{let a:[i64;1]=[42i64,];a[0]}}
"#
    );
    let dur = import_rust(&source).unwrap();
    assert!(dur.contains("int[64]"));
    assert!(dur.contains("bool[2]"));
    let m = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
    assert_eq!(m.encode(), ir::lower(&dur).unwrap().encode());
    let mut native = source.replace("fn main()->i64", "fn dur_fragment_main()->i64");
    native.push_str("\nfn main(){\n");
    let mut expected = String::new();
    for x in [i64::MIN, -42, -1, 0, 1, 42, i64::MAX] {
        for b in [false, true] {
            let value = if b { !x } else { x };
            assert_eq!(
                vm::execute(
                    &m,
                    "signed",
                    &[vm::Value::Int(x), vm::Value::Bool(b)],
                    65536,
                    0
                )
                .unwrap()
                .outcome,
                vm::Outcome::Value(vm::Value::Int(value))
            );
            native.push_str(&format!("println!(\"{{}}\",signed({x}i64,{b}));\n"));
            expected.push_str(&format!("{value}\n"));
        }
    }
    for (name, call, value) in [
        ("proof", "proof()", -12),
        ("max", "max()", 63),
        ("main", "dur_fragment_main()", 42),
    ] {
        assert_eq!(
            vm::execute(&m, name, &[], 65536, 0).unwrap().outcome,
            vm::Outcome::Value(vm::Value::Int(value))
        );
        native.push_str(&format!("println!(\"{{}}\",{call});\n"));
        expected.push_str(&format!("{value}\n"));
    }
    native.push_str("}\n");
    let path = temp::reserve("typed-rust-arrays");
    let file = path.join("native.rs");
    fs::write(&file, native).unwrap();
    for overflow in ["yes", "no"] {
        let exe = path.join(format!("native-{overflow}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new("rustc")
            .arg("--edition=2024")
            .args(["-C", &format!("overflow-checks={overflow}")])
            .arg(&file)
            .arg("-o")
            .arg(&exe)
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
    }
    fs::remove_dir_all(path).unwrap();
}

#[test]
fn rust_fixed_arrays_refuse_escape_and_invalid_projections() {
    for body in [
        "let a:[i64;0]=[];0i64",
        "let a:[i64;65]=[42i64];0i64",
        "let a:[i64;01]=[42i64];0i64",
        "let a:[i64;2]=[42i64];a[0]",
        "let a:[i64;1]=[42i64,43i64];a[0]",
        "let a:[i64;2]=[42i64;2];a[0]",
        "let a:[i64;1]=[true];0i64",
        "let a:[bool;1]=[42i64];0i64",
        "let a:[i64;1]=[42i64];a[1]",
        "let a:[i64;1]=[42i64];a[-1]",
        "let a:[i64;1]=[42i64];a[true]",
        "let a:[i64;1]=[42i64];a[0+0]",
        "let a:[i64;1]=[42i64];a[0usize]",
        "let a:[i64;1]=[42i64];a[0..1]",
        "let a:[i64;1]=[42i64];a[0][0]",
        "let a:[i64;1]=[42i64];a",
        "let a:[i64;1]=[42i64];let b:[i64;1]=a;b[0]",
        "let mut a:[i64;1]=[42i64];a[0]",
        "let a:[i64;1]=[42i64];a[0]=0i64;a[0]",
        "let a:[i64;1]=[42i64];let a:[i64;1]=[0i64];a[0]",
        "let a:[i64;1]=[9223372036854775807i64+1i64];0i64",
        "let a:[i64;1]=[1i64/0i64];0i64",
        "let a:[i64;1]=[42i64];let i:i64=0i64;a[i]",
        "let a:[[i64;1];1]=[[42i64]];a[0][0]",
        "let a:[i64;1]=[a[0]];a[0]",
        "let a:[i64;1]=[42i64];if true {a[0]} else {let b:[i64;1]=[0i64];b[0]}",
    ] {
        let s = format!("fn main()->i64{{{body}}}");
        assert!(import_rust(&s).is_err(), "admitted unsupported array {s}");
    }
    for s in [
        "fn f(x:[i64;1])->i64{x[0]} fn main()->i64{0i64}",
        "fn f()->[i64;1]{[42i64]} fn main()->i64{0i64}",
        "fn f(x:i64)->i64{let a:[i64;1]=[x];a[0]+1i64} fn main()->i64{f(0i64)}",
        "fn f()->i64{42i64} fn main()->i64{let a:[i64;1]=[f()];a[0]+1i64}",
    ] {
        assert!(import_rust(s).is_err(), "admitted unsupported array {s}");
    }
}

#[test]
fn rust_linear_mutation_known_witness_vm_and_native() {
    use std::{fs, process::Command};
    let mut source = String::new();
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
    ]
    .into_iter()
    .enumerate()
    {
        let n = format!("f{i}");
        source.push_str(&format!(
            "fn {n}()->i64{{let mut x:i64={a}i64; x {op} {b}i64;x}}\n"
        ));
        cases.push((n, 42i64));
    }
    source.push_str(
        "fn prior()->i64{let mut x:i64=20i64;let old:i64=x;x+=1i64;x*=2i64;x=x-old;x+=old;x}\n",
    );
    cases.push(("prior".into(), 42));
    source.push_str("fn bits(x:i64)->i64 {let mut y:i64=x; y^=1i64; y|=2i64; y&=7i64; y}\n");
    source.push_str("fn boolmain()->i64{let mut b:bool=false;b=!b;let old:bool=b;b=false;if old&&!b{42i64}else{0i64}}\n");
    cases.push(("boolmain".into(), 42));
    source.push_str("fn main()->i64{let mut x:i64=bits(9i64);x=21i64;x*=2i64;x}\n");
    cases.push(("main".into(), 42));
    let dur = import_rust(&source).unwrap();
    assert!(dur.contains("mut int x"));
    for op in ["+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="] {
        assert!(dur.contains(op), "{op}");
    }
    let m = ir::lower(&dur).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
    let mut native = source.replace("fn main()->i64", "fn dur_fragment_main()->i64");
    native.push_str("\nfn main(){\n");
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
        native.push_str(&format!("println!(\"{{}}\",{name}());\n"));
        expected.push_str(&format!("{want}\n"));
    }
    for x in [i64::MIN, -42, -1, 0, 1, 42, i64::MAX] {
        let want = ((x ^ 1) | 2) & 7;
        assert_eq!(
            vm::execute(&m, "bits", &[vm::Value::Int(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Int(want))
        );
        native.push_str(&format!("println!(\"{{}}\",bits({x}i64));\n"));
        expected.push_str(&format!("{want}\n"));
    }
    native.push_str("}\n");
    let root = temp::reserve("typed-rust-mutation");
    let file = root.join("native.rs");
    fs::write(&file, native).unwrap();
    for overflow in ["yes", "no"] {
        let exe = root.join(format!("native-{overflow}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new("rustc")
            .arg("--edition=2024")
            .args(["-C", &format!("overflow-checks={overflow}")])
            .arg(&file)
            .arg("-o")
            .arg(&exe)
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
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn rust_linear_mutation_refuses_unknown_overflow_branch_and_aggregate() {
    for body in [
        "let mut x:i64=9223372036854775807i64;x+=1i64;x=42i64;x",
        "let mut x:i64=-9223372036854775808i64;x/=-1i64;x",
        "let mut x:i64=-9223372036854775808i64;x%=-1i64;x",
        "let mut x:i64=42i64;x/=0i64;x",
        "let mut x:i64=42i64;x%=0i64;x",
        "let mut x:i64=1i64;x<<=63i64;x",
        "let mut x:i64=0i64;x>>=64i64;x",
        "let mut x:i64=0i64;x<<=-1i64;x",
        "let mut x:i64=42i64;x=true;x",
        "let mut x:bool=true;x&=false;0i64",
        "let mut x:i64=42i64;x=1i64;let x:i64=0i64;x",
        "let x:i64=42i64;x+=1i64;x",
        "let mut x:i64=42i64; if true {x=0i64;x}else{x}",
        "let mut x:i64=42i64;let a:[i64;1]=[x];a[0]",
        "let mut a:[i64;1]=[42i64];a[0]=0i64;a[0]",
        "let mut x:i64=42i64;let y:&i64=&x;x",
        "let mut x:i64;x=42i64;x",
        "let mut x=42i64;x",
        "let mut x:bool=true;x=false&&true;0i64",
        "let mut x:i64=42i64;x=42i64;x+=9223372036854775807i64;x",
        "let mut x:i64=42i64;x=0i64;while true{x=42i64;}x",
    ] {
        let s = format!("fn main()->i64{{{body}}}");
        assert!(
            import_rust(&s).is_err(),
            "admitted unsupported mutation {s}"
        );
    }
    for s in [
        "fn f(mut x:i64)->i64{x=42i64;x} fn main()->i64{f(0i64)}",
        "fn f(a:i64)->i64{let mut x:i64=42i64;x=a;x+=1i64;x} fn main()->i64{f(0i64)}",
        "fn f(a:i64)->i64{let mut x:i64=42i64;x^=a;x+=1i64;x} fn main()->i64{f(0i64)}",
        "fn f()->i64{42i64} fn main()->i64{let mut x:i64=1i64;x=f();x*=0i64;x}",
    ] {
        assert!(import_rust(s).is_err(), "admitted unsupported mutation {s}");
    }
}
