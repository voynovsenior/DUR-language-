#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

#[test]
fn propagated_scalar_in_array_match_preserves_success_and_early_exit() {
    let source = r#"
        Option<int> opt(Option<int> v, int index, int divisor) {
            match(array_get([v?, 8/divisor],index)){
                Option::Some(n)=>{return Option<int>::Some(n);},
                _=>{return Option<int>::Some(-101);}
            }
        }
        Result<int,int> res(Result<bool,int> v, int divisor) {
            match(array_get([v?, 8/divisor==2],0)){
                Option::Some(b)=>{if(b){return Result<int,int>::Ok(2);}return Result<int,int>::Ok(-8);},
                _=>{return Result<int,int>::Err(-99);}
            }
        }
        int main(){
            match(opt(Option<int>::None,0,0)){Option::Some(x)=>{return -1;},_=>{}}
            match(opt(Option<int>::Some(7),2,1)){
                Option::Some(x)=>{if(x!=-101){return -2;}},_=>{return -3;}
            }
            match(res(Result<bool,int>::Err(19),0)){
                Result::Err(e)=>{if(e!=19){return -4;}},_=>{return -5;}
            }
            match(res(Result<bool,int>::Ok(true),4)){
                Result::Ok(delta)=>{
                    match(opt(Option<int>::Some(40),0,1)){
                        Option::Some(x)=>{return x+delta;},_=>{return -6;}
                    }
                },_=>{return -7;}
            }
        }
    "#;
    let dir = temp_dir::reserve("dur-propagated-sum-match");
    let file = dir.join("main.dur");
    std::fs::write(&file, source).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let invoke = |verb: &str| {
        std::process::Command::new(cli)
            .arg(verb)
            .arg(&file)
            .output()
            .unwrap()
    };
    let plan = invoke("plan-native-json");
    let json = String::from_utf8(plan.stdout).unwrap();
    assert!(plan.status.success(), "{json}");
    for name in ["opt", "res"] {
        assert!(
            json.contains(&format!(r#""name":"{name}","lowering":"verified-ir""#)),
            "{json}"
        );
    }
    let out = invoke("run");
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");

    // Cannot propagate a boolean error to an enclosing integer-error function.
    let bad = "Result<int,int> bad(Result<bool,bool> v){match(array_get([v?],0)){Option::Some(b)=>{return Result<int,int>::Ok(0);},_=>{return Result<int,int>::Ok(1);}}} int main(){return 42;}";
    std::fs::write(&file, bad).unwrap();
    let out = invoke("check-json");
    let json = String::from_utf8(out.stdout).unwrap();
    assert!(!out.status.success(), "{json}");
    assert!(json.contains(r#""code":"DUR-E-TYPE""#), "{json}");
    assert!(json.contains("Result error type: expected Int, found Bool"), "{json}");
    std::fs::remove_dir_all(dir).unwrap();
}
