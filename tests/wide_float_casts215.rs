#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn wide_float_casts_check_exclusive_power_of_two_limits_without_saturating() {
    let source = r#"
        Result<int128,CastError> signed32(float32 x){return cast<int128>(x);}
        Result<uint128,CastError> unsigned64(float64 x){return cast<uint128>(x);}
        Result<float32,CastError> to32(uint128 x){return cast<float32>(x);}
        Result<float64,CastError> to64(int128 x){return cast<float64>(x);}
        int main(){
            int128 min=-170141183460469231731687303715884105728;
            int128 max=170141183460469231731687303715884105727;
            uint128 umax=340282366920938463463374607431768211455;
            uint128 zero=0;
            uint128 f32max_int=340282346638528859811704183484516925440;
            float32 lower=-170141183460469231731687303715884105728.0;
            float32 upper_signed=170141183460469231731687303715884105728.0;
            float32 f32max=340282346638528859811704183484516925440.0;
            float64 upper_unsigned=340282366920938463463374607431768211456.0;
            float64 high_signed=-170141183460469231731687303715884105728.0;
            match(signed32(lower)){Result::Ok(v)=>{if(v!=min){return 1;}},Result::Err(_)=>{return 2;}}
            match(signed32(upper_signed)){Result::Ok(_)=>{return 3;},Result::Err(_)=>{}}
            match(unsigned64(upper_unsigned)){Result::Ok(_)=>{return 4;},Result::Err(_)=>{}}
            match(unsigned64(-0.75)){Result::Ok(v)=>{if(v!=zero){return 5;}},Result::Err(_)=>{return 6;}}
            match(unsigned64(-1.0)){Result::Ok(_)=>{return 7;},Result::Err(_)=>{}}
            match(to64(min)){Result::Ok(v)=>{if(v!=high_signed){return 8;}},Result::Err(_)=>{return 9;}}
            match(to64(max)){Result::Ok(_)=>{return 10;},Result::Err(e)=>{if(e!=CastError::OutOfRange){return 11;}}}
            match(to32(umax)){Result::Ok(_)=>{return 12;},Result::Err(_)=>{}}
            match(to32(f32max_int)){Result::Ok(v)=>{if(v!=f32max){return 13;}},Result::Err(_)=>{return 14;}}
            match(cast<uint128>(f32max)){Result::Ok(v)=>{if(v!=f32max_int){return 15;}},Result::Err(_)=>{return 16;}}
            match(cast<float64>(umax)){Result::Ok(_)=>{return 17;},Result::Err(_)=>{}}
            return 42;
        }
    "#;
    assert!(durc::next::check_deterministic(source).is_err());
    let folder = temp_dir::reserve("dur215-wide-float-casts");
    let ordinary = folder.join("ordinary.dur");
    let fallback = folder.join("fallback.dur");
    fs::write(&ordinary, source).unwrap();
    let ast = source
        .replace("int main(){", "int main(){Option<Option<int>> outside=Option<Option<int>>::None;")
        .replace("{return cast", "{Option<Option<int>> outside=Option<Option<int>>::None;return cast");
    fs::write(&fallback, ast).unwrap();
    let cli = env!("CARGO_BIN_EXE_dur-next");
    for (entry, verified) in [(&ordinary, true), (&fallback, false)] {
        let rust = Command::new(cli).arg("emit-rust").arg(entry).output().unwrap();
        assert!(rust.status.success() && rust.stderr.is_empty(), "{rust:?}");
        let rendered = String::from_utf8_lossy(&rust.stdout);
        for function in ["signed32", "unsigned64", "to32", "to64", "main"] {
            let encoded: String = function.bytes().map(|b| format!("{b:02x}")).collect();
            let marker = format!("fn dur_fn_{encoded}(");
            let (_, function_body) = rendered.split_once(&marker).expect(function);
            let (body, _) = function_body.split_once("\n}").expect(function);
            assert_eq!(body.contains("enum DurBlock"), verified, "{function}");
        }
    }
    for profile in ["debug", "speed"] {
        let run = Command::new(cli).args(["run-batch", "--profile", profile])
            .args([&ordinary, &fallback]).env("CARGO_NET_OFFLINE", "true").output().unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
        assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42\n42");
    }
    fs::remove_dir_all(folder).unwrap();
}
