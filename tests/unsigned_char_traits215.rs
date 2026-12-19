#![forbid(unsafe_code)]
use durc::next::check;
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce=SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let p=std::env::temp_dir().join(format!("dur-value-traits-{}-{nonce}",std::process::id()));
        fs::create_dir(&p).unwrap(); Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) { let _=fs::remove_dir_all(&self.0); }
}

#[test]
fn value_receivers_and_generics_produce_the_same_unsigned_and_unicode_results() {
    let source=r#"
        trait Value {
            type Out;
            pure static Self::Out get(Self value);
        }
        impl Value for uint {
            type Out = int;
            static int get(uint64 n){
                match(cast<int>(n)){
                    Result::Ok(value)=>{return value;},Result::Err(e)=>{return 0;}
                }
            }
        }
        impl Value for char {
            type Out = int;
            static int get(char n){return char_code_point(n);}
        }
        T same<T>(T value){return value;}
        int via<T: Value<Out=int>>(T value){return Value::auto::get(value);}
        int main(){
            uint number=42;
            if(Value::uint64::get(same::<uint>(number))!=42){return 1;}
            if(Value::auto::get(same::<char>('*'))!=42){return 2;}
            if(via::<uint64>(number)!=42||via::<char>('*')!=42){return 3;}
            return 42;
        }
    "#;
    assert!(check(source).is_ok(),"{:?}",check(source));
    let dir=Temp::new();
    let main=dir.0.join("main.dur");
    fs::write(&main,source).unwrap();
    let out=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    assert!(out.status.success(),"{out:?}");
    assert_eq!(String::from_utf8_lossy(&out.stdout).replace("\r\n","\n"),"42\n");
    for (input, message) in [
        ("trait A{} impl A for uint{} impl A for uint64{} int main(){return 0;}","duplicate"),
        ("T same<T>(T x){return x;} int main(){return same::<char>(42);}","argument"),
        ("struct Pair<T>{T x;} int main(){Pair<Bytes> p=Pair<Bytes>{x:bytes_from_hex(\"\")};return 0;}","generic type arguments"),
    ] {
        let error=check(input).unwrap_err();
        assert!(error.contains(message),"{error:?} lacked {message:?}");
    }
}
