#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn ascending_ranges_count_exactly_at_every_ordinary_integer_width() {
    // All endpoints are real typed literals in DUR source, not host casts.
    let limits = [
        ("int8", "-128", "-126"),
        ("uint8", "253", "255"),
        ("int16", "-32768", "-32766"),
        ("uint16", "65533", "65535"),
        ("int32", "-2147483648", "-2147483646"),
        ("uint32", "4294967293", "4294967295"),
        ("int", "-9223372036854775808", "-9223372036854775806"),
        ("uint64", "18446744073709551613", "18446744073709551615"),
        (
            "int128",
            "-170141183460469231731687303715884105728",
            "-170141183460469231731687303715884105726",
        ),
        (
            "uint128",
            "340282366920938463463374607431768211453",
            "340282366920938463463374607431768211455",
        ),
        (
            "uint256",
            "0xfffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffd",
            "0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
        ),
    ];
    let mut source = String::from("int main(){mut int seen=0;");
    for (width, lo, hi) in limits {
        source.push_str(&format!(
            "for({width} value in {lo}..{hi}){{seen+=1;continue;}}             for({width} value in {hi}..{lo}){{return 1;}}             for({width} value in {hi}..{hi}){{return 2;}}"
        ));
    }
    source.push_str("return seen+20;}");
    assert!(
        durc::next::check(&source).is_ok(),
        "{:?}",
        durc::next::check(&source)
    );
    assert!(durc::next::check_deterministic(&source).is_err());
    let dir = temp_dir::reserve("dur-exact-width-ranges");
    let file = dir.join("main.dur");
    fs::write(&file, source).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&file)
        .output()
        .unwrap();
    assert!(
        result.status.success() && result.stderr.is_empty(),
        "{result:?}"
    );
    assert_eq!(String::from_utf8_lossy(&result.stdout).trim(), "42");

    for (source, message) in [
        (
            "int main(){for(uint8 i in 0..256){}return 42;}",
            "out of uint8 range",
        ),
        (
            "int main(){for(float32 i in 0.0..1.0){}return 42;}",
            "ordinary integer",
        ),
        (
            "int main(){int n=3;for(uint8 i in 0..n){}return 42;}",
            "expected Narrow(U8)",
        ),
        (
            "int main(){for(uint8 i in 0..3){i=1;}return 42;}",
            "immutable",
        ),
    ] {
        let diagnostic = durc::next::check(source).unwrap_err();
        assert!(
            diagnostic.contains(message),
            "expected {message:?}: {diagnostic}"
        );
    }
    fs::remove_dir_all(dir).unwrap();
}
