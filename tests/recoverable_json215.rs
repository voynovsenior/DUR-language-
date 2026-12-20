#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn recoverable_json_distinguishes_valid_document_data_and_invalid_input() {
    let source = r#"
        int main(){
            match(try_json_decode("{\"a\":1,\"\\u0061\":2}")){
                Option::Some(_)=>{return 1;},Option::None=>{}
            }
            match(try_json_decode("null")){
                Option::Some(value)=>{
                    match(try_json_get_int(value,"n")){Option::Some(_)=>{return 2;},Option::None=>{}}
                },
                Option::None=>{return 3;}
            }
            match(try_json_decode("{\"int\":42,\"txt\":\"é\",\"dec\":42.0,\"big\":9223372036854775808}")){
                Option::None=>{return 4;},
                Option::Some(object)=>{
                    match(try_json_get_int(object,"dec")){Option::Some(_)=>{return 5;},Option::None=>{}}
                    match(try_json_get_int(object,"big")){Option::Some(_)=>{return 6;},Option::None=>{}}
                    match(try_json_get_int(object,"missing")){Option::Some(_)=>{return 7;},Option::None=>{}}
                    match(try_json_get_text(object,"int")){Option::Some(_)=>{return 8;},Option::None=>{}}
                    match(try_json_get_text(object,"txt")){
                        Option::None=>{return 9;},
                        Option::Some(text)=>{if(text_scalar_count(text)!=2){return 10;}}
                    }
                    match(try_json_get_int(object,"int")){
                        Option::None=>{return 11;},Option::Some(n)=>{return n;}
                    }
                }
            }
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    assert!(durc::next::check_deterministic(source).is_err());
    let folder = temp_dir::reserve("dur215-recoverable-json");
    let file = folder.join("main.dur");
    fs::write(&file, source).unwrap();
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

    fs::remove_dir_all(folder).unwrap();
}
