use durc::next::genesis_typed::{decode, lower, Module, Op, ScalarType};
use ScalarType::{Bool, Int};

fn wire(ops: &str) -> String {
    format!("DURIR 8 i64-bool-checked\nfn main 0 1 i64\n{ops}end\n")
}

#[test]
fn typed_function_params_returns_locals_and_wire() {
    let source="bool inv(bool x){return !x;} int main(){bool b=inv(false);if(b){return 42;}else{return 0;}}";
    let m = lower(source).unwrap();
    assert_eq!(m.functions[0].name, "inv");
    assert_eq!(m.functions[0].params, [("x".into(), Bool)]);
    assert_eq!(m.functions[0].ret, Bool);
    assert_eq!(m.functions[0].ops, [Op::Arg(0), Op::Not, Op::Ret]);
    assert_eq!(m.functions[1].ret, Int);
    assert_eq!(
        m.functions[1].ops,
        [
            Op::Bool(false),
            Op::Call(0),
            Op::Bind(0),
            Op::Local(0),
            Op::BranchFalse(7),
            Op::Const(42),
            Op::Ret,
            Op::Const(0),
            Op::Ret
        ]
    );
    let w = m.encode();
    assert!(w.starts_with("DURIR 8 i64-bool-checked\n"));
    assert!(w.contains("bool false\n"));
    assert!(w.contains("bool x:bool\n"));
    assert_eq!(decode(&w).unwrap(), m);
    assert_eq!(lower(source).unwrap().encode(), w);
    assert!(durc::next::genesis::decode(&w).is_err());
    assert!(durc::next::genesis::lower(source).is_err());
    let not_condition = lower("int main(){if(!true){return 1;}else{return 2;}}").unwrap();
    assert_eq!(
        not_condition.functions[0].ops,
        [
            Op::Bool(true),
            Op::Not,
            Op::BranchFalse(5),
            Op::Const(1),
            Op::Ret,
            Op::Const(2),
            Op::Ret
        ]
    );
    let bool_eq=lower("bool equal(bool a,bool b){return a==b;} bool less(int a,int b){return a<b;} int main(){return 0;}").unwrap();
    assert_eq!(
        bool_eq.functions[0].ops,
        [Op::Arg(0), Op::Arg(1), Op::Eq, Op::Ret]
    );
    assert_eq!(
        bool_eq.functions[1].ops,
        [Op::Arg(0), Op::Arg(1), Op::Lt, Op::Ret]
    );
}

#[test]
fn exact_typed_wire_requires_explicit_returns_and_canonical_tags() {
    let w = wire("const 42\nret\n");
    let m = decode(&w).unwrap();
    assert_eq!(m.encode(), w);
    assert_eq!(m.functions[0].ret, Int);
    for text in [
        w.replacen("DURIR 8", "DURIR 7", 1),
        w.replace("i64\n", "int\n"),
        w.replace("const 42", "const +42"),
        w.replace("const 42", "const 042"),
        w.replace("ret\n", ""),
        w.replace("fn main 0 1 i64", "fn main 0 1 bool"),
        w.replace("fn main 0 1 i64", "fn main 0 1 i64 a:bool"),
        w.trim_end().into(),
    ] {
        assert!(decode(&text).is_err(), "{text:?}");
    }
}

