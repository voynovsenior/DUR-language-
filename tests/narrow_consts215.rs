#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::check;
use std::fs;
use std::process::Command;

#[test]
fn narrow_constants_preserve_width_and_typecheck_inactive_operands() {
    let source = r#"
        int main(){
            const uint8 upper=255;
            const byte zero=~upper;
            const byte a=40;
            const byte b=2;
            const byte answer=a+b;
            const int8 min=-128;
            const int8 one=1;
            const int8 half=min>>one;
            const int8 expected=-64;
            const int8 negative=-1;
            const bool inactive=false&&((min%negative)==min);
            if(!inactive&&half==expected&&zero!=upper){
                match(cast<int>(answer)){
                    Result::Ok(value)=>{return value;},Result::Err(_)=>{return 0;}
                }
            }
            return 0;
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    let dir = temp_dir::reserve("dur-narrow-const");
    let file = dir.join("main.dur");
    fs::write(&file, source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&file).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success() && result.stderr.is_empty(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");

    for (input, message) in [
        ("int main(){const byte max=255;const byte one=1;const byte z=max+one;return 0;}","addition overflow"),
        ("int main(){const int8 min=-128;const int8 n=-1;const int8 z=min%n;return 0;}","remainder overflow"),
        ("int main(){const int8 x=1;const int8 n=8;const int8 z=x<<n;return 0;}","shift count out of range"),
        ("int main(){const uint8 x=1;const int8 n=1;const uint8 z=x+n;return 0;}","same scalar type"),
    ] {
        let error=check(input).unwrap_err();
        assert!(error.contains(message),"{error:?} lacked {message:?}");
    }
}
