#![forbid(unsafe_code)]
use durc::next::check;
use std::fs;
use std::process::Command;

#[test]
fn tuple_positions_infer_and_substitute_copy_type_parameters() {
    let source = r#"
        struct Pair<T>{Tuple<T,int> parts;}
        enum State<T>{Item(Tuple<int,T>),Empty}
        Tuple<T,int> ordered<T>(Tuple<int,T> reversed){return (reversed.1,reversed.0);}
        T first<T>(Tuple<T,int> pair){return pair.0;}
        T only<T>(Tuple<T> data){return data.0;}
        int main(){
            Pair<int> a=Pair<int>{parts:ordered((2,40))};
            State<int> s=State<int>::Item((a.parts.1,first(a.parts)));
            match(s){
                State<int>::Item(p)=>{return p.0+only((p.1,));},
                State<int>::Empty=>{return 0;}
            }
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    let dir = std::env::temp_dir().join(format!(
        "dur-generic-tuples-{}-{}",
        std::process::id(),
        std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()
    ));
    fs::create_dir(&dir).unwrap();
    let main = dir.join("main.dur");
    fs::write(&main,source).unwrap();
    let output=Command::new(env!("CARGO_BIN_EXE_dur-next")).arg("run").arg(&main).output().unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert!(output.status.success(), "{output:?}");
    assert_eq!(String::from_utf8_lossy(&output.stdout).replace("\r\n","\n"),"42\n");

    for (input, message) in [
        ("T same<T>(Tuple<T,T> pair){return pair.0;}int main(){return same((1,true));}","type mismatch"),
        ("T only<T>(Tuple<T> v){return v.0;} int main(){return only((1,2));}", "type mismatch"),
        ("struct Bad<T>{Tuple<T,own Bytes> data;} int main(){return 0;}", "bounded Copy shape"),
        ("struct Bad<T>{Tuple<T,Missing> data;} int main(){return 0;}", "bounded Copy shape"),
    ] {
        let error=check(input).unwrap_err();
        assert!(error.contains(message),"{error:?} lacked {message:?}");
    }
}
