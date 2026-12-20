#![forbid(unsafe_code)]

#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::path::PathBuf;
use std::process::Command;

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        Self(temp_dir::reserve("dur-wide-loans"))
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
            "int main(){mut uint n=0;mut ref uint64 h=mut ref n;int wrong=42;*h=wrong;return 0;}",
            "dereference assignment",
        ),
    ] {
        let error = check(source).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
}

#[test]
fn shared_and_exclusive_loans_use_precise_native_widths() {
    let mut source = String::new();
    let mut entry = String::new();
    for (index, (parameter, local, initial, updated)) in [
        ("uint8", "byte", "0", "42"),
        ("int8", "int8", "-128", "42"),
        ("int16", "int16", "-32768", "42"),
        ("uint16", "uint16", "65535", "42"),
        ("int32", "int32", "-2147483648", "42"),
        ("uint32", "uint32", "4294967295", "42"),
        ("int128", "int128", "-170141183460469231731687303715884105728", "42"),
        ("uint128", "uint128", "340282366920938463463374607431768211455", "42"),
        ("uint256", "uint256", "115792089237316195423570985008687907853269984665640564039457584007913129639935", "42"),
        ("float32", "float32", "0.5", "42.0"),
    ]
    .into_iter()
    .enumerate()
    {
        source.push_str(&format!(
            "mut ref {parameter} change{index}(mut ref {parameter} p) from p {{
                {parameter} new={updated}; *p=new; return p;
            }}
            ref {parameter} view{index}(ref {parameter} p) from p {{return p;}}"
        ));
        entry.push_str(&format!(
            "mut {local} a{index}={initial};
             mut ref {parameter} h{index}=change{index}(mut ref a{index});
             {local} b{index}=*h{index};
             ref {parameter} r{index}=view{index}(ref a{index});
             {local} expected{index}={updated};
             if(b{index}!=expected{index}||*r{index}!=expected{index}){{return 0;}}"
        ));
    }
    source.push_str(&format!("int main(){{{entry} return 42;}}"));
    assert!(check(&source).is_ok(), "{:?}", check(&source));
    assert!(check_deterministic(&source).is_err());
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    fs::write(&main, source).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["run", "--profile", "speed"])
        .arg(&main)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        String::from_utf8_lossy(&result.stdout).replace("\r\n", "\n"),
        "42\n"
    );

    let wrong = "ref uint8 f(ref int8 x) from x {return x;} int main(){return 0;}";
    assert!(check(wrong).unwrap_err().contains("a borrowed uint8 parameter"));
    let conflict = "int main(){mut float32 x=0.0;mut ref float32 h=mut ref x;float32 other=x;if(*h==other){return 1;}return 0;}";
    assert!(check(conflict).unwrap_err().contains("DUR-O002"));
}
