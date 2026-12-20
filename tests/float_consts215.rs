#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::process::Command;

#[test]
fn float_rounding_and_character_equality_fold_in_the_ordinary_profile() {
    let source = r#"
        int main(){
            const float64 z=0.0;
            const float64 neg=-z;
            const bool equal=(neg==z);
            const float32 base=16777216.0;
            const float32 one=1.0;
            const float32 rounded=base+one;
            const float64 max=1.7976931348623157e308;
            const bool skipped=false&&((max+max)==max);
            const char ch='λ';
            const bool same=ch=='λ';
            if(equal&&rounded==base&&!skipped&&same){return 42;}
            return 0;
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check_deterministic(source).is_err());
    let dir = temp_dir::reserve("dur-float-const");
    let file = dir.join("main.dur");
    fs::write(&file,source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&file).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success() && result.stderr.is_empty(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");
    for (input, message) in [
        ("int main(){const float64 max=1.7976931348623157e308;const float64 n=max+max;return 0;}","addition overflow"),
        ("int main(){const float32 z=0.0;const float32 n=z/z;return 0;}","division by zero"),
        ("int main(){const float32 z=0.0;const bool a=false&&((z<<z)==z);return 0;}","expected int operand"),
        ("int main(){const char a='a';const char b='b';const bool c=a<b;return 0;}","expected int operand"),
    ] {
        let diagnostic=check(input).unwrap_err();
        assert!(diagnostic.contains(message),"{diagnostic:?} lacked {message:?}");
    }
}
