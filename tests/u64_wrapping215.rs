#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fmt::Write as _;
use std::fs;
use std::process::Command;

const HELPERS: &str = r#"
    pure uint64 add_word(uint64 a,uint64 b){return u64_wrapping_add(a,b);}
    pure uint64 sub_word(uint64 a,uint64 b){return u64_wrapping_sub(a,b);}
    pure uint64 mul_word(uint64 a,uint64 b){return u64_wrapping_mul(a,b);}
    uint64 ast_add(uint64 a,uint64 b){
        if(text_eq("ordinary","ordinary")){return u64_wrapping_add(a,b);} return a;
    }
    uint64 ast_sub(uint64 a,uint64 b){
        if(text_eq("ordinary","ordinary")){return u64_wrapping_sub(a,b);} return a;
    }
    uint64 ast_mul(uint64 a,uint64 b){
        if(text_eq("ordinary","ordinary")){return u64_wrapping_mul(a,b);} return a;
    }
    bool check_pair(uint64 a,uint64 b,uint64 sum,uint64 difference,uint64 product){
        return add_word(a,b)==sum && sub_word(a,b)==difference && mul_word(a,b)==product
            && ast_add(a,b)==sum && ast_sub(a,b)==difference && ast_mul(a,b)==product;
    }
"#;

#[test]
fn explicit_unsigned_wrapping_agrees_across_verified_and_checked_ast_renderers() {
    let edge = [0, 1, 2, 63, 64, 65535, 1 << 32, (1 << 63) - 1, 1 << 63, u64::MAX - 1, u64::MAX];
    let mut pairs: Vec<_> = edge.iter().flat_map(|&x| edge.iter().map(move |&y| (x,y))).collect();
    let mut state = 0x72bd_ddfb_5c27_fa18_u64;
    let mut next = || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        state
    };
    pairs.extend((0..24).map(|_| (next(), next())));
    let mut source = HELPERS.to_owned();
    for (number, chunk) in pairs.chunks(12).enumerate() {
        writeln!(source, "bool run_{number}(){{").unwrap();
        for &(x,y) in chunk {
            let (a,b) = (u128::from(x),u128::from(y));
            let (sum, diff, product) = ((a + b) as u64, ((1_u128 << 64) + a - b) as u64, (a * b) as u64);
            writeln!(source, "{{const uint64 a={x};const uint64 b={y};const uint64 s={sum};const uint64 d={diff};const uint64 p={product};if(!check_pair(a,b,s,d,p)){{return false;}}}}").unwrap();
        }
        source.push_str("return true;}\n");
    }
    source.push_str("int main(){\n");
    for i in 0..pairs.len().div_ceil(12) {
        writeln!(source, "if(!run_{i}()){{return -{};}}", i+1).unwrap();
    }
    source.push_str("return 42;}\n");

    let root = temp_dir::reserve("dur-unsigned-wrap");
    let file = root.join("main.dur");
    fs::write(&file, source).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let plan = Command::new(cli).args(["plan-native-json"]).arg(&file).env("PATH", &root).output().unwrap();
    assert!(plan.status.success() && plan.stderr.is_empty(), "{plan:?}");
    let plan = String::from_utf8(plan.stdout).unwrap();
    for (name, lowering) in [("add_word", "verified-ir"), ("sub_word", "verified-ir"),
        ("mul_word", "verified-ir"), ("ast_add", "checked-ast"), ("ast_sub", "checked-ast"),
        ("ast_mul", "checked-ast")] {
        assert!(plan.contains(&format!(r#""name":"{name}","lowering":"{lowering}""#)), "{plan}");
    }
    for profile in ["debug", "speed"] {
        let run = Command::new(cli).args(["run", "--profile", profile]).arg(&file).output().unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{profile}: {run:?}");
        assert_eq!(run.stdout, b"42\n", "{profile}: {run:?}");
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn unsigned_wrapping_uses_exact_operands_and_does_not_extend_deterministic_admission() {
    let root = temp_dir::reserve("dur-unsigned-wrap-rejections");
    let file = root.join("main.dur");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (case, expected) in [
        ("uint64 y=1; uint64 x=u64_wrapping_add(42,y);", "expected UInt, found Int"),
        ("uint64 x=1; int y=wrapping_add(x,1);", "expected Int, found UInt"),
        ("uint64 x=1; uint64 y=u64_wrapping_mul(x);", "expected 2, found 1"),
        ("uint64 x=1; int y=u64_wrapping_sub(x,x);", "initializer y: expected Int, found UInt")
    ] {
        fs::write(&file, format!("int main(){{{case}return 0;}}")).unwrap();
        let checked = Command::new(cli).arg("check-json").arg(&file).env("PATH", &root).output().unwrap();
        let report = String::from_utf8(checked.stdout).unwrap();
        assert_eq!(checked.status.code(), Some(1), "{report}");
        assert!(checked.stderr.is_empty() && report.contains(expected), "{report}");
    }
    fs::write(&file, "uint64 add(uint64 a,uint64 b){return u64_wrapping_add(a,b);}int main(){return 42;}").unwrap();
    let ordinary = Command::new(cli).arg("check-json").arg(&file).env("PATH", &root).output().unwrap();
    assert!(ordinary.status.success() && ordinary.stderr.is_empty(), "{ordinary:?}");
    let profile = Command::new(cli).arg("check-deterministic-json").arg(&file).env("PATH", &root).output().unwrap();
    assert_eq!(profile.status.code(), Some(1), "{profile:?}");
    assert!(String::from_utf8(profile.stdout).unwrap().contains("\"stage\":\"profile\""));
    assert!(profile.stderr.is_empty());
    fs::remove_dir_all(root).unwrap();
}
