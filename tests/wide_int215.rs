#![forbid(unsafe_code)]
use durc::next::{check, check_deterministic};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let p = std::env::temp_dir().join(format!("dur-wide-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const HELPERS: &str = r#"
int128 minimum(){return -170141183460469231731687303715884105728;}
uint128 maximum(){return 0xffffffffffffffffffffffffffffffff;}
int from_int(int128 n){
    match(cast<int>(n)){
        Result::Ok(value)=>{return value;},Result::Err(e)=>{return -1;}
    }
}
"#;

#[test]
fn full_128_bit_literals_conversions_and_checked_operators_match_native_paths() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let fallback = dir.0.join("fallback.dur");
    for (tail, expected, trap) in [
        (
            "uint128[2] points=[0,340282366920938463463374607431768211455];uint128 n=points[1];uint128 count=127;uint128 one=1;int128 neg=-1;int128 s=127;int128 low=minimum();if((n>>count)==one&&(neg<<s)==low&&points[1]==maximum()){int128 x=42;return from_int(x);}return 0;",
            Some(42),
            "",
        ),
        (
            "uint128 n=maximum();match(cast<int128>(n)){Result::Ok(x)=>{return 0;},Result::Err(e)=>{return 42;}}",
            Some(42),
            "",
        ),
        (
            "int128 min=minimum();int128 x=-1;return from_int(min/x);",
            None,
            "division overflow",
        ),
        (
            "int128 min=minimum();int128 x=-1;return from_int(min%x);",
            None,
            "remainder overflow",
        ),
        (
            "int128 min=minimum();return from_int(-min);",
            None,
            "negation overflow",
        ),
        (
            "int128 one=1;int128 count=127;return from_int(one<<count);",
            None,
            "left shift overflow",
        ),
        (
            "uint128 z=0;uint128 count=128;uint128 n=z>>count;return 0;",
            None,
            "shift count out of range",
        ),
        (
            "mut uint128 n=maximum();uint128 one=1;n+=one;if(n==one){return 1;}return 0;",
            None,
            "addition overflow",
        ),
    ] {
        fs::write(&main, format!("{HELPERS}int main(){{{tail}}}")).unwrap();
        fs::write(&fallback,format!("{HELPERS} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}")).unwrap();
        let ctl = |f: &std::path::Path| {
            Command::new(env!("CARGO_BIN_EXE_dur-next"))
                .args(["run", "--profile", "speed"])
                .arg(f)
                .output()
                .unwrap()
        };
        let verified = ctl(&main);
        let ast = ctl(&fallback);
        assert_eq!(verified.status, ast.status, "{tail} {verified:?} {ast:?}");
        assert_eq!(verified.stdout, ast.stdout);
        assert_eq!(verified.stderr, ast.stderr);
        if let Some(value) = expected {
            assert!(verified.status.success(), "{tail} {verified:?}");
            assert_eq!(
                String::from_utf8_lossy(&verified.stdout).replace("\r\n", "\n"),
                format!("{value}\n")
            );
        } else {
            assert_eq!(verified.status.code(), Some(1), "{tail} {verified:?}");
            assert!(
                String::from_utf8_lossy(&verified.stderr).contains(trap),
                "{tail} {verified:?}"
            );
        }
    }
}

#[test]
fn wider_range_is_not_a_default_literal_or_a_deterministic_profile_change() {
    for (input, message) in [
        (
            "int main(){uint128 n=340282366920938463463374607431768211456;return 0;}",
            "integer literal out of uint128 range",
        ),
        (
            "int main(){int128 n=170141183460469231731687303715884105728;return 0;}",
            "integer literal out of int128 range",
        ),
        (
            "int main(){int128 n=-170141183460469231731687303715884105729;return 0;}",
            "integer literal out of int128 range",
        ),
        (
            "int main(){uint128 n=-1;return 0;}",
            "integer literal out of uint128 range",
        ),
        (
            "int main(){auto n=340282366920938463463374607431768211455;return 0;}",
            "integer literal out of int64 range",
        ),
        ("int main(){int128 n=42;return n;}", "return"),
    ] {
        let error = check(input).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
    assert!(
        check_deterministic("int main(){uint128 n=0;return 0;}")
            .unwrap_err()
            .contains("binding type")
    );
}
