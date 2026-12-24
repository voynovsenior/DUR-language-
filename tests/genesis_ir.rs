use durc::next::genesis::{decode, lower, Op};

#[test]
fn actual_frontend_to_wire_roundtrip_and_utf8_mapping() {
    let source =
        "// снег\npure int square(int x) { return x * x; }\nint main() { return -(2 - 3) + 1; }";
    let ir = lower(source).unwrap();
    let square = &ir.functions[1];
    let span = square.span;
    assert_eq!(&source[span.0 as usize..span.1 as usize], "x * x");
    assert_eq!(square.params, ["x"]);
    assert_eq!(square.ops, [Op::Arg(0), Op::Arg(0), Op::Mul]);
    assert_eq!(ir.functions[0].name, "main");
    assert_eq!(
        ir.functions[0].ops,
        [
            Op::Const(2),
            Op::Const(3),
            Op::Sub,
            Op::Neg,
            Op::Const(1),
            Op::Add
        ]
    );
    assert_eq!(decode(&ir.encode()).unwrap(), ir);
    assert_eq!(lower(source).unwrap().encode(), ir.encode());
}

#[test]
fn native_syntax_and_profile_fail_closed_for_whole_file() {
    for s in [
        "int main() { return true; }",
        "int main() { return absent; }",
        "int main() { return 12 / 3; }",
        "int main() { mut int val = 0; return val; }",
        "int main() { return 0; } int spill(int p) { return p % 2; }",
        "bool helper(bool b) { return b; } int main() { return 0; }",
        "int echo(int x) { return echo(x); } int main() { return 0; }",
        "struct S { int field; } int main() { return 0; }",
        "int not_main() { return 0; }",
    ] {
        assert!(lower(s).is_err(), "unexpected acceptance: {s}");
    }
}

#[test]
fn malformed_wire_rejected_without_panics() {
    let h = "DURIR 1 i64-checked\n";
    for b in [
        "",
        "fn main 0 1\nend\n",
        "fn main 0 1\nconst 0\nend",
        "fn main 0 1\nconst +0\nend\n",
        "fn main 0 1\nconst -0\nend\n",
        "fn main 0 1\nconst 00\nend\n",
        "fn main  0 1\nconst 1\nend\n",
        "fn main 0 1\nconst 0\nmul\nend\n",
        "fn main 0 1\nneg\nend\n",
        "fn main 0 1\nconst 0\nconst 1\nend\n",
        "fn main 0 1\narg 0\nend\n",
        "fn main 0 1 x\nconst 1\nend\n",
        "fn main 0 1\nconst 9223372036854775808\nend\n",
        "fn main 0 1\ndiv\nend\n",
        "fn main 1 1\nconst 0\nend\n",
        "fn main 1 65537\nconst 0\nend\n",
        "fn main 0 1\nconst 1\nend\nfn main 0 1\nconst 0\nend\n",
        "fn main 0 1\nconst 1\nend\nfn a 0 1\nconst 0\nend\n",
        "fn h 0 1 x x\narg 0\nend\nfn main 1 2\nconst 0\nend\n",
        "fn main 0 1\nconst 0\nend\n\n",
        "fn main 0 1\nconst 0\nend\r\n",
    ] {
        assert!(decode(&format!("{h}{b}")).is_err(), "{b:?}");
    }
    for bad in ["DURIR 2 i64-checked", "DUŘIR 1 i64-checked"] {
        assert!(decode(&format!("{bad}\nfn main 0 1\nconst 0\nend\n")).is_err());
    }
    assert!(decode(&" ".repeat(262145)).is_err());
}

#[test]
fn canonical_limits_and_explicit_signed_edges() {
    let m =
        decode("DURIR 1 i64-checked\nfn main 0 1\nconst -9223372036854775808\nneg\nend\n").unwrap();
    assert_eq!(m.functions[0].ops, [Op::Const(i64::MIN), Op::Neg]);
    let valid = lower("int main() { return 9223372036854775807; }").unwrap();
    assert_eq!(valid.functions[0].ops, [Op::Const(i64::MAX)]);
    assert!(decode(
        &("DURIR 1 i64-checked\nfn main 0 1\nconst 0\n".to_owned()
            + &"neg\n".repeat(4096)
            + "end\n")
    )
    .is_err());
}

#[test]
fn single_byte_wire_mutations_are_rejected_or_canonically_valid() {
    // Includes header, function boundary, name, number, opcode and line delimiters.
    let wire = lower("pure int s(int n) { return n * n; } int main() { return -4; }")
        .unwrap()
        .encode()
        .into_bytes();
    let mut admitted = 0;
    let mut rejected = 0;
    let mut candidate = wire.clone();
    for i in 0..wire.len() {
        for byte in [
            0u8, b' ', b'\n', b'\r', b'-', b'+', b'0', b'1', b'a', b'f', b'm', 127,
        ] {
            if byte == wire[i] {
                continue;
            }
            candidate[i] = byte;
            let text = std::str::from_utf8(&candidate).unwrap();
            match decode(text) {
                Ok(m) => {
                    assert_eq!(m.encode(), text);
                    assert!(m.validate().is_ok());
                    admitted += 1;
                }
                Err(_) => rejected += 1,
            }
        }
        candidate[i] = wire[i];
    }
    assert!(rejected > 500 && admitted > 0);
}