#[test]
fn typed_stack_and_terminal_shape_reject_malformed_wire() {
    for ops in [
        "bool true\nret\n",
        "const 1\nnot\nret\n",
        "bool false\nneg\nret\n",
        "const 1\nbool false\nadd\nret\n",
        "const 1\nbool true\neq\nbrfalse 6\nconst 0\nret\nconst 1\nret\n",
        "bool true\nbool false\nlt\nbrfalse 6\nconst 0\nret\nconst 1\nret\n",
        "const 1\nbrfalse 4\nconst 0\nret\nconst 1\nret\n",
        "const 1\nbool true\nbrfalse 5\nconst 0\nret\nconst 1\nret\n",
        "bool true\nbrfalse 5\nconst 0\nbind 0\nret\nconst 1\nret\n",
        "bool true\nbrfalse 0\nconst 0\nret\nconst 1\nret\n",
        "bool true\nbrfalse 999999999\nconst 0\nret\nconst 1\nret\n",
        "bool true\nbrfalse 3\nret\nconst 1\nret\n",
        "bool true\nbrfalse 4\nconst 0\nret\nconst 1\nret\nconst 2\n",
        "local 0\nret\n",
        "bool 1\nret\n",
        "arg 0\nret\n",
    ] {
        assert!(decode(&wire(ops)).is_err(), "{ops}");
    }
    let typed="DURIR 8 i64-bool-checked\nfn helper 0 1 bool x:bool\narg 0\nret\nfn main 1 2 i64\nbool true\ncall 0\nbrfalse 5\nconst 1\nret\nconst 0\nret\nend\n";
    // Deliberately omit the first end: grammar must reject.
    assert!(decode(typed).is_err());
    let valid = typed.replace("arg 0\nret\nfn", "arg 0\nret\nend\nfn");
    assert!(decode(&valid).is_ok());
    for bad in [
        valid.replace("bool true\ncall", "const 1\ncall"),
        valid.replace("call 0", "call 1"),
        valid.replace("arg 0\nret\nend", "arg 0\ncall 0\nret\nend"),
        valid.replace("x:bool", "x:i64"),
        valid.replace("x:bool", "main:bool"),
        valid.replace("x:bool", "x:bool x:bool"),
    ] {
        assert!(decode(&bad).is_err(), "{bad}");
    }
}

#[test]
fn source_conditions_lazy_and_unsupported_types_fail_closed() {
    let m=lower("bool pred(int x){return x<0;} int main(){bool b=false;if(!(b&&pred(0))||pred(2)){return 3;}else{return 4;}}").unwrap();
    assert!(
        m.functions[0]
            .ops
            .iter()
            .filter(|op| matches!(op, Op::BranchFalse(_)))
            .count()
            >= 3
    );
    assert_eq!(decode(&m.encode()).unwrap(), m);
    for source in [
        "int main(){if(1){return 1;}else{return 0;}}",
        "int main(){return true;}",
        "bool main(){return true;}",
        "bool bad(bool a,bool b){return a<b;} int main(){return 0;}",
        "bool bad(int a,bool b){return a==b;} int main(){return 0;}",
        "bool bad(bool a,bool b){return (a&&b)==true;} int main(){return 0;}",
        "int main(){bool b=true||false;return 0;}",
        "int main(){mut bool b=false;if(true){b=true;return 0;}else{return 0;}}",
        "int main(){if(true){bool b=true;return 1;}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){return id(1);}",
        "int main(){while(true){return 1;}return 0;}",
        "uint64 unused(uint64 x){return x;} int main(){return 0;}",
    ] {
        assert!(lower(source).is_err(), "{source}");
    }
}

#[test]
fn raw_tree_depth_and_call_budget_are_bounded() {
    fn append(ops: &mut Vec<Op>, levels: usize, right: bool) {
        if levels == 0 {
            ops.extend([Op::Const(42), Op::Ret]);
            return;
        }
        ops.push(Op::Bool(true));
        let p = ops.len();
        ops.push(Op::BranchFalse(0));
        append(ops, if right { 0 } else { levels - 1 }, right);
        ops[p] = Op::BranchFalse(ops.len());
        append(ops, if right { levels - 1 } else { 0 }, right);
    }
    for right in [true, false] {
        for depth in [1, 16, 17, 32] {
            let mut m: Module = decode(&wire("const 0\nret\n")).unwrap();
            m.functions[0].ops.clear();
            append(&mut m.functions[0].ops, depth, right);
            assert_eq!(m.validate().is_ok(), depth <= 16);
            assert_eq!(decode(&m.encode()).is_ok(), depth <= 16);
        }
    }
    let mut huge = String::from("DURIR 8 i64-bool-checked\nfn a00 0 1 i64\nconst 1\nret\nend\n");
    for i in 1..16 {
        huge.push_str(&format!(
            "fn a{i:02} 0 1 i64\ncall {}\ncall {}\nadd\nret\nend\n",
            i - 1,
            i - 1
        ));
    }
    huge.push_str("fn main 0 1 i64\nconst 0\nret\nend\n");
    assert!(decode(&huge).is_err());
    assert!(decode(&wire(
        &("const 0\n".to_owned() + &"neg\n".repeat(4096) + "ret\n")
    ))
    .is_err());
}
