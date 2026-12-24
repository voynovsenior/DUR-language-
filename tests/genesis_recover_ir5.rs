use durc::next::{
    genesis::{decode, lower},
    genesis_import_c::import_c,
    genesis_import_rust::import_rust,
    genesis_recover::recover,
    genesis_vm::{execute, Outcome},
};

#[test]
fn signed_divrem_import_and_recovery() {
    let c = "int64_t f(int64_t x,int64_t y){if(x<0){if(y<0){return x/y;}else{return x%y;}}else{return x/y%3*2+1;}} int64_t main(){return f(-9,2);}";
    let rust = "fn f(x:i64,y:i64)->i64 {if x<0i64{if y<0i64{x.checked_div(y).unwrap()}else{x.checked_rem(y).unwrap()}}else{x.checked_div(y).unwrap().checked_rem(3i64).unwrap().checked_mul(2i64).unwrap().checked_add(1i64).unwrap()}} fn main()->i64 {f(-9i64,2i64)}";
    let mut previous = None;
    for dur in [import_c(c).unwrap(), import_rust(rust).unwrap()] {
        let wire = lower(&dur).unwrap().encode();
        assert!(wire.starts_with("DURIR 5 "));
        let m = decode(&wire).unwrap();
        let recovered = recover(&m).unwrap();
        assert_eq!(recover(&lower(&recovered).unwrap()).unwrap(), recovered);
        if let Some(ref expected) = previous {
            assert_eq!(expected, &recovered);
        }
        previous = Some(recovered);
        for (x, y, want) in [
            (-9, -2, 4),
            (-9, 2, -1),
            (15, 2, 3),
            (15, -2, -1),
            (0, 1, 1),
        ] {
            assert_eq!(
                execute(&m, "f", &[x, y], 1000, 0).unwrap().outcome,
                Outcome::Value(want)
            );
        }
        for (x, y) in [(i64::MIN, -1), (-9, 0), (9, 0)] {
            assert!(matches!(
                execute(&m, "f", &[x, y], 1000, 0).unwrap().outcome,
                Outcome::Trap(_)
            ));
        }
    }
}

#[test]
fn c_defined_int32_and_i64_input_semantics() {
    for (expr, want) in [
        ("1/2", 0),
        ("17/5*2%4", 2),
        ("17%5/2", 1),
        ("(-9)%4", -1),
        ("(-2147483647-1)/2", -1073741824),
    ] {
        let m = lower(&import_c(&format!("int64_t main(){{return {expr};}}")).unwrap()).unwrap();
        assert_eq!(
            execute(&m, "main", &[], 1000, 0).unwrap().outcome,
            Outcome::Value(want)
        );
    }
    for expr in [
        "1/0",
        "1%0",
        "1/(2-2)",
        "(-2147483647-1)/-1",
        "(-2147483647-1)%-1",
        "2147483647/1+1",
    ] {
        assert!(
            import_c(&format!("int64_t main(){{return {expr};}}")).is_err(),
            "{expr}"
        );
    }
    for op in ["/=", "%="] {
        assert!(import_c(&format!("int64_t main(){{int64_t x=3;x{op}2;return x;}}")).is_err());
    }
}

#[test]
fn rust_unchecked_or_partial_methods_are_not_imported() {
    for expr in [
        "9i64/2i64",
        "9i64%2i64",
        "9i64.checked_div(2i64)",
        "9i64.checked_rem(2i64).unwrap_or(0i64)",
        "9i64.wrapping_div(2i64)",
        "9i64.rem_euclid(2i64)",
    ] {
        assert!(
            import_rust(&format!("fn main()->i64{{{expr}}}")).is_err(),
            "{expr}"
        );
    }
    for expr in [
        "9i64.checked_div(0i64).unwrap()",
        "9i64.checked_rem(0i64).unwrap()",
        "(-9223372036854775808i64).checked_rem(-1i64).unwrap()",
        "(-9223372036854775808i64).checked_div(-1i64).unwrap()",
    ] {
        let m = lower(&import_rust(&format!("fn main()->i64{{{expr}}}")).unwrap()).unwrap();
        assert!(matches!(
            execute(&m, "main", &[], 1000, 0).unwrap().outcome,
            Outcome::Trap(_)
        ));
    }
}
