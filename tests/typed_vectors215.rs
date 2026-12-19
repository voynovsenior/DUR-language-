#![forbid(unsafe_code)]
use durc::next::{check, check_deterministic};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let p = std::env::temp_dir().join(format!("dur-vec-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const GOOD: &str = r#"
struct Packet{Vec<int> records;}
pure Vec<int> seed(int n){return vector_push(vector_new<int>(),n);}
int fetch(Vec<int> v,int index){
    match(vector_get(v,index)){
        Option::Some(n)=>{return n;},Option::None=>{return -1;}
    }
}
int main(){
    Packet box=Packet{records:seed(40)};
    Vec<int> next=vector_push(box.records,2);
    Vec<char> chars=vector_push(vector_new<char>(), '🙂');
    Vec<uint64> unsigned=vector_new<uint64>();
    uint64 max=0xffffffffffffffff;
    Vec<uint64> numbers=vector_push(unsigned,max);
    match(vector_get(numbers,0)){Option::Some(x)=>{if(x!=max){return -1;}},Option::None=>{return -2;}}
    match(vector_get(chars,0)){Option::Some(c)=>{if(c!='🙂'){return -3;}},Option::None=>{return -4;}}
    match(vector_set(next,-1,42)){Option::Some(v)=>{return -5;},Option::None=>{}}
    match(vector_set(next,0,42)){
        Option::Some(v)=>{if(vector_len(box.records)==1&&fetch(box.records,0)==40&&fetch(v,1)==2){return fetch(v,0);}},
        Option::None=>{}
    }
    return -6;
}
"#;

#[test]
fn vectors_run_with_copy_snapshots_and_recoverable_bounds() {
    assert!(check(GOOD).is_ok(), "{:?}", check(GOOD));
    let dir = Temp::new();
    let file = dir.0.join("main.dur");
    fs::write(&file, GOOD).unwrap();
    let run = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["run", "--profile", "speed"])
        .arg(&file)
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");

    let count = dir.0.join("history.dur");
    fs::write(&count, r#"
        int main(){
            mut Vec<int> v=vector_new<int>();
            for(int i in 0..4096){v=vector_push(v,i);}
            for(int i in 0..257){
                match(vector_get(v,0)){Option::Some(x)=>{if(x!=0){return -1;}},Option::None=>{return -2;}}
            }
            return 0;
        }
    "#).unwrap();
    let run = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(count)
        .output()
        .unwrap();
    assert!(!run.status.success(), "{run:?}");
    assert!(
        String::from_utf8_lossy(&run.stderr).contains("vector history walk limit"),
        "{run:?}"
    );
}

#[test]
fn scoped_vector_intrinsics_check_types_and_effectful_children() {
    for (source, expected) in [
        (
            "int main(){Vec<Bytes> v=vector_new<Bytes>();return 0;}",
            "Vec element",
        ),
        (
            "int main(){Vec<int> v=vector_new<bool>();return 0;}",
            "initializer v",
        ),
        (
            "int main(){Vec<bool> v=vector_push(vector_new<bool>(),1); return 0;}",
            "vector_push element",
        ),
        (
            "int main(){Vec<int> v=vector_new<int>(); return vector_len(v,true);}",
            "vector arguments",
        ),
        (
            "int main(){Option<int> bad=vector_get(vector_new<int>(),false);return 0;}",
            "vector_get index",
        ),
        (
            "pure Vec<int> p(){return vector_push(vector_new<int>(),print_text(\"hi\"));}int main(){return 0;}",
            "external effect",
        ),
    ] {
        let err = check(source).unwrap_err();
        assert!(
            err.contains(expected),
            "{err:?} did not identify {expected:?}"
        );
    }
    assert!(check_deterministic(GOOD).is_err());
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let provider = dir.0.join("provider.dur");
    fs::write(
        &main,
        "module app scoped;import provider;int main(){return vector_len(provider.make());}",
    )
    .unwrap();
    fs::write(
        provider,
        "module provider;pub Vec<char> make(){return vector_push(vector_new<char>(), 'x');}",
    )
    .unwrap();
    let check = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check")
        .arg(main)
        .output()
        .unwrap();
    assert!(check.status.success(), "{check:?}");
}
