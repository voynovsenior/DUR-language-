#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::process::Command;

#[test]
fn bounded_int_map_preserves_branches_and_checks_key_types() {
    let source = r#"
        int main(){
            IntMap empty=int_map_new();
            IntMap first=int_map_set(empty,-9223372036854775808,40);
            IntMap second=int_map_set(first,9223372036854775807,2);
            IntMap branch=int_map_set(first,-9223372036854775808,0);
            IntMap removed=int_map_remove(second,9223372036854775807);
            if(int_map_len(empty)!=0||int_map_len(first)!=1||int_map_len(second)!=2
                ||int_map_len(removed)!=1||int_map_len(branch)!=1){return 0;}
            mut int left=0;
            match(int_map_get(second,-9223372036854775808)){
                Option::Some(n)=>{left=n;},Option::None=>{return 0;}
            }
            match(int_map_get(removed,9223372036854775807)){
                Option::Some(_)=>{return 0;},Option::None=>{}
            }
            match(int_map_get(second,9223372036854775807)){
                Option::Some(n)=>{return left+n;},Option::None=>{return 0;}
            }
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check_deterministic(source).is_err());
    let bad = "int main(){IntMap a=int_map_new();IntMap b=int_map_set(a,true,42);return int_map_len(b);}";
    let error = check(bad).unwrap_err();
    assert!(error.contains("type mismatch"), "{error}");
    let dir = temp_dir::reserve("dur-int-map");
    let main = dir.join("main.dur");
    fs::write(&main,source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(result.stderr.is_empty(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");
}
