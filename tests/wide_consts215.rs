#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::process::Command;

#[test]
fn unsigned_word_and_128_bit_constants_match_native_exact_bounds() {
    let source = r#"
        int main(){
            const uint max=18446744073709551615;
            const uint64 zero=~max;
            const uint64 ones=~zero;
            const int128 min=-170141183460469231731687303715884105728;
            const int128 negative=-1;
            const bool inactive=false&&((min/negative)==min);
            const uint128 huge=340282366920938463463374607431768211455;
            const uint128 shift=127;
            const uint128 head=huge>>shift;
            const uint128 one=1;
            const uint256 one256=1;
            const uint256 at=255;
            const uint256 high=one256<<at;
            const uint256 again=high>>at;
            if(ones==max&&head==one&&!inactive&&again==one256){return 42;}
            return 0;
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check_deterministic(source).is_err());
    let dir = temp_dir::reserve("dur-wide-const");
    let file = dir.join("main.dur");
    fs::write(&file,source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&file).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success() && result.stderr.is_empty(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");
    for (source, fragment) in [
        ("int main(){const uint64 max=18446744073709551615;const uint64 one=1;const uint64 result=max+one;return 0;}","addition overflow"),
        ("int main(){const int128 a=-170141183460469231731687303715884105728;const int128 b=-1;const int128 c=a%b;return 0;}","remainder overflow"),
        ("int main(){const uint128 a=1;const uint128 b=128;const uint128 c=a<<b;return 0;}","shift count out of range"),
        ("int main(){const uint128 a=1;const int128 b=1;const int128 c=a+b;return 0;}","same scalar type"),
        ("int main(){const uint256 a=0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff;const uint256 b=1;const uint256 c=a+b;return 0;}","addition overflow"),
        ("int main(){const uint256 a=1;const uint256 b=256;const uint256 c=a<<b;return 0;}","shift count out of range"),
    ] {
        let diagnostic=check(source).unwrap_err();
        assert!(diagnostic.contains(fragment),"{diagnostic:?} lacked {fragment:?}");
    }
}
