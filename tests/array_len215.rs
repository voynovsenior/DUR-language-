#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fmt::Write as _;
use std::fs;
use std::process::Command;

#[test]
fn scalar_array_length_preserves_evaluation_and_native_renderer_choices() {
    let root = temp_dir::reserve("dur-fixed-array-length");
    let file = root.join("main.dur");
    let source = r#"
        pure int checked(int[2] values) {
            match(array_get([array_len(values)],0)){
                Option::Some(n)=>{return n;},
                Option::None=>{return 0;},
            }
        }
        int[2] once(mut ref int count){*count=*count+1;return [11,33];}
        int fallback(){mut int count=0;int width=array_len(once(mut ref count));return width+count;}
        int main(){
            int[2] a=[1,2];
            if(checked(a)!=2||fallback()!=3||array_len([true,false,true])!=3){return -1;}
            return 42;
        }
    "#;
    fs::write(&file, source).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let plan = Command::new(cli)
        .arg("plan-native-json").arg(&file).env("PATH", &root).output().unwrap();
    assert!(plan.status.success() && plan.stderr.is_empty(), "{plan:?}");
    let text = String::from_utf8(plan.stdout).unwrap();
    for (name, renderer) in [("checked", "verified-ir"), ("fallback", "checked-ast")] {
        assert!(text.contains(&format!(r#""name":"{name}","lowering":"{renderer}""#)), "{text}");
    }

    for profile in ["debug", "speed"] {
        let run = Command::new(cli)
            .args(["run", "--profile", profile]).arg(&file).output().unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{profile}: {run:?}");
        assert_eq!(run.stdout, b"42\n");
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn length_rejects_non_arrays_and_does_not_change_deterministic_profile() {
    let root = temp_dir::reserve("dur-fixed-array-length-boundary");
    let file = root.join("main.dur");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (value, wanted) in [
        ("42", "array_len requires a fixed scalar array"),
        ("(1,2)", "array_len requires a fixed scalar array"),
        ("missing", "unknown variable: missing"),
    ] {
        fs::write(&file, format!("int main(){{return array_len({value});}}")).unwrap();
        let report = Command::new(cli).arg("check-json").arg(&file)
            .env("PATH", &root).output().unwrap();
        assert_eq!(report.status.code(), Some(1), "{report:?}");
        assert!(report.stderr.is_empty());
        let body = String::from_utf8(report.stdout).unwrap();
        assert!(body.contains(wanted) && body.contains("DUR-E-TYPE"), "{body}");
    }
    fs::write(&file, concat!(
        "int[1] mutate(mut ref int x){*x=42;return [1];}",
        "pure int measure(){mut int x=0;return array_len(mutate(mut ref x));}",
        "int main(){return 0;}"
    )).unwrap();
    let effects = Command::new(cli).arg("check-json").arg(&file)
        .env("PATH", &root).output().unwrap();
    assert_eq!(effects.status.code(), Some(1), "{effects:?}");
    assert!(effects.stderr.is_empty());
    assert!(String::from_utf8(effects.stdout).unwrap().contains("has external effect"));

    fs::write(&file, "int main(){return array_len([1,2]);}").unwrap();
    let report = Command::new(cli).arg("check-deterministic-json").arg(&file)
        .env("PATH", &root).output().unwrap();
    assert_eq!(report.status.code(), Some(1), "{report:?}");
    assert!(report.stderr.is_empty());
    assert!(String::from_utf8(report.stdout).unwrap().contains("DUR-E-PROFILE"));
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn length_covers_all_scalar_item_types_and_exact_width_edges() {
    let root = temp_dir::reserve("dur-fixed-array-length-matrix");
    let file = root.join("main.dur");
    let types = [
        ("int8", "1"), ("int16", "1"), ("int32", "1"), ("int", "1"), ("int128", "1"),
        ("uint8", "1"), ("uint16", "1"), ("uint32", "1"), ("uint64", "1"),
        ("uint128", "1"), ("uint256", "1"), ("bool", "true"), ("char", "'λ'"),
        ("float32", "1.0"), ("float64", "1.0"),
    ];
    let mut source = String::new();
    for (case, (kind, literal)) in types.into_iter().enumerate() {
        writeln!(source, "bool type_{case}(){{{kind} sample={literal};").unwrap();
        for width in [1, 2, 8, 63, 64] {
            let values = std::iter::repeat_n("sample", width).collect::<Vec<_>>().join(",");
            writeln!(
                source, "{{{kind}[{width}] value=[{values}];if(array_len(value)!={width}){{return false;}}}}"
            ).unwrap();
        }
        source.push_str("return true;}\n");
    }
    source.push_str("int main(){\n");
    for i in 0..types.len() {
        writeln!(source, "if(!type_{i}()){{return -{};}}", i + 1).unwrap();
    }
    source.push_str("return 42;}\n");
    fs::write(&file, source).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for profile in ["debug", "speed"] {
        let run = Command::new(cli)
            .args(["run", "--profile", profile]).arg(&file).output().unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{profile}: {run:?}");
        assert_eq!(run.stdout, b"42\n");
    }
    fs::remove_dir_all(root).unwrap();
}
