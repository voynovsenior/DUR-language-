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
        let p = std::env::temp_dir().join(format!("dur-wide-loans-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const SOURCE: &str = r#"
struct Inner{char flag;float64 value;}
struct Record{Inner inner;}
mut ref uint64 identity(mut ref uint a) from a { return a; }
ref char select(ref Record r) from r.inner.flag { return ref r.inner.flag; }
mut ref float64 select_float(mut ref Record r) from r.inner.value { return mut ref r.inner.value; }
int main(){
    mut uint n=0;
    mut ref uint64 handle=identity(mut ref n);
    uint64 final=42;
    *handle=final;
    uint observed=*handle;
    mut Record r=Record{inner:Inner{flag:'*',value:1.0}};
    ref char first=select(ref r);
    int ordinal=char_code_point(*first);
    mut ref float64 value=select_float(mut ref r);
    *value=42.0;
    float64 got=*value;
    if(got==42.0&&observed==final){return ordinal;}
    return 0;
}
"#;

#[test]
fn shared_and_exclusive_new_scalar_loans_compile_with_checked_source_provenance() {
    assert!(check(SOURCE).is_ok(), "{:?}", check(SOURCE));
    assert!(check_deterministic(SOURCE).is_err());
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    fs::write(&main, SOURCE).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&main)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        String::from_utf8_lossy(&result.stdout).replace("\r\n", "\n"),
        "42\n"
    );
}

#[test]
fn loan_origins_left_values_and_conflicts_are_still_enforced() {
    for (source, message) in [
        (
            "ref uint64 wrong(ref uint64 a,ref uint64 b) from a {return b;}int main(){return 0;}",
            "DUR-O",
        ),
        (
            "int main(){mut char v='a';mut ref char hold=mut ref v;char copy=v;return char_code_point(*hold)+char_code_point(copy);}",
            "DUR-O002",
        ),
        (
            "int main(){float64 v=1.0;mut ref float64 hold=mut ref v;return 0;}",
            "mutable",
        ),
        (
            "int main(){mut uint n=0;mut ref uint64 h=mut ref n;*h=42;return 0;}",
            "dereference assignment",
        ),
    ] {
        let error = check(source).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
}
