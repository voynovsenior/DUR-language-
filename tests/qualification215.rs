#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;

const TEMPLATE: &[&str] = &[
    "enum E{One}int main(){E v=E@One;match(v){E::One=>{return 42;}}}",
    "enum E<T>{One(T)}int main(){E<int> v=E<int>@One(42);match(v){E<int>::One(n)=>{return n;}}}",
    "int main(){Option<int> v=Option<int>@Some(42);match(v){Option::Some(x)=>{return x;},Option::None=>{return 0;}}}",
    "enum E{One}int main(){E v=E::One;match(v){E@One=>{return 42;}}}",
    "T identity<T>(T value){return value;}int main(){return identity@<int>(42);}",
    "trait A{static int two(Self x);}impl A for int{static int two(int x){return x;}}int main(){return A@int::two(42);}",
    "trait A{static int two(Self x);}impl A for int{static int two(int x){return x;}}int main(){return A::auto@two(42);}",
    "trait A{type O;static Self@O two(Self x);}impl A for int{type O=int;static int two(int x){return x;}}int main(){return A::int::two(42);}",
    "trait A{type O;}impl A for int{type O=int;}<int as A>@O helper(){return 42;}int main(){return helper();}",
    "int main(){match(cast<uint8>(-1)){Result::Ok(_)=>{return 0;},Result::Err(e)=>{if(e==CastError@OutOfRange){return 42;}return 0;}}}",
];

#[test]
fn qualification_requires_adjacent_original_bytes_across_ordinary_forms() {
    let dir = temp_dir::reserve("dur-qualification");
    let entry = dir.join("main.dur");
    fs::write(dir.join("dur.project"), "name = p\nversion = 1.0.0\nentry = main.dur\n").unwrap();

    for template in TEMPLATE {
        for spelling in ["::", " /* π before */ :: /* π after */ "] {
            let code = template.replace('@', spelling);
            fs::write(&entry, &code).unwrap();
            let direct = durc::next::check_json_file(&entry);
            assert!(direct.1, "{code}: {direct:?}");
            assert_eq!(durc::next::check_json_package(&dir), direct, "{code}");
        }
        let before = "/* 🦀 */\r\n";
        for spelling in [": :", ":\t:", ":/* π */:", ":// 🦀\r\n:"] {
            let code = format!("{before}{}", template.replace('@', spelling));
            let offset = before.len() + template.find('@').unwrap() + spelling.len() - 1;
            fs::write(&entry, &code).unwrap();
            let refused = durc::next::check_json_file(&entry);
            assert!(!refused.1 && refused.0.contains(r#""code":"DUR-E-LOAD""#), "{code}: {refused:?}");
            assert!(refused.0.contains("qualification '::' must use adjacent colons"), "{code}: {refused:?}");
            assert!(
                refused.0.contains(&format!(
                    r#""primary":{{"file":"main.dur","start":{offset},"end":{}}}"#,
                    offset + 1,
                )),
                "{code}: {refused:?}"
            );
            assert_eq!(durc::next::check_json_package(&dir), refused, "{code}");
            assert_eq!(durc::next::check_json_overlay(&entry, code.as_bytes()), refused, "{code}");
        }
    }
    fs::remove_dir_all(dir).unwrap();
}
