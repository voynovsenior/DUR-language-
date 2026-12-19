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
        let p = std::env::temp_dir().join(format!("dur-u256-{}-{nonce}", std::process::id()));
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
uint256 top(){return 0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff;}
int to_int(uint256 n){
    match(cast<int>(n)){
        Result::Ok(value)=>{return value;},Result::Err(e)=>{return -1;}
    }
}
"#;

#[test]
fn native_uint256_full_width_and_recoverable_conversions() {
    let dir = Temp::new();
    let mut pairs = Vec::new();
    let mut expectations = Vec::new();
    let good = "uint256[2] ends=[42,115792089237316195423570985008687907853269984665640564039457584007913129639935];uint256 count=255;uint256 one=1;uint256 top_bit=one<<count;if(ends[1]!=top()||(top_bit>>count)!=one||to_int(top_bit)!=-1){return 0;}match(cast<uint256>(-1)){Result::Ok(x)=>{return 0;},Result::Err(e)=>{return to_int(ends[0]);}}";
    for (i, (tail, output, trap)) in [
        (good, Some(42), ""),
        (good, Some(42), ""),
        (
            "uint256 n=top();uint256 one=1;return to_int(n+one);",
            None,
            "addition overflow",
        ),
        (
            "uint256 n=1;uint256 count=256;return to_int(n<<count);",
            None,
            "shift count out of range",
        ),
        (
            "uint256 n=top();uint256 one=1;return to_int(n<<one);",
            None,
            "left shift overflow",
        ),
        (
            "uint256 n=1;uint256 d=0;return to_int(n/d);",
            None,
            "division by zero",
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let src = dir.0.join(format!("case-{i}.dur"));
        let dest = dir
            .0
            .join(format!("case-{i}{}", std::env::consts::EXE_SUFFIX));
        let body = if i == 1 {
            format!(
                "{HELPERS} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}"
            )
        } else {
            format!("{HELPERS}int main(){{{tail}}}")
        };
        fs::write(&src, body).unwrap();
        pairs.extend([src, dest.clone()]);
        expectations.push((dest, output, trap));
    }
    let built = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["build-batch", "--profile", "debug"])
        .args(pairs)
        .output()
        .unwrap();
    assert!(built.status.success(), "{built:?}");
    for (binary, result, trap) in expectations {
        let actual = Command::new(binary).output().unwrap();
        if let Some(value) = result {
            assert!(actual.status.success(), "{actual:?}");
            assert_eq!(
                String::from_utf8_lossy(&actual.stdout).replace("\r\n", "\n"),
                format!("{value}\n")
            );
        } else {
            assert_eq!(actual.status.code(), Some(1), "{actual:?}");
            assert!(actual.stdout.is_empty());
            assert!(
                String::from_utf8_lossy(&actual.stderr).contains(trap),
                "{actual:?}"
            );
        }
    }
}

#[test]
fn uint256_lexical_and_profile_boundaries_are_explicit() {
    for (program, expected) in [
        (
            "int main(){uint256 n=115792089237316195423570985008687907853269984665640564039457584007913129639936;return 0;}",
            "integer literal out of uint256 range",
        ),
        (
            "int main(){auto n=340282366920938463463374607431768211456;return 0;}",
            "integer literal out of int64 range",
        ),
        (
            "int main(){uint256 n=-1;return 0;}",
            "integer literal out of uint256 range",
        ),
        ("int main(){uint256 n=42;return n;}", "return"),
    ] {
        let error = check(program).unwrap_err();
        assert!(error.contains(expected), "{error:?} lacked {expected:?}");
    }
    assert!(
        check_deterministic("int main(){uint256 n=0;return 0;}")
            .unwrap_err()
            .contains("binding type")
    );
}
