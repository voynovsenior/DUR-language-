#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_go::import_go,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"package main
func f(seed int64,b bool) int64 {
    var x int64=seed
    var y int64=20
    var flag bool=b
    for i:=int64(-2); i<int64(3); i++ {
        x^=i
        y+=i
        flag=!flag
        y+=1
    }
    y*=2
    if flag {return x^y} else {return x}
}
func empty() int64 {
    var x int64=21
    for i:=int64(5); i<int64(2); i++ {x=i}
    x*=2
    return x
}
func maxedge() int64 {
    var x int64=0
    for i:=int64(9223372036854775806); i<int64(9223372036854775807); i++ {x=i}
    return x
}
func minedge() int64 {
    var x int64=0
    for i:=int64(-9223372036854775808); i<int64(-9223372036854775806); i++ {x=i}
    return x
}
func full() int64 {
    var x int64=10
    for i:=int64(0); i<int64(32); i++ {x+=1}
    return x
}
func main() int64 {return full()}
"#;
#[test]
#[ignore = "requires actual Go compiler; explicit native differential gate"]
fn go_literal_range_native_ir_recovery_and_oracle() {
    let dur = import_go(SOURCE).unwrap();
    assert!(dur.contains("for(int i in -2..3)"));
    assert!(dur.contains("for(int i in 0..32)"));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE
        .replace("func main() int64", "func dur_fragment_main() int64")
        .replacen("package main\n", "package main\nimport \"fmt\"\n", 1);
    source.push_str("func main(){\n");
    let mut expected = String::new();
    for b in [false, true] {
        for seed in [i64::MIN, i64::MAX, -42, -1, 0, 1, 42] {
            let mut x = seed;
            for i in -2..3 {
                x ^= i;
            }
            let want = if b { x } else { x ^ 50 };
            let args = [vm::Value::Int(seed), vm::Value::Bool(b)];
            for m in [&module, &recovered] {
                assert_eq!(
                    vm::execute(m, "f", &args, 65_536, 0).unwrap().outcome,
                    vm::Outcome::Value(vm::Value::Int(want))
                );
            }
            source.push_str(&format!("fmt.Println(f({seed},{b}))\n"));
            expected.push_str(&format!("{want}\n"));
        }
    }
    for (name, want) in [
        ("empty", 42),
        ("maxedge", i64::MAX - 1),
        ("minedge", i64::MIN + 1),
        ("full", 42),
        ("main", 42),
    ] {
        for m in [&module, &recovered] {
            assert_eq!(
                vm::execute(m, name, &[], 65_536, 0).unwrap().outcome,
                vm::Outcome::Value(vm::Value::Int(want))
            );
        }
        let native_name = if name == "main" {
            "dur_fragment_main"
        } else {
            name
        };
        source.push_str(&format!("fmt.Println({native_name}())\n"));
        expected.push_str(&format!("{want}\n"));
    }
    source.push_str("}\n");
    let root = temp::reserve("typed-go-ranges");
    let file = root.join("native.go");
    fs::write(&file, source).unwrap();
    let exe = root.join(format!("native{}", std::env::consts::EXE_SUFFIX));
    let built = Command::new("go")
        .args(["build", "-trimpath", "-o"])
        .arg(&exe)
        .arg(&file)
        .env("GOTOOLCHAIN", "local")
        .env("GO111MODULE", "off")
        .env("GOPROXY", "off")
        .env("GOSUMDB", "off")
        .env(
            "GOCACHE",
            std::env::var_os("GOCACHE")
                .map(std::path::PathBuf::from)
                .unwrap_or_else(|| root.join("cache")),
        )
        .output()
        .unwrap();
    assert!(
        built.status.success(),
        "{}",
        String::from_utf8_lossy(&built.stderr)
    );
    let actual = Command::new(&exe).output().unwrap();
    assert!(
        actual.status.success(),
        "{}",
        String::from_utf8_lossy(&actual.stderr)
    );
    assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    fs::remove_dir_all(root).unwrap();
}
#[test]
fn go_literal_range_refusal_and_exact_iteration_witnesses() {
    for body in [
        "var x int64=0;for i:=int64(0);i<int64(33);i++{x+=1};return x",
        "var x int64=0;for i:=int64(-9223372036854775808);i<int64(9223372036854775807);i++{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<seed;i++{x+=1};return x",
        "var x int64=0;for i:=int64(1+2);i<int64(4);i++{x+=1};return x",
        "var x int64=0;for i:=0;i<int64(3);i++{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<=int64(3);i++{x+=1};return x",
        "var x int64=0;for i:=int64(3);i>int64(0);i--{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<int64(3);i+=1{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<int64(3);j++{x+=1};return x",
        "var x int64=9223372036854775806;for i:=int64(0);i<int64(2);i++{x+=1};x=0;return x",
        "var x int64=42;for i:=int64(-1);i<int64(1);i++{x/=i};return x",
        "var x int64=seed;for i:=int64(0);i<int64(2);i++{x+=i};return x",
        "var x int64=0;for i:=int64(0);i<int64(0);i++{x/=0};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{x+=1};return i",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{x+=i};var i int64=1;return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{i=1};return x",
        "var x int64=0;for seed:=int64(0);seed<int64(2);seed++{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{x+=1};for j:=int64(0);j<int64(2);j++{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{for j:=int64(0);j<int64(2);j++{x+=1}};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{break};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{var y int64=0;x+=y};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{if true{x+=1}else{x+=2}};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{return x};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++\n{x+=1};return x",
        "var x int64=0;for i:=int64(0);i<int64(2);i++{x+=1}return x",
        "var x int64=0;x++;return x",
        "x:=int64(1);return x",
    ] {
        let src=format!("package main\nfunc f(seed int64) int64{{{body}}}\nfunc main() int64{{return f(0)}}");
        assert!(import_go(&src).is_err(),"admitted unsupported range: {src}");
    }
    let safe="package main\nfunc main() int64{var x int64=0;for i:=int64(1);i<int64(7);i++{x+=i};x*=2;return x}";
    let m = ir::lower(&import_go(safe).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}
