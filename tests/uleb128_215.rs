#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn language_uleb128_keeps_full_uint64_and_rejects_noncanonical_data() {
    let text = r#"
        int main(){
            uint64 limit=18446744073709551615;
            uint64 small=624485;
            if(!text_eq(bytes_to_hex(u64_to_uleb128(small)),"e58e26")){return 1;}
            if(!text_eq(bytes_to_hex(u64_to_uleb128(limit)),"ffffffffffffffffff01")){return 2;}
            match(try_u64_from_uleb128(u64_to_uleb128(limit))){
                Option::Some(n)=>{if(n!=limit){return 3;}},
                Option::None=>{return 4;},
            }
            match(try_u64_from_uleb128(bytes_from_hex("8000"))){
                Option::Some(_)=>{return 5;},Option::None=>{}
            }
            match(try_u64_from_uleb128(bytes_from_hex("0001"))){
                Option::Some(_)=>{return 6;},Option::None=>{}
            }
            match(try_u64_from_uleb128(bytes_from_hex("ffffffffffffffffff02"))){
                Option::Some(_)=>{return 7;},Option::None=>{}
            }
            return 42;
        }
    "#;
    assert!(
        durc::next::check(text).is_ok(),
        "{:?}",
        durc::next::check(text)
    );
    assert!(durc::next::check_deterministic(text).is_err());
    let dir = temp_dir::reserve("dur-uleb128-canonical");
    let file = dir.join("main.dur");
    fs::write(&file, text).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&file)
        .env("CARGO_NET_OFFLINE", "true")
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    assert_eq!(String::from_utf8_lossy(&output.stdout).trim(), "42");

    let implicit = "int main(){Bytes b=u64_to_uleb128(42);return 0;}";
    let error = durc::next::check(implicit).expect_err(implicit);
    assert!(
        error.contains("u64_to_uleb128 argument 1: expected UInt"),
        "{error}"
    );
    fs::remove_dir_all(dir).unwrap();
}
