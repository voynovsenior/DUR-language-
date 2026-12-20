#![forbid(unsafe_code)]
use durc::next::check;
use std::fs;
use std::process::Command;

#[test]
fn same_exact_widths_work_for_traits_nominal_generics_and_associated_types() {
    let source = r#"
        trait Scalar { type Out; pure static Self::Out get(Self value); }
        impl Scalar for byte {
            type Out=uint128;
            static uint128 get(uint8 n){
                match(cast<uint128>(n)){
                    Result::Ok(value)=>{return value;},Result::Err(_)=>{return 0;}
                }
            }
        }
        impl Scalar for float32 {
            type Out=uint128;
            static uint128 get(float32 n){float32 goal=42.0;if(n==goal){return 42;}return 0;}
        }
        T same<T>(T value){return value;}
        uint128 via<T:Scalar<Out=uint128>>(T item){return Scalar::auto::get(item);}
        struct Cell<T>{T item;}
        enum Outcome<T>{Success(T),Failure}
        int main(){
            byte small=42;
            float32 real=42.0;
            uint256 large=0x100000000000000000000000000000001;
            uint128 desc=42;
            <byte as Scalar>::Out expected=desc;
            Cell<uint256> cell=Cell<uint256>{item:same::<uint256>(large)};
            Outcome<uint128> answer=Outcome<uint128>::Success(via::<byte>(small));
            match(answer){
                Outcome<uint128>::Success(value)=>{
                    if(value==expected&&via::<float32>(real)==expected
                        &&Scalar::uint8::get(small)==expected&&cell.item==large){return 42;}
                    return 0;
                },
                Outcome<uint128>::Failure=>{return 0;}
            }
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    let stamp = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos();
    let dir = std::env::temp_dir().join(format!("dur-width-generics-{}-{stamp}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let main = dir.join("main.dur");
    fs::write(&main,source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");

    for (input, message) in [
        ("trait A{} impl A for byte{} impl A for uint8{} int main(){return 0;}","duplicate"),
        ("T same<T>(T x){return x;} int main(){int8 a=42;uint16 b=same::<uint16>(a);return 0;}","argument"),
        ("trait A{pure static int read(ref Self x);} impl A for int8{static int read(ref int8 x){return 0;}} int main(){return 0;}", "borrowed static trait receiver requires int or bool"),
    ] {
        let error=check(input).unwrap_err();
        assert!(error.contains(message),"{error:?} lacked {message:?}");
    }
}
