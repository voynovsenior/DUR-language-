//! Bounded standalone interface compilation and check-only admission.
use super::ast::{Expr, Function, Program, Stmt, Type};
use super::{c_abi, module_scope, parse, project};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

const HEADER: &str = "DUR-PURE-SCALAR-INTERFACE-1";
const MAX_ARTIFACT: usize = 24 * 1024;
const MAX_SOURCE: usize = 64 * 1024;
const MAX_EXPORTS: usize = 64;
const MAX_PARAMS: usize = 8;
const MAX_MODULES: usize = 16;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Scalar {
    Int,
    Bool,
}
impl Scalar {
    fn parse(name: &str) -> Option<Self> {
        match name {
            "int" => Some(Self::Int),
            "bool" => Some(Self::Bool),
            _ => None,
        }
    }

    fn from_type(ty: &Type) -> Option<Self> {
        match ty {
            Type::Int => Some(Self::Int),
            Type::Bool => Some(Self::Bool),
            _ => None,
        }
    }

    fn name(self) -> &'static str {
        match self {
            Self::Int => "int",
            Self::Bool => "bool",
        }
    }
}

#[derive(PartialEq, Eq)]
struct Signature {
    result: Scalar,
    params: Vec<Scalar>,
}

#[derive(PartialEq, Eq)]
struct Interface {
    module: String,
    signatures: BTreeMap<String, Signature>,
}

fn word(name: &str) -> bool {
    name.as_bytes()
        .first()
        .is_some_and(|b| b.is_ascii_alphabetic() || *b == b'_')
        && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        && parse::scoped_identifier(name)
}

fn module_path(name: &str) -> bool {
    name.split('.').count() <= module_scope::MAX_PATH_PARTS && name.split('.').all(word)
}

fn input_file(path: &Path, max: usize) -> Result<String, String> {
    let read = || -> Result<String, String> {
        let metadata = fs::symlink_metadata(path).map_err(|e| e.to_string())?;
        if !metadata.is_file() || project::redirect(&metadata) {
            return Err("expected regular file (no symlinks or reparse points)".into());
        }
        let file = fs::File::open(path).map_err(|e| e.to_string())?;
        if metadata.len() > max as u64 {
            return Err(format!("file size limit ({max} bytes)"));
        }
        let mut bytes = Vec::new();
        file.take(max as u64 + 1)
            .read_to_end(&mut bytes)
            .map_err(|e| e.to_string())?;
        if bytes.len() > max {
            return Err(format!("file size limit ({max} bytes)"));
        }
        String::from_utf8(bytes).map_err(|_| "invalid UTF-8".into())
    };
    read().map_err(|why| format!("{}: {why}", path.display()))
}

impl Interface {
    fn parse(text: &str) -> Result<Self, String> {
        let mut lines = text
            .strip_suffix('\n')
            .ok_or("interface requires terminal LF")?
            .split('\n');
        if lines.next() != Some(HEADER) {
            return Err("unknown scalar interface version".into());
        }
        let module = lines
            .next()
            .filter(|s| module_path(s))
            .ok_or("invalid interface module path")?;
        let mut signatures = BTreeMap::new();
        let mut previous = "";
        for line in lines {
            if signatures.len() >= MAX_EXPORTS {
                return Err("interface export limit".into());
            }
            let mut fields = line.split(' ');
            let result = fields
                .next()
                .and_then(Scalar::parse)
                .ok_or("invalid interface result")?;
            let name = fields
                .next()
                .filter(|s| word(s) && *s != "main")
                .ok_or("invalid interface export name")?;
            if name <= previous {
                return Err("interface exports must be ordered and unique".into());
            }
            previous = name;
            let mut params = Vec::new();
            for param in fields {
                if params.len() >= MAX_PARAMS {
                    return Err("interface parameter limit".into());
                }
                params.push(Scalar::parse(param).ok_or("invalid interface parameter type")?);
            }
            signatures.insert(name.to_owned(), Signature { result, params });
        }
        if signatures.is_empty() {
            return Err("interface must have a public export".into());
        }
        Ok(Self {
            module: module.to_owned(),
            signatures,
        })
    }

    fn load(path: &Path) -> Result<Self, String> {
        Self::parse(&input_file(path, MAX_ARTIFACT)?)
            .map_err(|why| format!("{}: {why}", path.display()))
    }

