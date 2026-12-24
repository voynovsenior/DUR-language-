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
        "int main() { int val = 0; return val; }",
        "int main() { return 0; } int spill(int p) { return p % 2; }",
        "bool helper(bool b) { return b; } int main() { return 0; }",
        "int echo(int x) { return x; } int main() { return echo(2); }",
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
