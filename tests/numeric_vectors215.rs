#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::process::Command;

#[test]
fn narrow_and_binary32_vector_types_preserve_exact_words_and_older_versions() {
    let source = r#"
        int main(){
            int8 low=-128;
            int16 s16=-32768;
            int32 s32=-2147483648;
            uint16 u16=65535;
            uint32 u32=4294967295;
            byte ff=255;
            Vec<int8> a=vector_push(vector_new<int8>(),low);
            Vec<int16> b=vector_push(vector_new<int16>(),s16);
            Vec<int32> c=vector_push(vector_new<int32>(),s32);
            Vec<byte> d=vector_push(vector_new<uint8>(),ff);
            Vec<uint16> e=vector_push(vector_new<uint16>(),u16);
            Vec<uint32> f=vector_push(vector_new<uint32>(),u32);
            float32 positive=0.1;
            float32 negative=-0.1;
            Vec<float32> old=vector_push(vector_new<float32>(),positive);
            Option<Vec<float32>> newer=vector_set(old,0,negative);
            if(vector_len(a)+vector_len(b)+vector_len(c)+vector_len(d)+vector_len(e)+vector_len(f)!=6){return 0;}
            match(vector_get(f,0)){Option::Some(x)=>{if(x!=u32){return 0;}},Option::None=>{return 0;}}
            match(newer){
                Option::Some(v)=>{
                    match(vector_get(v,0)){Option::Some(x)=>{if(x!=negative){return 0;}},Option::None=>{return 0;}}
                },
                Option::None=>{return 0;}
            }
            match(vector_get(old,0)){Option::Some(x)=>{if(x==positive){return 42;}return 0;},Option::None=>{return 0;}}
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check_deterministic(source).is_err());
    let dir = temp_dir::reserve("dur-width-vec");
    let main = dir.join("main.dur");
    fs::write(&main,source).unwrap();
    let result=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout).replace("\r\n","\n"),"42\n");
    let wrong = "int main(){Vec<uint16> a=vector_new<uint16>();int16 x=42;Vec<uint16> b=vector_push(a,x);return 0;}";
    assert!(check(wrong).unwrap_err().contains("vector_push element"));
}
