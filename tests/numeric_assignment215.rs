#![forbid(unsafe_code)]
use durc::next::check;
use std::fs;
use std::process::Command;

#[test]
fn typed_local_and_dereference_assignments_contextualize_literal_operands() {
    let source = r#"
        uint128 span(mut ref uint128 p){
            *p=340282366920938463463374607431768211455;
            return *p;
        }
        int main(){
            mut uint128 big=0;
            uint128 seen=span(mut ref big);
            uint128 top=340282366920938463463374607431768211455;
            if(seen!=top){return 0;}
            mut byte score=0;
            score=20+19;
            score+=3;
            mut float32 one=0.0;
            one=1.0;
            float32 expected=1.0;
            mut int local=0;
            {mut int score=0;score=1;local=score;}
            for(int score in 0..1){local+=score;}
            mut uint64[2] parts=[0,0];
            parts=[18446744073709551615,42];
            uint64 limit=18446744073709551615;
            byte goal=42;
            if(local==1&&score==goal&&parts[0]==limit&&one==expected){return 42;}
            return 0;
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    let clock = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos();
    let dir = std::env::temp_dir().join(format!("dur-assign-{}-{clock}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let main = dir.join("main.dur");
    fs::write(&main,source).unwrap();
    let output=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(output.status.success(), "{output:?}");
    assert_eq!(String::from_utf8_lossy(&output.stdout).replace("\r\n","\n"),"42\n");

    for (input, message) in [
        ("int main(){mut byte level=0;level=256;return 0;}", "out of uint8 range"),
        ("int main(){mut byte level=0;int x=42;level=x;return 0;}", "type mismatch"),
        ("int main(){mut byte level=0;int x=1;level=x+2;return 0;}", "type mismatch"),
        ("int main(){mut byte level=0;ref byte r=ref level;*r=42;return 0;}", "dereference"),
        ("int main(){mut uint64 level=0;mut ref uint64 r=mut ref level;level=2;uint64 n=*r;return 0;}", "DUR-O002"),
    ] {
        let error=check(input).unwrap_err();
        assert!(error.contains(message),"{error:?} lacked {message:?}");
    }
}
