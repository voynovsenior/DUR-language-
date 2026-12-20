#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

#[test]
fn computed_array_heads_can_flow_through_option_match() {
    let source = r#"
        int arithmetic(int x){
            match(array_get([-(x+1), 0],0)){
                Option::Some(n)=>{return n;}, Option::None=>{return 0;}
            }
        }
        int predicate(int x,int index){
            match(array_get([x==2 && !(x<0)],index)){
                Option::Some(b)=>{if(b){return 44;}return 1;}, _=>{return -1;}
            }
        }
        int main(){return arithmetic(1)+predicate(2,0)+predicate(3,0)+predicate(2,1);}
    "#;
    durc::next::check(source).unwrap();
    let dir = temp_dir::reserve("dur-computed-sum-match");
    let file = dir.join("main.dur");
    std::fs::write(&file, source).unwrap();
    let (plan, ok) = durc::next::plan_native_json_file(&file);
    assert!(ok, "{plan}");
    for name in ["arithmetic", "predicate"] {
        assert!(
            plan.contains(&format!(r#""name":"{name}","lowering":"verified-ir""#)),
            "{plan}"
        );
    }
    let out = std::process::Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&file)
        .output()
        .unwrap();
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
    std::fs::remove_dir_all(dir).unwrap();
    let invalid = source.replace("if(b)", "if(b+1==2)");
    assert!(durc::next::check(&invalid)
        .unwrap_err()
        .contains("binary operator right operand"));
}
