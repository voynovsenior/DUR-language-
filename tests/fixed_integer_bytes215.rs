#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn hosted_codecs_preserve_exact_width_byte_order_and_error_contracts() {
    let source = r#"
        int main(){
            uint64 u=18364758544493064720;
            uint64 max=18446744073709551615;
            int signed_min=-9223372036854775808;
            Bytes little=u64_to_le(u);
            Bytes big=u64_to_be(u);
            if(!text_eq(bytes_to_hex(little), "1032547698badcfe")){return 1;}
            if(!text_eq(bytes_to_hex(big), "fedcba9876543210")){return 2;}
            if(!text_eq(bytes_to_hex(i64_to_le(signed_min)), "0000000000000080")){return 3;}
            if(!text_eq(bytes_to_hex(i64_to_be(signed_min)), "8000000000000000")){return 4;}
            if(i64_from_le(i64_to_le(signed_min))!=signed_min){return 5;}
            if(int_result_or(try_i64_from_le(i64_to_le(-1)), 0)!=-1){return 6;}
            match(try_u64_from_le(little)){Option::Some(x)=>{if(x!=u){return 7;}},Option::None=>{return 8;}}
            match(try_u64_from_be(big)){Option::Some(x)=>{if(x!=u){return 9;}},Option::None=>{return 10;}}
            match(try_u64_from_be(u64_to_be(max))){Option::Some(x)=>{if(x!=max){return 11;}},Option::None=>{return 12;}}
            Bytes short=bytes_from_hex("00010203040506");
            Bytes long=bytes_from_hex("000102030405060708");
            if(int_result_code(try_i64_from_le(short))!=1||int_result_code(try_i64_from_be(long))!=1){return 13;}
            match(try_u64_from_le(short)){Option::Some(_)=>{return 14;},Option::None=>{}}
            match(try_u64_from_be(long)){Option::Some(_)=>{return 15;},Option::None=>{}}
            return 42;
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    assert!(durc::next::check_deterministic(source).is_err());
    let root = temp_dir::reserve("dur-fixed-integer-bytes");
    let file = root.join("main.dur");
    fs::write(&file, source).unwrap();
    let invalid = root.join("invalid-width.dur");
    fs::write(
        &invalid,
        "int main(){return i64_from_le(bytes_from_hex(\"0102\"));}",
    )
    .unwrap();
    let suffix = std::env::consts::EXE_SUFFIX;
    let positive = root.join(format!("valid{suffix}"));
    let negative = root.join(format!("negative{suffix}"));
    let built = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("build-batch")
        .args([&file, &positive, &invalid, &negative])
        .env("CARGO_NET_OFFLINE", "true")
        .output()
        .unwrap();
    assert!(built.status.success(), "{built:?}");
    let out = Command::new(&positive).output().unwrap();
    assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");

    let trap = Command::new(&negative).output().unwrap();
    assert_eq!(trap.status.code(), Some(1), "{trap:?}");
    assert!(trap.stdout.is_empty(), "{trap:?}");
    assert_eq!(
        String::from_utf8_lossy(&trap.stderr).lines().next(),
        Some("DUR runtime error: i64_from_le requires exactly 8 bytes")
    );
    fs::remove_dir_all(root).unwrap();
}
