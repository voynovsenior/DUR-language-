#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fmt::Write as _;
use std::fs;
use std::process::Command;

#[test]
fn narrow_float_casts_compose_exact_word_checks_and_width_bounds() {
    let mut source = String::from("int main(){\n");
    let mut number = 0;
    for kind in ["float32", "float64"] {
        for (width, lo, hi) in [
            ("int8", -128i64, 127i64),
            ("uint8", 0, 255),
            ("int16", -32768, 32767),
            ("uint16", 0, 65535),
            ("int32", -2147483648, 2147483647),
            ("uint32", 0, 4294967295),
        ] {
            // At binary32 precision, positive i32::MAX/u32::MAX round up.
            let exact_high = if kind == "float32" && matches!(width, "int32" | "uint32") {
                hi - if width == "int32" { 127 } else { 255 }
            } else {
                hi
            };
            for value in [lo, exact_high, 0] {
                number += 1;
                writeln!(source, "{{ {kind} input={value}.0; {width} exact={value}; match(cast<{width}>(input)){{Result::Ok(got)=>{{if(got!=exact){{return -{number};}}}},Result::Err(_)=>{{return -{number};}}}} match(cast<{kind}>(exact)){{Result::Ok(got)=>{{if(got!=input){{return -{number};}}}},Result::Err(_)=>{{return -{number};}}}} }}").unwrap();
            }
            // For signed 32-bit binary32 use the next exact value below MIN.
            let invalid_low = if kind == "float32" && width == "int32" {
                lo - 256
            } else {
                lo - 1
            };
            for value in [invalid_low, hi + 1] {
                number += 1;
                writeln!(source, "{{ {kind} input={value}.0; match(cast<{width}>(input)){{Result::Ok(_)=>{{return -{number};}},Result::Err(e)=>{{if(e!=CastError::OutOfRange){{return -{number};}}}}}} }}").unwrap();
            }
            if kind == "float32" && matches!(width, "int32" | "uint32") {
                number += 1;
                writeln!(source, "{{ {width} input={hi}; match(cast<{kind}>(input)){{Result::Ok(_)=>{{return -{number};}},Result::Err(e)=>{{if(e!=CastError::OutOfRange){{return -{number};}}}}}} }}").unwrap();
            }
        }
    }
    source.push_str("return 42;}");
    let directory = temp_dir::reserve("dur215-narrow-float-casts");
    let entry = directory.join("main.dur");
    fs::write(&entry, &source).unwrap();

    let compiler = env!("CARGO_BIN_EXE_dur-next");
    for profile in ["debug", "speed"] {
        let out = Command::new(compiler)
            .args(["run", "--profile", profile])
            .arg(&entry)
            .output()
            .unwrap();
        assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
        assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");
    }
    assert!(durc::next::check_deterministic(&source).is_err());
    fs::remove_dir_all(directory).unwrap();
}
