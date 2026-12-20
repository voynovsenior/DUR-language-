#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use std::fs;
use std::process::Command;

#[test]
fn explicit_array_context_covers_entire_element_arithmetic_not_typed_values() {
    let source = r#"
        int main(){
            mut uint64[2] values=[(1<<63)+1, 21+21];
            uint64 limit=9223372036854775809;
            uint64 answer=42;
            if(values[0]!=limit||values[1]!=answer){return 1;}
            values=[(1<<63)+1, (2*20)+2];
            float32[2] precise=[1.0000000596046448 + 0.0, 16777216.0+1.0];
            float32 next=1.00000011920928955078125;
            float32 base=16777216.0;
            if(precise[0]!=next||precise[1]!=base||values[1]!=answer){return 2;}
            return 42;
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    let dir = temp_dir::reserve("dur-explicit-array-element-context");
    let file = dir.join("main.dur");
    fs::write(&file, source).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for profile in ["debug", "speed"] {
        let run = Command::new(cli)
            .args(["run", "--profile", profile])
            .arg(&file)
            .output()
            .unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
        assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42");
    }

    let mixed = "int main(){int n=1;uint8[1] a=[n+1];return 0;}";
    let error = durc::next::check(mixed).expect_err(mixed);
    assert!(error.contains("binary operator right operand"), "{error}");

    fs::write(&file, "int main(){uint8[2] v=[255+1, 1/0];return 0;}").unwrap();
    let trap = Command::new(cli).arg("run").arg(&file).output().unwrap();
    assert_eq!(trap.status.code(), Some(1), "{trap:?}");
    let message = String::from_utf8_lossy(&trap.stderr);
    assert!(
        message.contains("addition overflow") && !message.contains("division by zero"),
        "{trap:?}"
    );
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn explicit_array_context_covers_simple_and_compound_indexed_stores() {
    let source = r#"
        int main(){
            mut uint8[2] small=[1, 7];
            small[0]=20+20;
            small[0]+=1+1;
            uint8 answer=42;
            uint8 seven=7;
            if(small[0]!=answer||small[1]!=seven){return 1;}
            mut uint64[1] large=[1];
            large[0]=(1<<63)+1;
            uint64 limit=9223372036854775809;
            if(large[0]!=limit){return 2;}
            mut float32[1] rounded=[0.0];
            rounded[0]=1.0000000596046448 + 0.0;
            float32 next=1.00000011920928955078125;
            if(rounded[0]!=next){return 3;}
            return 42;
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    for rejected in [
        "int main(){mut uint8[1] a=[1]; a[1+0]=256; return 0;}",
        "int main(){mut uint8[1] a=[1]; int x=2; a[0]=x+1; return 0;}",
        "int main(){mut uint8[1] a=[1]; uint8 i=0; a[i]=21+21; return 0;}",
    ] {
        assert!(durc::next::check(rejected).is_err(), "{rejected}");
    }
    let shadowed = "int main(){mut uint8[1] a=[1]; {mut int[1] a=[2]; a[0]=300;} return 0;}";
    assert!(durc::next::check(shadowed).is_ok());
    let dir = temp_dir::reserve("dur-explicit-indexed-store-context");
    let file = dir.join("main.dur");
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (text, first) in [
        (source, None),
        (
            "int main(){mut uint8[1] a=[0];a[1]=255+1;return 0;}",
            Some("index out of bounds"),
        ),
        (
            "int main(){mut uint8[1] a=[255];a[0]+=1+1;return 0;}",
            Some("addition overflow"),
        ),
    ] {
        fs::write(&file, text).unwrap();
        let run = Command::new(cli)
            .args(["run", "--profile", "speed"])
            .arg(&file)
            .env("CARGO_NET_OFFLINE", "true")
            .output()
            .unwrap();
        if let Some(first) = first {
            assert_eq!(run.status.code(), Some(1), "{run:?}");
            let diagnostic = String::from_utf8_lossy(&run.stderr);
            assert!(diagnostic.contains(first), "{diagnostic}");
            assert!(run.stdout.is_empty(), "{run:?}");
        } else {
            assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
            assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42");
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn parenthesized_whole_array_literals_preserve_context_and_depth_limits() {
    let source = "int main(){mut uint8[1] a=(([21+21]));a=([2*21]);uint8 n=42;if(a[0]==n){return 42;}return 0;}";
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    let scalar = "int main(){uint8[1] a=([21+21])[0];return 0;}";
    let rejected = durc::next::check(scalar).expect_err(scalar);
    assert!(rejected.contains("initializer a"), "{rejected}");

    let nested = |n: usize| {
        format!(
            "int main(){{uint8[1] a={} [42] {}; return 0;}}",
            "(".repeat(n),
            ")".repeat(n)
        )
    };
    assert!(durc::next::check(&nested(62)).is_ok());
    let rejected = durc::next::check(&nested(63)).expect_err("depth limit");
    assert!(rejected.contains("expression nesting limit"), "{rejected}");
}
