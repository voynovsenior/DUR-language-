#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn vector_prefix_keeps_old_branches_and_never_resurfaces_dropped_values() {
    let source = r#"
        int main(){
            uint64 u=18446744073709551615;
            uint64 eight=8;
            uint64 twelve=12;
            Vec<uint64> root=vector_push(vector_push(vector_push(vector_new<uint64>(),u),eight),eight);
            match(vector_truncate(root,3)){Option::Some(x)=>{if(vector_len(x)!=3){return 1;}},Option::None=>{return 2;}}
            match(vector_truncate(root,0)){Option::Some(x)=>{if(vector_len(x)!=0){return 3;}},Option::None=>{return 4;}}
            match(vector_truncate(root,-1)){Option::Some(_)=>{return 5;},Option::None=>{}}
            match(vector_truncate(root,4)){Option::Some(_)=>{return 6;},Option::None=>{}}
            match(vector_truncate(root,1)){
                Option::Some(one)=>{
                    Vec<uint64> next=vector_push(one,twelve);
                    if(vector_len(root)!=3||vector_len(next)!=2){return 7;}
                    match(vector_get(one,1)){Option::Some(_)=>{return 8;},Option::None=>{}}
                    match(vector_get(next,0)){Option::Some(x)=>{if(x!=u){return 9;}},Option::None=>{return 10;}}
                    match(vector_get(next,1)){Option::Some(x)=>{if(x!=twelve){return 11;}},Option::None=>{return 12;}}
                    match(vector_get(root,1)){Option::Some(x)=>{if(x!=eight){return 13;}},Option::None=>{return 14;}}
                },
                Option::None=>{return 15;},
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
    let path = temp_dir::reserve("dur-vector-prefix");
    let file = path.join("main.dur");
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

    let mixed = "int main(){Vec<int> v=vector_new<int>();Option<Vec<int>> cut=vector_truncate(v,true);return 42;}";
    let error = durc::next::check(mixed).expect_err(mixed);
    assert!(
        error.contains("vector_truncate length: expected Int"),
        "{error}"
    );
    fs::remove_dir_all(path).unwrap();
}
