use durc::next::genesis_typed_import_js::import_js;
const MAIN: &str = "/** @returns {bigint} */ function main(){return 42n;}";
#[test]
fn exact_literals_and_js_operator_precedence() {
    let source=format!("/** @param {{bigint}} a @param {{bigint}} b @returns {{bigint}} */ function bits(a,b){{return ~a ^ b & 255n;}} {MAIN}");
    let generated = import_js(&source).unwrap();
    assert!(generated.contains("bits"));
    assert!(generated.contains("& 255"));
    assert!(generated.contains("^ (-1)"));
    assert!(
        import_js("/** @returns {bigint} */ function main(){return -9223372036854775808n;}")
            .is_ok()
    );
}
#[test]
fn strict_types_no_asi_or_js_coercion() {
    for (r, expr) in [
        ("boolean", "!a"),
        ("boolean", "a == 0n"),
        ("boolean", "a & 1n === 1n"),
        ("boolean", "a === true"),
        ("bigint", "a+1n"),
        ("bigint", "a--1n"),
        ("bigint", "a >>> 1n"),
        ("bigint", "~true"),
        ("bigint", "1"),
        ("bigint", "9223372036854775808n"),
        ("bigint", "1n << -1n"),
    ] {
        let source=format!("/** @param {{bigint}} a @returns {{{r}}} */ function probe(a){{return {expr};}} {MAIN}");
        assert!(import_js(&source).is_err(), "{source}");
    }
    for sep in ["\n", "\r", " //x\n"] {
        assert!(import_js(&format!(
            "/** @returns {{bigint}} */ function main(){{return{sep}42n;}}"
        ))
        .is_err());
    }
}
#[test]
fn mutable_witnesses_join_and_variable_scope() {
    let source=format!("/** @param {{boolean}} flag @param {{bigint}} x @returns {{bigint}} */ function probe(flag,x){{/** @type {{bigint}} */ let y=x; if(flag){{y ^= 3n;}}else{{y &= -1n;}}return y;}} {MAIN}");
    assert!(import_js(&source).is_ok());
    let bad = source.replace("return y;", "return y+1n;");
    assert!(import_js(&bad).is_err());
    assert!(import_js(&source.replace("flag,x)", "x,flag)")).is_err());
}
