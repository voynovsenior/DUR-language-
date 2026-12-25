use durc::next::genesis_typed_import_js::import_typescript;
const MAIN: &str = "export function main():bigint{return 42n;}";
#[test]
fn exact_ts_annotations_and_precedence() {
    let source =
        format!("export function bits(a:bigint,b:bigint):bigint{{return ~a ^ b & 255n;}} {MAIN}");
    assert!(import_typescript(&source).is_ok());
    assert!(import_typescript("function main():bigint{return -9223372036854775808n;}").is_ok());
    assert!(import_typescript(
        "function main():bigint{const a:bigint=-15n;let x:bigint=a/4n;x<<=1n;return x;}"
    )
    .is_ok());
}
#[test]
fn strict_types_no_asi_or_coercion() {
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
        ("bigint", "a as bigint"),
    ] {
        let s = format!("function probe(a:bigint):{r}{{return {expr};}} {MAIN}");
        assert!(import_typescript(&s).is_err(), "{s}");
    }
    for ty in ["any", "number", "unknown", "bigint|boolean", "BigInt"] {
        assert!(import_typescript(&format!(
            "function probe(a:{ty}):bigint{{return 1n;}} {MAIN}"
        ))
        .is_err());
    }
    for sep in ["\n", "\r", " //x\n"] {
        assert!(import_typescript(&format!("function main():bigint{{return{sep}42n;}}")).is_err());
    }
}
#[test]
fn mutable_witnesses_and_root_join() {
    let s=format!("function probe(flag:boolean,x:bigint):bigint{{let y:bigint=x;if(flag){{y ^=3n;}}else{{y &= -1n;}}return y;}} {MAIN}");
    assert!(import_typescript(&s).is_ok());
    assert!(import_typescript(&s.replace("return y;", "return y+1n;")).is_err());
    assert!(import_typescript(&s.replace("y:bigint=x", "y=x")).is_err());
}
