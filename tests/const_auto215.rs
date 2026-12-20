#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn const_auto_preserves_scalar_types_and_lexical_shadowing() {
    let source = r#"
        int main(){
            const uint8 upper=255;
            const auto upper_copy=upper;
            const byte max=upper_copy;
            const auto answer=40+2;
            const auto ch='🦀';
            const auto pi=3.0;
            const auto word=~upper_copy;
            const byte zero=0;
            const uint8 composed=(2*7)+28;
            const uint8 forty_two=42;
            const float32 rounded=16777216.0+1.0;
            const float32 float_base=16777216.0;
            const float32 direct=(1.0000000596046448 + 0.0);
            const float32 next=1.00000011920928955078125;
            const uint256 wide=(1<<255)+1;
            const uint256 expected=0x8000000000000000000000000000000000000000000000000000000000000001;
            const int8 half=-128 >> 1;
            const int8 smaller=-64;
            {
                const auto answer=answer+1;
                if(answer!=43){return 1;}
            }
            if(ch=='🦀' && max==upper && word==zero && pi==3.0 && rounded==float_base
                && direct==next && wide==expected && half==smaller && composed==forty_two){return answer;}
            return 0;
        }
    "#;
    assert!(durc::next::check(source).is_ok(), "{:?}", durc::next::check(source));
    let dir = temp_dir::reserve("dur-const-auto");
    let file = dir.join("main.dur");
    fs::write(&file, source).unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&file)
        .output()
        .unwrap();
    assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");

    for (source, message) in [
        ("int main(){const auto n=1/0;return 0;}", "division by zero"),
        ("int main(){const uint8 n=255+1;return 0;}", "addition overflow"),
        ("int main(){const uint8 n=1+256;return 0;}", "out of uint8 range"),
        ("int main(){const uint256 n=1<<256;return 0;}", "shift count out of range"),
        ("int main(){const uint8 a=1;const int8 b=2;const uint8 n=a+b;return 0;}", "same scalar type"),
        ("int main(){const auto n=9223372036854775808;return 0;}", "out of int64 range"),
        ("int main(){const auto n=n+1;return 0;}", "visible local constant"),
        ("int main(){const int n=2;{int n=3;const auto m=n;return m;}}", "visible local constant"),
        ("int main(){const byte n=1;const auto m=n+1;return 0;}", "same scalar type"),
        ("int calc(){return 42;}int main(){const auto n=calc();return n;}", "unsupported constant expression"),
    ] {
        let error = durc::next::check(source).expect_err(source);
        assert!(error.contains(message), "expected {message:?}: {error}");
    }
    fs::remove_dir_all(dir).unwrap();
}