    fn provider_aliases(&self) -> Result<BTreeMap<String, String>, String> {
        if self.module.len() > 128 {
            return Err("provider object module identity exceeds 128 bytes".into());
        }
        fn type_code(ty: Scalar) -> char {
            match ty {
                Scalar::Int => 'i',
                Scalar::Bool => 'b',
            }
        }
        use std::fmt::Write as _;
        let mut module = "m".to_owned();
        for byte in self.module.bytes() {
            write!(module, "{byte:02x}").unwrap();
        }
        Ok(self
            .signatures
            .iter()
            .map(|(name, sig)| {
                let mut symbol = format!("{module}_f");
                for byte in name.bytes() {
                    write!(symbol, "{byte:02x}").unwrap();
                }
                write!(symbol, "_r{}_p", type_code(sig.result)).unwrap();
                symbol.extend(sig.params.iter().copied().map(type_code));
                (name.clone(), symbol)
            })
            .collect())
    }

    fn format(&self) -> String {
        let mut text = format!("{HEADER}\n{}\n", self.module);
        for (name, signature) in &self.signatures {
            text.push_str(signature.result.name());
            text.push(' ');
            text.push_str(name);
            for param in &signature.params {
                text.push(' ');
                text.push_str(param.name());
            }
            text.push('\n');
        }
        text
    }

    // Only the explicit check-with-interfaces mode constructs these bodies.
    // The native paths never receive this map or link these stand-ins.
    fn declaration_source(&self) -> String {
        let mut text = format!("module {};\n", self.module);
        for (name, signature) in &self.signatures {
            text.push_str(&format!("pub pure {} {name}(", signature.result.name()));
            for (index, param) in signature.params.iter().enumerate() {
                if index > 0 {
                    text.push(',');
                }
                text.push_str(&format!("{} argument_{index}", param.name()));
            }
            text.push_str(match signature.result {
                Scalar::Int => ") {return 0;}\n",
                Scalar::Bool => ") {return false;}\n",
            });
        }
        text
    }
}

fn compile_provider(entry: &Path) -> Result<(Interface, Program), String> {
    let (module, body) = project::interface_provider_source(input_file(entry, MAX_SOURCE)?)?;
    if !module_path(&module) {
        return Err("invalid standalone interface module path".into());
    }
    let (mut program, exports) =
        parse::parse_unlinked_scoped(&body).map_err(|why| why.to_string())?;
    if program.functions.iter().any(|f| f.name == "main") {
        return Err("standalone interface provider cannot declare main".into());
    }
    if exports.is_empty() || exports.len() > MAX_EXPORTS {
        return Err("interface provider requires 1..=64 public functions".into());
    }
    let mut signatures = BTreeMap::new();
    for f in program
        .functions
        .iter()
        .filter(|f| exports.contains(&f.name))
    {
        if !f.pure || !word(&f.name) || !f.type_params.is_empty() || f.params.len() > MAX_PARAMS {
            return Err(format!("{}: interface exports must be pure nongeneric scalar functions with at most eight parameters", f.name));
        }
        let result = Scalar::from_type(&f.ret)
            .ok_or_else(|| format!("{}: non-scalar interface result", f.name))?;
        let params = f
            .params
            .iter()
            .map(|(ty, _)| {
                Scalar::from_type(ty)
                    .ok_or_else(|| format!("{}: non-scalar interface parameter", f.name))
            })
            .collect::<Result<Vec<_>, _>>()?;
        signatures.insert(f.name.clone(), Signature { result, params });
    }
    if signatures.len() != exports.len() {
        return Err("scalar interfaces can export only functions".into());
    }
    program.functions.push(Function {
        pure: true,
        name: "main".into(),
        type_params: Vec::new(),
        type_bounds: Vec::new(),
        bound_equalities: Vec::new(),
        has_concrete_projections: false,
        params: Vec::new(),
        ret: Type::Int,
        return_borrow: None,
        source_file: None,
        body: vec![Stmt::Return(Expr::Int(0), Default::default())],
    });
    let _verified = super::check_deterministic_program(&mut program)?;
    Ok((Interface { module, signatures }, program))
}

pub fn emit(entry: &Path) -> Result<String, String> {
    Ok(compile_provider(entry)?.0.format())
}

pub fn verify(entry: &Path, expected: &Path) -> Result<(), String> {
    let expected = Interface::load(expected)?;
    if compile_provider(entry)?.0 != expected {
        return Err(format!(
            "provider does not match expected interface for {}",
            expected.module
        ));
    }
    Ok(())
}

