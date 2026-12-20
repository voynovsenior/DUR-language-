#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn full_unsigned_decimal_conversion_is_canonical_and_recoverable() {
    let source = r#"
        int main(){
            uint64 limit=18446744073709551615;
            uint64 zero=0;
            if(!text_eq(uint64_to_decimal_text(limit),"18446744073709551615")){return 1;}
            if(!text_eq(uint64_to_decimal_text(zero),"0")){return 2;}
            match(try_decimal_text_to_uint64("18446744073709551615")){
                Option::Some(n)=>{if(n!=limit){return 3;}},
                Option::None=>{return 4;},
            }
            match(try_decimal_text_to_uint64("18446744073709551616")){
                Option::Some(_)=>{return 5;},Option::None=>{}
            }
            match(try_decimal_text_to_uint64("-0")){
                Option::Some(_)=>{return 6;},Option::None=>{}
            }
            match(try_decimal_text_to_uint64("0042")){
                Option::Some(_)=>{return 7;},Option::None=>{}
            }
            return 42;
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    assert!(durc::next::check_deterministic(source).is_err());
    let dir = temp_dir::reserve("dur-unsigned-decimal");
    let file = dir.join("main.dur");
    fs::write(&file, source).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&file)
        .output()
        .unwrap();
    assert!(
        result.status.success() && result.stderr.is_empty(),
        "{result:?}"
    );
    assert_eq!(String::from_utf8_lossy(&result.stdout).trim(), "42");

    let mixed = "int main(){string text=uint64_to_decimal_text(42);return 0;}";
    let error = durc::next::check(mixed).expect_err(mixed);
    assert!(error.contains("expected UInt"), "{error}");
    fs::remove_dir_all(dir).unwrap();
}
