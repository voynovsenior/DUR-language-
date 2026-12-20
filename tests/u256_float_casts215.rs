#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn uint256_float_casts_guard_upper_limits_and_reject_rounding() {
    let source = r#"
        Result<uint256,CastError> from32(float32 x){return cast<uint256>(x);}
        Result<uint256,CastError> from64(float64 x){return cast<uint256>(x);}
        Result<float32,CastError> to32(uint256 x){return cast<float32>(x);}
        Result<float64,CastError> to64(uint256 x){return cast<float64>(x);}
        int main(){
            uint256 power=57896044618658097711785492504343953926634992332820282019728792003956564819968;
            uint256 below=115792089237316182568066630936765703517573245936339743861833633745570447228928;
            uint256 max=115792089237316195423570985008687907853269984665640564039457584007913129639935;
            uint256 zero=0;
            uint256 f32int=340282346638528859811704183484516925440;
            float32 f32largest=340282346638528859811704183484516925440.0;
            float64 expected=57896044618658097711785492504343953926634992332820282019728792003956564819968.0;
            float64 predecessor=115792089237316182568066630936765703517573245936339743861833633745570447228928.0;
            float64 limit=115792089237316195423570985008687907853269984665640564039457584007913129639936.0;
            match(from64(limit)){Result::Ok(_)=>{return 1;},Result::Err(_)=>{}}
            match(from64(predecessor)){Result::Ok(v)=>{if(v!=below){return 2;}},Result::Err(_)=>{return 3;}}
            match(from64(-0.75)){Result::Ok(v)=>{if(v!=zero){return 4;}},Result::Err(_)=>{return 5;}}
            match(from64(-1.0)){Result::Ok(_)=>{return 6;},Result::Err(_)=>{}}
            match(to64(power)){Result::Ok(v)=>{if(v!=expected){return 7;}},Result::Err(_)=>{return 8;}}
            match(to64(max)){Result::Ok(_)=>{return 9;},Result::Err(e)=>{if(e!=CastError::OutOfRange){return 10;}}}
            match(to32(power)){Result::Ok(_)=>{return 11;},Result::Err(_)=>{}}
            match(from32(f32largest)){Result::Ok(v)=>{if(v!=f32int){return 12;}},Result::Err(_)=>{return 13;}}
            match(to32(f32int)){Result::Ok(v)=>{if(v!=f32largest){return 14;}},Result::Err(_)=>{return 15;}}
            return 42;
        }
    "#;
    assert!(durc::next::check_deterministic(source).is_err());
    let folder = temp_dir::reserve("dur215-u256-float-casts");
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
        for function in ["from32", "from64", "to32", "to64", "main"] {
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