/// Emit the native ABI from the exact program that produced the checked contract.
pub fn emit_provider_object(
    provider: &Path,
    expected: &Path,
    namespace: &str,
) -> Result<(c_abi::CAbi, String, Vec<String>), String> {
    let expected = Interface::load(expected)?;
    let (found, program) = compile_provider(provider)?;
    if found != expected {
        return Err(format!(
            "provider does not match expected interface for {}",
            expected.module
        ));
    }
    let aliases = found.provider_aliases()?;
    let code = c_abi::emit_provider(&program, namespace, &aliases)?;
    let symbols = provider_symbols(&found, namespace)?;
    Ok((code, found.format(), symbols))
}

fn provider_symbols(interface: &Interface, namespace: &str) -> Result<Vec<String>, String> {
    let stem = c_abi::provider_stem(namespace)?;
    Ok(interface
        .provider_aliases()?
        .into_values()
        .map(|suffix| format!("{stem}_{suffix}"))
        .collect())
}

/// Compute the required native symbol inventory from a canonical trusted contract.
pub fn expected_provider_symbols(expected: &Path, namespace: &str) -> Result<Vec<String>, String> {
    provider_symbols(&Interface::load(expected)?, namespace)
}

/// Generate a checked executable and its isolated ABI bridge as separate Rust crates.
pub fn emit_consumer(
    entry: &Path,
    expected: &Path,
    namespace: &str,
) -> Result<(String, String), String> {
    let (consumer, bridge, _) =
        emit_consumer_set(entry, &[(expected.to_owned(), namespace.into())])?;
    Ok((consumer, bridge))
}

/// The inventory describes every external slot actually bound by this
/// source check, not every name advertised by an arbitrary ELF input.
pub fn emit_consumer_set(
    entry: &Path,
    providers: &[(PathBuf, String)],
) -> Result<(String, String, String), String> {
    if providers.is_empty() || providers.len() > MAX_MODULES {
        return Err("provide 1..=16 provider bindings".into());
    }
    let mut sources = BTreeMap::new();
    let mut bindings = BTreeMap::new();
    let mut inventory = BTreeSet::new();
    let mut names = BTreeSet::new();
    for (expected, namespace) in providers {
        let contract = Interface::load(expected)?;
        let stem = c_abi::provider_stem(namespace)?;
        if sources
            .insert(contract.module.clone(), contract.declaration_source())
            .is_some()
        {
            return Err(format!(
                "duplicate provider module binding for {}",
                contract.module
            ));
        }
        for (name, suffix) in contract.provider_aliases()? {
            let symbol = format!("{stem}_{suffix}");
            if !names.insert(symbol.clone())
                || bindings
                    .insert(
                        module_scope::symbol(&contract.module, &name),
                        symbol.clone(),
                    )
                    .is_some()
            {
                return Err("colliding provider exports in the linked program".into());
            }
            inventory.insert((contract.module.clone(), namespace.clone(), symbol));
        }
    }
    let mut program = project::load_with_interfaces(entry, sources)?;
    super::check_program(&mut program).map_err(|why| why.message)?;
    super::deterministic::check(&program)
        .map_err(|why| format!("provider consumer profile: {why}"))?;
    let (consumer, bridge) =
        super::scalar_ir::compile_with_provider(&program, &bindings)?.emit_provider_rust()?;
    let mut report = "DUR-PROVIDER-BINDINGS-1\n".to_owned();
    for (module, namespace, symbol) in inventory {
        use std::fmt::Write as _;
        writeln!(report, "{module}\t{namespace}\t{symbol}").unwrap();
    }
    Ok((consumer, bridge, report))
}

pub fn check(entry: &Path, pairs: &[PathBuf]) -> Result<(), String> {
    if pairs.is_empty() || pairs.len() > 2 * MAX_MODULES || !pairs.len().is_multiple_of(2) {
        return Err("provide 1..=16 expected/supplied interface file pairs".into());
    }
    let mut sources = BTreeMap::new();
    for [contract_path, supplied_path] in pairs.as_chunks::<2>().0 {
        let contract = Interface::load(contract_path)?;
        let supplied = Interface::load(supplied_path)?;
        if supplied != contract {
            return Err(format!(
                "supplied interface does not match expected interface for {}",
                contract.module
            ));
        }
        let declaration = supplied.declaration_source();
        if sources
            .insert(supplied.module.clone(), declaration)
            .is_some()
        {
            return Err(format!(
                "duplicate interface binding for {}",
                supplied.module
            ));
        }
    }
    let mut program = project::load_with_interfaces(entry, sources)?;
    super::check_program(&mut program).map_err(|failure| failure.message)
}
