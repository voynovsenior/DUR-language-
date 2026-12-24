use durc::next::genesis::{decode, lower, Op};
use durc::next::genesis_vm::{execute, Outcome, TrapKind};

const TREE: &str = "int choose(int x){int a=x+1;if(a<1){if(x==-2){return 9;}else{return 9223372036854775807+1;}}else{if(x==0){return 3;}else{return a;}}} int main(){return choose(0);}";

#[test]
fn nested_preorder_roundtrip_span_and_all_lazy_paths() {
    let m = lower(TREE).unwrap();
    let wire = m.encode();
    assert!(wire.starts_with("DURIR 4 i64-checked\n"));
    assert_eq!(decode(&wire).unwrap(), m);
    let choose = &m.functions[0];
    assert_eq!(choose.name, "choose");
    let (a, b) = choose.span;
    assert_eq!(&TREE[a as usize..b as usize], "a<1){if(x==-2){return 9;}else{return 9223372036854775807+1;}}else{if(x==0){return 3;}else{return a");
    assert_eq!(
        choose
            .ops
            .iter()
            .filter(|op| matches!(op, Op::BranchFalse(_)))
            .count(),
        3
    );
    for (x, value) in [(-2, 9), (0, 3), (8, 9)] {
        let run = execute(&m, "choose", &[x], 100, 100).unwrap();
        assert_eq!(run.outcome, Outcome::Value(value));
    }
    let Outcome::Trap(t) = execute(&m, "choose", &[-1], 100, 100).unwrap().outcome else {
        panic!()
    };
    assert_eq!(t.kind, TrapKind::Overflow);
}

const SMALL: &str = "const 1\nconst 0\ngt\nbrfalse 12\nconst 2\nconst 0\nlt\nbrfalse 10\nconst 3\nret\nconst 4\nret\nconst 5\nret\n";

fn wrap(ops: &str) -> String {
    format!("DURIR 4 i64-checked\nfn main 0 1\n{ops}end\n")
}

#[test]
fn interval_partition_admits_only_actual_else_target() {
    let mut m = decode(&wrap(SMALL)).unwrap();
    for (pc, expected) in [(3, 12), (7, 10)] {
        for t in (0..=15).chain(std::iter::once(usize::MAX)) {
            m.functions[0].ops[pc] = Op::BranchFalse(t);
            assert_eq!(m.validate().is_ok(), t == expected, "pc={pc} target={t}");
        }
        m.functions[0].ops[pc] = Op::BranchFalse(expected);
    }
    for (from, to) in [
        ("const 3\nret", "bind 0\nret"),
        ("const 3\nret", "const 3\nlt"),
        ("gt\nbrfalse", "add\nbrfalse"),
        ("const 4\nret", "ret\nret"),
        ("const 5\nret", "neg\nret"),
        ("const 5\nret", "const 5\nret\nconst 6"),
        ("const 5\nret", "const 5\nbind 0\nlocal 0\nret"),
        ("const 5\nret", "const 5\nconst 6\nret"),
    ] {
        assert!(decode(&wrap(&SMALL.replace(from, to))).is_err(), "{to}");
    }
}

#[test]
fn version_selects_max_per_function_not_total_branches() {
    let old = "int test(int x){if(x<1){return 1;}else{return 2;}} int main(){if(1<2){return test(1);}else{return 3;}}";
    let w = lower(old).unwrap().encode();
    assert!(w.starts_with("DURIR 3 "));
    assert_eq!(w, decode(&w).unwrap().encode());
    assert!(decode(&w.replacen("DURIR 3", "DURIR 4", 1)).is_err());
    assert!(decode(&wrap(SMALL).replacen("DURIR 4", "DURIR 3", 1)).is_err());
}

#[test]
fn depth_limit_and_no_locals_or_fallthrough_inside_arms() {
    fn chain(n: usize) -> String {
        let mut b = "return 7;".to_owned();
        for _ in 0..n {
            b = format!("if(1<2){{{b}}}else{{return 0;}}");
        }
        format!("int main(){{{b}}}")
    }
    let m = lower(&chain(16)).unwrap();
    assert_eq!(decode(&m.encode()).unwrap(), m);
    assert!(lower(&chain(17)).is_err());
    for bad in [
        "int x=1;return x;",
        "if(1<2){return 3;}return 4;",
        "return 3;return 4;",
        "if(1<2){return 1;}else{}",
    ] {
        assert!(lower(&format!(
            "int main(){{if(1<2){{if(3<4){{{bad}}}else{{return 3;}}}}else{{return 7;}}}}"
        ))
        .is_err());
    }
}

#[test]
fn raw_wire_depth_limit_is_independent_of_frontend() {
    fn append(ops: &mut Vec<Op>, levels: usize, right: bool) {
        if levels == 0 {
            ops.extend([Op::Const(42), Op::Ret]);
            return;
        }
        ops.extend([Op::Const(1), Op::Const(2), Op::Lt]);
        let pc = ops.len();
        ops.push(Op::BranchFalse(0));
        append(ops, if right { 0 } else { levels - 1 }, right);
        ops[pc] = Op::BranchFalse(ops.len());
        append(ops, if right { levels - 1 } else { 0 }, right);
    }
    for right in [true, false] {
        for levels in [2, 15, 16, 17, 32, 64] {
            let mut m = decode(&wrap(SMALL)).unwrap();
            let ops = &mut m.functions[0].ops;
            ops.clear();
            append(ops, levels, right);
            assert_eq!(m.validate().is_ok(), levels <= 16);
            assert_eq!(decode(&m.encode()).is_ok(), levels <= 16);
        }
    }
}

#[test]
fn current_lowering_matches_literal_legacy_goldens() {
    let source1 = "int main(){return 4;}";
    let source2 = "int main(){int a=4;return a;}";
    let source3 = "int main(){if(1<2){return 3;}else{return 4;}}";
    for (source,expected) in [
        (source1,"DURIR 1 i64-checked\nfn main 18 19\nconst 4\nend\n"),
        (source2,"DURIR 2 i64-checked\nfn main 26 27\nconst 4\nbind 0\nlocal 0\nend\n"),
        (source3,"DURIR 3 i64-checked\nfn main 14 42\nconst 1\nconst 2\nlt\nbrfalse 6\nconst 3\nret\nconst 4\nret\nend\n")
    ] {
        assert_eq!(lower(source).unwrap().encode(),expected);
        assert_eq!(decode(expected).unwrap().encode(),expected);
    }
}
