#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn metadata_shares_read_authority_policy_and_failed_call_budget() {
    let work = temp_dir::reserve("dur-storage-length");
    let store = work.join("store");
    fs::create_dir(&store).unwrap();
    let data = [42u8; 42];
    fs::write(store.join("payload"), data).unwrap();
    fs::create_dir(store.join("directory")).unwrap();
    fs::File::create(store.join("too-large"))
        .unwrap()
        .set_len(1_048_577)
        .unwrap();

    let normal = work.join("normal.dur");
    let budget = work.join("budget.dur");
    fs::write(
        &normal,
        r#"
        int main(){
            match(storage_read_cap()){
                Option::Some(cap)=>{
                    IntResult got=storage_len_with(cap,"payload");
                    if(!int_result_ok(got)||int_result_or(got,0)!=42){return 1;}
                    if(int_result_code(storage_len_with(cap,"missing"))!=3){return 2;}
                    if(int_result_code(storage_len_with(cap,"bad key"))!=1){return 3;}
                    if(int_result_code(storage_len_with(cap,"directory"))!=2){return 4;}
                    if(int_result_code(storage_len_with(cap,"too-large"))!=5){return 5;}
                    return int_result_or(got,0);
                },
                Option::None=>{return 0;},
            }
        }
        "#,
    )
    .unwrap();
    fs::write(
        &budget,
        r#"
        int main(){
            match(storage_read_cap()){
                Option::Some(cap)=>{
                    for(int i in 0..255){
                        if(int_result_code(storage_len_with(cap,"missing"))!=3){return 1;}
                    }
                    BytesResult final=storage_read_with(cap,"payload");
                    if(!bytes_result_ok(final)){return 2;}
                    if(int_result_code(storage_len_with(cap,"payload"))!=5){return 3;}
                    return 42;
                },
                Option::None=>{return 0;},
            }
        }
        "#,
    )
    .unwrap();

    let suffix = std::env::consts::EXE_SUFFIX;
    let a = work.join(format!("inspect{suffix}"));
    let b = work.join(format!("quota{suffix}"));
    let built = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("build-batch")
        .args([&normal, &a, &budget, &b])
        .env("CARGO_NET_OFFLINE", "true")
        .output()
        .unwrap();
    assert!(built.status.success(), "{built:?}");
    for executable in [a, b] {
        let out = Command::new(executable)
            .env("DUR_STORAGE_ROOT", &store)
            .output()
            .unwrap();
        assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
        assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");
    }

    let pure = "pure IntResult read_meta(StorageReadCap cap){return storage_len_with(cap,\"payload\");}int main(){return 42;}";
    let denied = durc::next::check(pure).expect_err(pure);
    assert!(
        denied.contains("storage metadata (storage_len_with)"),
        "{denied}"
    );
    assert_eq!(fs::read(store.join("payload")).unwrap(), data);
    fs::remove_dir_all(work).unwrap();
}