#[test]
fn phase2_real_frontend_call_and_immutable_bindings() {
    let source = "int square(int x){return x*x;} int main(){int a=7;return square(a);}";
    let module = lower(source).unwrap();
    assert_eq!(
        module.functions[0].ops,
        [Op::Const(7), Op::Bind(0), Op::Local(0), Op::Call(1)]
    );
    assert!(module.encode().starts_with("DURIR 2 i64-checked\n"));
    assert_eq!(decode(&module.encode()).unwrap(), module);
    assert!(lower("int main(){return 0;}")
        .unwrap()
        .encode()
        .starts_with("DURIR 1 i64-checked\n"));
    let m = lower("int main(){int a=8;int b=a+1;return b;}").unwrap();
    assert_eq!(
        m.functions[0].ops,
        [
            Op::Const(8),
            Op::Bind(0),
            Op::Local(0),
            Op::Const(1),
            Op::Add,
            Op::Bind(1),
            Op::Local(1)
        ]
    );
}

#[test]
fn phase2_wire_admission_rejects_bad_stack_calls_and_bindings() {
    let header = "DURIR 2 i64-checked\n";
    for body in [
        "fn main 0 1\nlocal 0\nend\n",
        "fn main 0 1\nconst 0\nbind 1\nlocal 1\nend\n",
        "fn main 0 1\nconst 0\nbind 0\nconst 1\nbind 0\nlocal 0\nend\n",
        "fn main 0 1\nconst 0\nconst 1\nbind 0\nend\n",
        "fn main 0 1\ncall 99\nend\n",
        "fn main 0 1\ncall 0\nend\n",
        "fn helper 0 1 x\narg 0\nend\nfn main 0 1\ncall 0\nend\n",
        "fn helper 0 1\ncall 0\nend\nfn main 0 1\nconst 0\nend\n",
        "fn a 0 1\ncall 1\nend\nfn b 0 1\ncall 0\nend\nfn main 0 1\nconst 0\nend\n",
    ] {
        assert!(decode(&format!("{header}{body}")).is_err(), "{body}");
    }
    let wire = format!("{header}fn main 0 1\nconst 7\nbind 0\nlocal 0\nend\n");
    assert!(decode(&wire).is_ok());
    assert!(decode(&wire.replace("DURIR 2", "DURIR 1")).is_err());
    assert!(decode(&wire.replace("bind 0", "bind 00")).is_err());
}

#[test]
fn phase2_call_budget_and_depth_reject_explosion() {
    for repeat in [1, 2] {
        let n = if repeat == 1 { 33 } else { 17 };
        let mut wire = String::from("DURIR 2 i64-checked\nfn a00 0 1\nconst 1\nend\n");
        for i in 1..n {
            wire.push_str(&format!("fn a{i:02} 0 1\ncall {}\n", i - 1));
            if repeat == 2 {
                wire.push_str(&format!("call {}\nadd\n", i - 1));
            }
            wire.push_str("end\n");
        }
        wire.push_str("fn main 0 1\nconst 0\nend\n");
        assert!(decode(&wire).is_err());
    }
}

#[test]
fn phase3_terminal_if_real_frontend_and_lazy_arms() {
    let source = "int main(){int a=1; if(a<0){return 9223372036854775807+1;}else{return a;}}";
    let m = lower(source).unwrap();
    assert!(m.encode().starts_with("DURIR 3 i64-checked\n"));
    assert_eq!(
        m.functions[0].ops,
        [
            Op::Const(1),
            Op::Bind(0),
            Op::Local(0),
            Op::Const(0),
            Op::Lt,
            Op::BranchFalse(10),
            Op::Const(i64::MAX),
            Op::Const(1),
            Op::Add,
            Op::Ret,
            Op::Local(0),
            Op::Ret,
        ]
    );
    assert_eq!(decode(&m.encode()).unwrap(), m);
    assert!(decode(&m.encode().replace("DURIR 3", "DURIR 2")).is_err());
    for pred in ["==", "!=", "<", "<=", ">", ">="] {
        assert!(lower(&format!(
            "int main(){{if(1{pred}2){{return 4;}}else{{return 5;}}}}"
        ))
        .is_ok());
    }
}

#[test]
fn phase3_rejects_bad_sources_and_terminal_shape() {
    for s in [
        "int main(){if(true){return 1;}else{return 2;}}",
        "int main(){if(1<2){return 1;}return 2;}",
        "int main(){if(1<2){int a=1;return a;}else{return 2;}}",
        "int main(){if(1<2){if(2<3){return 1;}else{return 2;}}else{return 3;}}",
        "int main(){if(1<2&&3<4){return 1;}else{return 2;}}",
    ] {
        assert!(lower(s).is_err(), "{s}");
    }
    let h = "DURIR 3 i64-checked\nfn main 0 1\n";
    for body in [
        "const 1\nconst 2\nlt\nbrfalse 0\nconst 1\nret\nconst 2\nret\n",
        "const 1\nconst 2\nlt\nbrfalse 999\nconst 1\nret\nconst 2\nret\n",
        "const 1\nconst 2\nlt\nbrfalse 7\nconst 1\nret\nconst 2\nret\n",
        "const 1\nconst 2\nlt\nbrfalse 5\nret\nconst 2\nret\n",
        "const 1\nconst 2\nbrfalse 5\nconst 1\nret\nconst 2\nret\n",
        "const 1\nconst 2\nlt\nconst 1\nret\n",
        "const 1\nconst 2\nlt\nbrfalse 8\nconst 1\nbind 0\nlocal 0\nret\nconst 2\nret\n",
        "const 1\nconst 1\nconst 2\nlt\nbrfalse 7\nconst 1\nret\nconst 2\nret\n",
        "const 1\nconst 2\nlt\nbrfalse 6\nconst 1\nret\nconst 2\nret\nconst 4\n",
    ] {
        assert!(decode(&format!("{h}{body}end\n")).is_err(), "{body}");
    }
    assert!(decode(&format!(
        "{h}const 1\nconst 2\nlt\nbrfalse 6\nconst 1\nret\nconst 2\nret\nend\n"
    ))
    .is_ok());
    assert!(decode(&format!("{h}const 1\nend\n")).is_err());
}
