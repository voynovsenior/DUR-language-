use durc::next::genesis::{decode, lower};
use durc::next::genesis_import_c::import_c;
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

fn run(c: &str, function: &str, args: &[i64]) -> Outcome {
    let source = import_c(c).unwrap();
    let m = lower(&source).unwrap();
    assert!(m.encode().starts_with("DURIR 6 "));
    assert_eq!(decode(&m.encode()).unwrap(), m);
    execute(&m, function, args, 10000, 0).unwrap().outcome
}

#[test]
fn signed_bitwise_word_boundaries() {
    let c = "#include <stdint.h>\nint64_t bit_and(int64_t x,int64_t y){return x&y;} int64_t bit_or(int64_t x,int64_t y){return x|y;} int64_t bit_xor(int64_t x,int64_t y){return x^y;} int64_t bit_not(int64_t x){return ~x;} int64_t main(void){return bit_and(3,4);}";
    let source = import_c(c).unwrap();
    assert_eq!(import_c(c).unwrap(), source);
    let m = lower(&source).unwrap();
    assert!(m.encode().starts_with("DURIR 6 "));
    for a in [
        i64::MIN,
        i64::MIN + 1,
        -0x5555_5555_5555_5555,
        -257,
        -1,
        0,
        1,
        255,
        256,
        0x5555_5555_5555_5555,
        i64::MAX,
    ] {
        assert_eq!(
            execute(&m, "bit_not", &[a], 100, 0).unwrap().outcome,
            Outcome::Value(!a)
        );
        for b in [i64::MIN, -3, -1, 0, 1, 2, 255, i64::MAX] {
            for (name, expected) in [("bit_and", a & b), ("bit_or", a | b), ("bit_xor", a ^ b)] {
                assert_eq!(
                    execute(&m, name, &[a, b], 100, 0).unwrap().outcome,
                    Outcome::Value(expected)
                );
            }
        }
    }
}

#[test]
fn c_precedence_parentheses_and_comparison_isolation() {
    for (expr, expected) in [
        ("1|2^3&4", 3), // 1 | (2 ^ (3 & 4))
        ("1^3&1", 0),   // 1 ^ (3 & 1)
        ("7&3+1", 4),   // 7 & (3 + 1)
        ("1|2+3*4", 15),
        ("~1*2", -4),
        ("~(1*2)", -3),
        ("~ ~ 9", 9),
        ("(8|1)-3", 6),
        ("7^3^1", 5),
    ] {
        let c = format!("int64_t main(){{return {expr};}}");
        assert_eq!(run(&c, "main", &[]), Outcome::Value(expected), "{expr}");
    }
    let c="int64_t f(int64_t x){if((x&1)==0){return ~x;}else{return x^1;}} int64_t main(){return f(3);}";
    assert_eq!(run(c, "main", &[]), Outcome::Value(2));
    assert_eq!(run(c, "f", &[i64::MIN]), Outcome::Value(i64::MAX));
    // C parses the equality before '&'. An arbitrary comparison-as-int
    // conversion isn't supported by DUR Genesis, so do not reinterpret it.
    assert!(import_c("int64_t main(){if(1&1==0){return 1;}else{return 2;}}").is_err());
    assert!(import_c("int64_t main(){return 2|(0<1);}").is_err());
}

#[test]
fn int32_constant_width_and_widening_are_preserved() {
    for (expr, expected) in [
        ("~2147483647", -2147483648),
        ("~2147483648", -2147483649),
        ("-1 & 2147483648", 2147483648),
        ("~0 | 3000000000", -1),
        ("(~2147483647)/2147483648", -1),
        ("(2147483647|0)+2147483648", 4294967295),
        ("(~2147483647)%3000000000", -2147483648),
    ] {
        assert_eq!(
            run(&format!("int64_t main(){{return {expr};}}"), "main", &[]),
            Outcome::Value(expected),
            "{expr}"
        );
    }
    for expr in [
        "-(~2147483647)",
        "(2147483647|0)+1",
        "((~2147483647)^0)-1",
        "(1&1)/0",
        "(~2147483647)/-1",
        "(~2147483647)%-1",
        "2147483648+((2147483647&-1)+1)",
        "~(2147483647+1)",
    ] {
        let c = format!("int64_t main(){{return {expr};}}");
        assert!(import_c(&c).is_err(), "{expr}");
    }
    let c = "int64_t f(int64_t x){return (~x)+1;} int64_t main(){return f(4);}";
    let Outcome::Trap(t) = run(c, "f", &[i64::MIN]) else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::Overflow);
}

#[test]
fn unsupported_c_syntax_remains_rejected() {
    for s in [
        "int64_t main(){int64_t a=1;a&=3;return a;}",
        "int64_t main(){int64_t a=1;a|=3;return a;}",
        "int64_t main(){int64_t a=1;a^=3;return a;}",
        "int64_t main(){return 1<<2;}",
        "int64_t main(){return 1>>2;}",
        "int64_t main(){return 1||2;}",
        "int64_t main(){return 1&&2;}",
        "int64_t main(){int64_t a=1;return &a;}",
        "int64_t main(){return ~~1U;}",
        "int64_t main(){return ~0x7f;}",
        "int64_t main(){return 1&;}",
        "int64_t main(){return ~(1==1);}",
    ] {
        assert!(import_c(s).is_err(), "{s:?}");
    }
}
