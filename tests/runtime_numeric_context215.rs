#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn runtime_scalar_contexts_apply_only_to_literal_operands_and_preserve_width() {
    let source = r#"
        uint64 word(){return (1<<63) + 1;}
        int8 narrow(){return -128 >> 1;}
        int main(){
            mut uint8 x=(2 * 7) + 28;
            uint8 answer=42;
            if(x!=answer){return 1;}
            x=20+(2*11);
            if(x!=answer){return 2;}
            {
                mut ref uint8 r=mut ref x;
                *r=40+2;
            }
            if(x!=answer){return 3;}
            uint64 expected=9223372036854775809;
            if(word()!=expected){return 4;}
            int8 negative=-64;
            if(narrow()!=negative){return 5;}
            float32 eased=(1.0000000596046448 + 0.0);
            float32 next=1.00000011920928955078125;
            if(eased!=next){return 6;}
            return 42;
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    let dir = temp_dir::reserve("dur-runtime-numeric-context");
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

    for (source, message) in [
        (
            "int main(){uint64 invalid=-1;return 0;}",
            "out of uint64 range",
        ),
        (
            "int main(){uint8 invalid=255+256;return 0;}",
            "out of uint8 range",
        ),
        (
            "int main(){int x=1;uint8 y=x+1;return 0;}",
            "binary operator right operand",
        ),
        (
            "uint8 f(uint8 n){return n;}int main(){uint8 n=f(1);return 0;}",
            "expected Narrow(U8)",
        ),
    ] {
        let error = durc::next::check(source).expect_err(source);
        assert!(error.contains(message), "expected {message:?}: {error}");
    }

    fs::write(&file, "int main(){uint8 n=255+1;return 0;}").unwrap();
    let trap = Command::new(cli).arg("run").arg(&file).output().unwrap();
    assert_eq!(trap.status.code(), Some(1), "{trap:?}");
    assert!(
        String::from_utf8_lossy(&trap.stderr).contains("addition overflow"),
        "{trap:?}"
    );
    fs::remove_dir_all(dir).unwrap();
}
