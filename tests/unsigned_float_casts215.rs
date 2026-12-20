#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn unsigned_float_casts_preserve_exact_values_and_reject_rounding() {
    let source = r#"
        Result<uint64,CastError> from64(float64 value){return cast<uint64>(value);}
        Result<uint64,CastError> from32(float32 value){return cast<uint64>(value);}
        Result<float64,CastError> to64(uint64 value){return cast<float64>(value);}
        Result<float32,CastError> to32(uint64 value){return cast<float32>(value);}
        int main(){
            uint64 zero=0;
            uint64 maximum=18446744073709551615;
            uint64 predecessor64=18446744073709549568;
            uint64 predecessor32=18446742974197923840;
            uint64 first_rounded64=9007199254740993;
            uint64 first_rounded32=16777217;
            float32 high32=18446742974197923840.0;
            float32 limit32=18446744073709551616.0;
            float64 high64=18446744073709549568.0;
            float64 limit64=18446744073709551616.0;
            match(from64(-0.75)){Result::Ok(n)=>{if(n!=zero){return 1;}},Result::Err(_)=>{return 2;}}
            match(from64(-1.0)){Result::Ok(_)=>{return 3;},Result::Err(e)=>{if(e!=CastError::OutOfRange){return 4;}}}
            match(from64(limit64)){Result::Ok(_)=>{return 5;},Result::Err(_)=>{}}
            match(from32(limit32)){Result::Ok(_)=>{return 6;},Result::Err(_)=>{}}
            match(from64(high64)){Result::Ok(n)=>{if(n!=predecessor64){return 7;}},Result::Err(_)=>{return 8;}}
            match(from32(high32)){Result::Ok(n)=>{if(n!=predecessor32){return 9;}},Result::Err(_)=>{return 10;}}
            match(to64(predecessor64)){Result::Ok(n)=>{if(n!=high64){return 11;}},Result::Err(_)=>{return 12;}}
            match(to32(predecessor32)){Result::Ok(n)=>{if(n!=high32){return 13;}},Result::Err(_)=>{return 14;}}
            match(to64(first_rounded64)){Result::Ok(_)=>{return 15;},Result::Err(_)=>{}}
            match(to32(first_rounded32)){Result::Ok(_)=>{return 16;},Result::Err(_)=>{}}
            match(to64(maximum)){Result::Ok(_)=>{return 17;},Result::Err(_)=>{}}
            match(to32(maximum)){Result::Ok(_)=>{return 18;},Result::Err(_)=>{}}
            return 42;
        }
    "#;
    assert!(
        durc::next::check(source).is_ok(),
        "{:?}",
        durc::next::check(source)
    );
    assert!(durc::next::check_deterministic(source).is_err());
    let folder = temp_dir::reserve("dur215-unsigned-float-casts");
    let ordinary = folder.join("ordinary.dur");
    let fallback = folder.join("fallback.dur");
    fs::write(&ordinary, source).unwrap();
    let ast = source
        .replace(
            "int main(){",
            "int main(){Option<Option<int>> outside=Option<Option<int>>::None;",
        )
        .replace(
            "{return cast",
            "{Option<Option<int>> outside=Option<Option<int>>::None;return cast",
        );
    fs::write(&fallback, ast).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (entry, verified) in [(&ordinary, true), (&fallback, false)] {
        let rust = Command::new(cli)
            .arg("emit-rust")
            .arg(entry)
            .output()
            .unwrap();
        assert!(rust.status.success() && rust.stderr.is_empty(), "{rust:?}");
        let rendered = String::from_utf8_lossy(&rust.stdout);
        for function in ["from64", "from32", "to64", "to32", "main"] {
            let encoded: String = function.bytes().map(|b| format!("{b:02x}")).collect();
            let marker = format!("fn dur_fn_{encoded}(");
            let (_, function_body) = rendered.split_once(&marker).expect(function);
            let (body, _) = function_body.split_once("\n}").expect(function);
            assert_eq!(body.contains("enum DurBlock"), verified, "{function}");
        }
    }
    for profile in ["debug", "speed"] {
        let run = Command::new(cli)
            .args(["run-batch", "--profile", profile])
            .args([&ordinary, &fallback])
            .env("CARGO_NET_OFFLINE", "true")
            .output()
            .unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
        assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42\n42");
    }
    fs::remove_dir_all(folder).unwrap();
}
