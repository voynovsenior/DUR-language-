use durc::next::genesis::{decode, lower, Module, Op};
use durc::next::genesis_recover::recover;

fn assert_roundtrip(source: &str) -> String {
    let old = lower(source).unwrap();
    let result = recover(&old).unwrap();
    let new = lower(&result).unwrap();
    assert_eq!(old.functions.len(), new.functions.len());
    for (a, b) in old.functions.iter().zip(new.functions.iter()) {
        assert_eq!(a.name, b.name);
        assert_eq!(a.params, b.params);
        assert_eq!(a.ops, b.ops);
    }
    assert_eq!(recover(&new).unwrap(), result);
    result
}

#[test]
fn recover_all_profiles_and_deterministic_source() {
    for s in [
        "int main() {return -(2+3)*4;}",
        "int main(){return -9223372036854775808;}",
        "int main(){return -(-9223372036854775808);}",
        "pure int square(int x){return x*x;} int main(){int a=7;return square(a);}",
        "int f(int x,int y){return x-y;} int main(){return f(1+2,3*4);}",
        "int main(){int a=4; int b=a+1;return b;}",
        "int main(){int a=9223372036854775807+1;return 0;}",
        "int main(){if(1<2){return 1;}else{return 9223372036854775807+1;}}",
        "int f(int a){if(a>=0){return a;}else{return -a;}} int main(){return f(-5);}",
    ] {
        assert_roundtrip(s);
    }
}

#[test]
fn names_and_unused_traps_are_not_optimized_away() {
    let output = assert_roundtrip("int h(int genesis_local_0) {int original=9223372036854775807+1;return genesis_local_0;} int main(){return h(3);}");
    assert!(output.contains("int h(int genesis_local_0)"));
    assert!(output.contains("int genesis_local_1 = (9223372036854775807 + 1);"));
    assert!(!output.contains("original"));
    let branch =
        assert_roundtrip("int main(){if(0==0){return 0;}else{return 9223372036854775807+1;}}");
    assert!(branch.contains("} else {"));
}

#[test]
fn malformed_or_unrepresentable_programs_fail_closed() {
    let mut m = lower("int main(){return 1;}").unwrap();
    m.functions[0].ops = vec![Op::Arg(0)];
    assert!(recover(&m).is_err());
    assert!(recover(&Module { functions: vec![] }).is_err());
    let m = decode("DURIR 1 i64-checked\nfn main 0 1\nconst -7\nend\n").unwrap();
    assert!(recover(&m).is_err());
    let deep = format!(
        "DURIR 1 i64-checked\nfn main 0 1\nconst 0\n{}end\n",
        "neg\n".repeat(90)
    );
    let m = decode(&deep).unwrap();
    assert!(recover(&m).is_err());
}
