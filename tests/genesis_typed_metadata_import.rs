#![forbid(unsafe_code)]
use durc::next::{genesis, genesis_typed, genesis_typed_morph, genesis_typed_morph_import};

const SOURCE: &str = "bool flip(bool v){return !v;} int choose(bool v,int x){if(v){return x+1;}else{return 0;}} int main(){return choose(flip(false),41);}";

#[test]
fn unchanged_four_language_exports_recover_all_structure() {
    let m = genesis_typed::lower(SOURCE).unwrap();
    let ir = m.encode();
    for lang in ["c","rust","python","go"] {
        let text = genesis_typed_morph::emit(&m,lang).unwrap();
        let recovered = genesis_typed_morph_import::import_verified(&text,&ir,lang).unwrap();
        let again=genesis_typed::lower(&recovered).unwrap();
        assert_eq!(m.functions.len(),again.functions.len());
        for (lhs,rhs) in m.functions.iter().zip(&again.functions) {
            assert_eq!((&lhs.name,&lhs.params,lhs.ret,&lhs.ops),(&rhs.name,&rhs.params,rhs.ret,&rhs.ops));
        }
    }
}

#[test]
fn typed_metadata_import_refuses_every_target_edit_and_mismatched_sidecar() {
    let m=genesis_typed::lower(SOURCE).unwrap();
    let ir=m.encode();
    let different=genesis_typed::lower("int main(){return 0;}").unwrap().encode();
    let legacy=genesis::lower("int main(){return 0;}").unwrap().encode();
    for lang in ["c","rust","python","go"] {
        let text=genesis_typed_morph::emit(&m,lang).unwrap();
        for bad in [format!("{text}\n"),text.replacen("41","40",1),text[1..].to_string()] {
            assert!(genesis_typed_morph_import::import_verified(&bad,&ir,lang).is_err());
        }
        for bad in [&different,&legacy,&ir.trim_end().to_string()] {
            assert!(genesis_typed_morph_import::import_verified(&text,bad,lang).is_err());
        }
    }
    assert!(genesis_typed_morph_import::import_verified("","", "javascript").is_err());
}
