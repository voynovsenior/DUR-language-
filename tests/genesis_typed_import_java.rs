use durc::next::genesis_typed_import_js::import_java;
fn wrap(body: &str) -> String {
    format!("public final class Program {{ public static long main() {{ {body} }} }}")
}
#[test]
fn exact_java_literals_primitive_types_and_linebreak() {
    assert!(import_java(&wrap("return\n42L;")).is_ok());
    assert!(import_java(&wrap("return -9223372036854775808L;")).is_ok());
    assert!(import_java(&wrap("final long a=-15L; long x=a/4L; x<<=1L; return x;")).is_ok());
    assert!(import_java("public final class Program { public static long bits(long a,long b){return ~a ^ b & 255L;} public static boolean cmp(boolean a,boolean b){return !a==b;} public static long main(){return 42L;} }").is_ok());
}
#[test]
fn rejects_java_wrapping_coercions_and_unicode_preprocessing() {
    for s in [
        "return 9223372036854775807L+1L;",
        "return -9223372036854775808L/-1L;",
        "return 2L<<64L;",
        "return 2L<<-1L;",
        "return 42;",
        "return 01L;",
        "return 0x42L;",
        "return 42n;",
        "return ~true;",
        "return 2L >>> 1L;",
        "return /* hidden */42L;",
        "// \\u000areturn 1L;\nreturn 42L;",
        "return\x00 42L;",
        "Long x=42L; return x;",
    ] {
        assert!(import_java(&wrap(s)).is_err(), "{s}");
    }
    for s in ["public final class Program{public static long goto(){return 0L;}public static long main(){return 42L;}}","public final class Program{public static long wait(){return 0L;}public static long main(){return 42L;}}","public final class Program{public static long f(long x){return x+1L;}public static long main(){return 42L;}}"]{assert!(import_java(s).is_err());}
}
#[test]
fn checked_mutable_witnesses_and_root_join() {
    let source="public final class Program{public static long probe(boolean flag,long a){long x=a;if(flag){x ^=3L;}else{x&=-1L;}return x;}public static long main(){return 42L;}}";
    assert!(import_java(source).is_ok());
    assert!(import_java(&source.replace("return x;", "return x+1L;")).is_err());
}
