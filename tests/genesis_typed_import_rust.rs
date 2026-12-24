use durc::next::{
    genesis_typed as ir, genesis_typed_import_rust::import_rust, genesis_typed_vm as vm,
};

#[test]
fn bool_signatures_locals_and_equality() {
    let source = "fn inv(x:bool)->bool{!x}
fn eq(a:bool,b:bool)->bool{return a == b;}
fn mixed(x:i64,b:bool)->i64 { let same:bool = eq(inv(b), false); if same { x } else { -42i64 } }
fn main()->i64 { mixed(42i64,true) }";
    let dur = import_rust(source).unwrap();
    let module = ir::lower(&dur).unwrap();
    assert_eq!(
        module
            .functions
            .iter()
            .find(|f| f.name == "inv")
            .unwrap()
            .ops,
        [ir::Op::Arg(0), ir::Op::Not, ir::Op::Ret]
    );
    assert_eq!(
        module
            .functions
            .iter()
            .find(|f| f.name == "eq")
            .unwrap()
            .ops,
        [ir::Op::Arg(0), ir::Op::Arg(1), ir::Op::Eq, ir::Op::Ret]
    );
    assert_eq!(ir::decode(&module.encode()).unwrap(), module);
    assert_eq!(import_rust(source).unwrap(), dur);
    let r = vm::execute(&module, "main", &[], 65536, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    for b in [true, false] {
        for a in [true, false] {
            let r = vm::execute(
                &module,
                "eq",
                &[vm::Value::Bool(a), vm::Value::Bool(b)],
                65536,
                0,
            )
            .unwrap();
            assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Bool(a == b)));
        }
        let r = vm::execute(
            &module,
            "mixed",
            &[vm::Value::Int(i64::MIN), vm::Value::Bool(b)],
            65536,
            0,
        )
        .unwrap();
        assert_eq!(
            r.outcome,
            vm::Outcome::Value(vm::Value::Int(if b { i64::MIN } else { -42 }))
        );
    }
}

#[test]
fn typed_rust_refuses_unproven_or_nonrust_constructs() {
    for s in [
        "fn main()->i64{1}",
        "fn main()->i64{true}",
        "fn main()->i64{if 1i64{1i64}else{0i64}}",
        "fn main()->i64{!1i64}",
        "fn main()->i64{if true == 0i64{1i64}else{0i64}}",
        "fn main()->i64{if true == true == false{1i64}else{0i64}}",
        "fn main()->i64{if false && true{1i64}else{0i64}}",
        "fn main()->i64{1i64+2i64}",
        "fn main()->i64{1i64.checked_add(2i64).unwrap()}",
        "fn main()->i64{let b = true; if b{1i64}else{0i64}}",
        "fn main()->i64{let mut b:bool=true; if b{1i64}else{0i64}}",
        "fn main()->i64{let b:bool=b; if b{1i64}else{0i64}}",
        "fn main()->i64{let b:bool=true; let b:bool=false; if b{1i64}else{0i64}}",
        "fn main()->i64{if true{1i64}else{missing()}}",
        "fn main()->i64{if true{1i64}else{2i64};}",
        "fn main()->i64{main()}",
        "fn main()->i64{unsafe{42i64}}",
        "pub fn main()->i64{42i64}",
        "fn main()->i64{42i64}\nfn unused(x:u64)->bool{true}",
        "fn main()->i64{42i64}\nfn unused(x:bool)->bool{!1i64}",
        "fn main()->i64{42i64}\nfn type(x:bool)->bool{x}",
        "fn main()->i64{9223372036854775808i64}",
        "fn main()->i64{let b:bool=true; 42i64}\nfn b()->bool{true}",
        "fn main()->i64{if true{42i64}else{0i64}} garbage",
    ] {
        assert!(import_rust(s).is_err(), "accepted {s}");
    }
}

#[test]
fn exact_i64_boundaries_and_resource_guards() {
    for s in [
        "fn main()->i64{-9223372036854775808i64}",
        "fn main()->i64{9223372036854775807i64}",
        "fn main()->i64{if (true != false) == true{1i64}else{0i64}}",
    ] {
        assert!(import_rust(s).is_ok(), "{s}");
    }
    for s in [
        format!(
            "fn main()->i64{{if {}true{{1i64}}else{{0i64}}}}",
            "!".repeat(33)
        ),
        format!(
            "fn main()->i64{{{}42i64{}}}",
            "(".repeat(33),
            ")".repeat(33)
        ),
        " ".repeat(65537),
        format!("fn main()->i64{{42i64}} {}", "x ".repeat(8200)),
    ] {
        assert!(import_rust(&s).is_err());
    }
}
