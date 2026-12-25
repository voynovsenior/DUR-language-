//! Experimental typed native compiler. The original DUR0 pipeline remains unchanged.

mod associated;
mod ast;
mod builtins;
mod c_abi;
pub use c_abi::CAbi;
mod check;
mod constant;
mod deterministic;
mod diagnostics;
mod effects;
mod emit;
mod format;
pub use format::format_source;
mod generic_records;
mod import_graph;
mod inference;
mod interfaces;
pub use interfaces::{
    check as check_with_interfaces, emit as emit_interface,
    emit_consumer as emit_provider_consumer, emit_consumer_set as emit_provider_consumer_set,
    emit_provider_object, expected_provider_symbols, verify as verify_interface,
};
mod manifest;
mod module_scope;
mod overlays;
mod ownership;
mod parse;
mod project;
mod scalar_ir;

// Opt-in DUR 3.0 Genesis experiment; the 2.1.5 routes remain unchanged.
pub mod genesis;
pub mod genesis_morph;
pub mod genesis_go;
pub mod genesis_llvm;
pub mod genesis_recover;
pub mod genesis_morph_import;
pub mod genesis_python;
pub mod genesis_vm;
pub mod genesis_shield;
pub mod genesis_import_c;
pub mod genesis_import_python;
pub mod genesis_import_rust;
mod genesis_import_shift;
pub mod genesis_chain;
pub mod genesis_project;
pub mod genesis_typed;
mod genesis_typed_match;
mod genesis_typed_comptime;
mod genesis_typed_scope;
mod genesis_typed_dynamic_range;
mod genesis_typed_local_loans;
pub mod genesis_typed_vm;
pub mod genesis_typed_parallel;
pub mod genesis_typed_flow;
pub mod genesis_typed_async;
pub mod genesis_typed_aux;
pub mod genesis_typed_morph;
mod genesis_typed_wat;
pub mod genesis_typed_morph_import;
pub mod genesis_typed_import_c;
pub mod genesis_typed_import_rust;
pub mod genesis_typed_import_python;
pub mod genesis_typed_import_go;
pub mod genesis_typed_import_js;
pub mod genesis_typed_import_kotlin;
pub mod genesis_typed_import_csharp;
pub mod genesis_typed_import_swift;
pub mod genesis_typed_import_zig;
pub mod genesis_typed_import_cpp;
pub mod genesis_typed_import_wat;
mod genesis_typed_specialize;
mod genesis_typed_trait;
mod genesis_typed_tuple;
mod genesis_typed_record;
mod genesis_typed_array;
mod genesis_typed_mutation;
mod genesis_typed_join;
mod genesis_typed_loop;
mod genesis_typed_enum;
pub mod genesis_typed_llvm;

use diagnostics::{Failure, Stage};
use std::path::Path;

fn check_types(program: &mut ast::Program) -> Result<(), Failure> {
    let mut primary = None;
    let inferred = check::infer_types(program, &mut primary).map_err(|message| {
        let mut failure = Stage::Type.failure(message);
        failure.primary = primary;
        failure
    })?;
    inference::apply(program, inferred).map_err(|message| Stage::Type.failure(message))?;
    Ok(())
}

fn check_ownership(program: &ast::Program) -> Result<(), Failure> {
    ownership::check(program).map_err(|error| {
        let mut failure = Stage::Ownership.failure(error.message);
        failure.locations = error.locations;
        failure
    })
}

fn check_program(program: &mut ast::Program) -> Result<(), Failure> {
    check_types(program)?;
    check_ownership(program)
}

/// Parse, resolve and type-check the supported DUR Next subset.
pub fn check(source: &str) -> Result<(), String> {
    let mut program = parse::parse(source)?;
    check_program(&mut program).map_err(|failure| failure.message)
}

/// Emit restricted safe Rust source after checking the DUR program.
pub fn emit_rust(source: &str) -> Result<String, String> {
    let mut program = parse::parse(source)?;
    check_program(&mut program).map_err(|failure| failure.message)?;
    emit::emit(&program)
}

/// Validate the opt-in deterministic scalar profile without compiling or
/// executing the program.
pub fn check_deterministic(source: &str) -> Result<(), String> {
    check_deterministic_program(&mut parse::parse(source)?).map(|_| ())
}

/// Validate the deterministic scalar profile against the whole local project.
pub fn check_deterministic_file(entry: &Path) -> Result<(), String> {
    check_deterministic_program(&mut project::load(entry)?).map(|_| ())
}

/// Emit the exact typed program accepted by the deterministic scalar profile.
/// Loading, type checking and admission happen before any backend invocation.
pub fn emit_deterministic_rust_file(entry: &Path) -> Result<String, String> {
    let mut program = project::load(entry)?;
    Ok(check_deterministic_program(&mut program)?.emit_rust())
}

/// Emit the bounded verified integer subset as GNU x86-64 Linux assembly.
pub fn emit_direct_x86_64_linux_file(entry: &Path) -> Result<String, String> {
    let mut program = project::load(entry)?;
    check_deterministic_program(&mut program)?.emit_direct_x86_64_linux()
}

/// Emit the bounded verified integer subset as standalone portable C11.
pub fn emit_direct_c11_file(entry: &Path) -> Result<String, String> {
    let mut program = project::load(entry)?;
    check_deterministic_program(&mut program)?.emit_direct_c11()
}

fn check_deterministic_program(
    program: &mut ast::Program,
) -> Result<scalar_ir::VerifiedProgram, String> {
    verified_deterministic_program(program).map_err(|failure| failure.message)
}

fn verified_deterministic_program(
    program: &mut ast::Program,
) -> Result<scalar_ir::VerifiedProgram, Failure> {
    check_program(program)?;
    deterministic::check(program)
        .map_err(|message| Stage::Profile.failure(format!("deterministic profile: {message}")))?;
    scalar_ir::compile(program)
        .map_err(|message| Stage::Profile.failure(format!("deterministic control flow: {message}")))
}

fn check_deterministic_file_with_stage(entry: &Path) -> Result<(), Failure> {
    let mut program = project::load_diagnostic(entry).map_err(project::LoadError::diagnostic)?;
    verified_deterministic_program(&mut program).map(|_| ())
}

/// Report deterministic profile admission through the native JSON diagnostic format.
pub fn check_deterministic_json_file(entry: &Path) -> (String, bool) {
    diagnostics::check_report(check_deterministic_file_with_stage(entry))
}

/// Validate a local package and the deterministic profile without a host toolchain.
pub fn check_deterministic_json_package(directory: &Path) -> (String, bool) {
    diagnostics::check_report(
        package_entry(directory)
            .map_err(|message| Stage::Project.failure(message))
            .and_then(|entry| check_deterministic_file_with_stage(&entry)),
    )
}

/// Check the DUR front-end rules for a bounded, local multi-file project.
/// Includes the DUR byte-loan analysis; no host compiler or backend needed.
pub fn check_file(entry: &Path) -> Result<(), String> {
    check_file_with_stage(entry).map_err(Failure::human)
}

fn check_file_with_stage(entry: &Path) -> Result<(), Failure> {
    let mut program = project::load_diagnostic(entry).map_err(project::LoadError::diagnostic)?;
    check_program(&mut program)
}

/// Maximum byte count for one explicitly framed project overlay request.
pub const MAX_PROJECT_OVERLAY_FRAME_BYTES: usize = overlays::MAX_FRAME_BYTES;

/// Per-request work in a long-lived syntax-cache session.
pub use project::CheckCacheStats;

/// Toolchain-free local checking with an in-memory cache of unlinked syntax.
/// Each request reloads source and validates path and import policy. Exact
/// unchanged inputs can reuse the previous linked-and-checked report.
/// Nothing is written to the project or cache disk.
#[derive(Default)]
pub struct CheckSession {
    syntax: project::ParseCache,
    last_report: Option<(String, bool)>,
}

impl CheckSession {
    /// Return the ordinary check-json report and cache counters for this request.
    pub fn check_json(&mut self, entry: &Path) -> ((String, bool), CheckCacheStats) {
        self.check_buffers(entry, overlays::Buffers::new())
    }

    /// Check one complete project overlay frame in this local syntax session.
    pub fn check_project_overlays_json(
        &mut self,
        entry: &Path,
        input: impl std::io::Read,
    ) -> ((String, bool), CheckCacheStats) {
        match overlays::read(input) {
            Ok(buffers) => self.check_buffers(entry, buffers),
            Err(message) => {
                *self = Self::default();
                (diagnostics::check_report(Err(Stage::Load.failure(message))), CheckCacheStats::default())
            }
        }
    }

    fn check_buffers(
        &mut self,
        entry: &Path,
        buffers: overlays::Buffers,
    ) -> ((String, bool), CheckCacheStats) {
        let (program, stats) = project::load_cached_overlays(entry, &mut self.syntax, buffers);
        let report = match program {
            Ok(Some(mut program)) => {
                let report = diagnostics::check_report(check_program(&mut program));
                self.last_report = Some(report.clone());
                report
            }
            Ok(None) => self.last_report.clone().expect("previous completed check"),
            Err(why) => {
                self.last_report = None;
                diagnostics::check_report(Err(why.diagnostic()))
            }
        };
        (report, stats)
    }
}

/// Emit safe Rust for a fully resolved local project.
pub fn emit_rust_file(entry: &Path) -> Result<String, String> {
    let mut program = project::load(entry)?;
    check_program(&mut program).map_err(|failure| failure.message)?;
    emit::emit(&program)
}

/// Generate the restricted C ABI v1 static-library source and header.
pub fn emit_c_abi_file(entry: &Path, namespace: &str) -> Result<CAbi, String> {
    c_abi::emit(&abi_program(entry, "build-c")?, namespace)
}

/// Generate the separate hosted uint64-aware static library and its C header.
pub fn emit_word_c_abi_file(entry: &Path, namespace: &str) -> Result<CAbi, String> {
    c_abi::emit_word(&abi_program(entry, "build-c-word")?, namespace)
}

/// Generate the hosted integer-record input ABI and its C header.
pub fn emit_record_c_abi_file(entry: &Path, namespace: &str) -> Result<CAbi, String> {
    c_abi::emit_records(&abi_program(entry, "build-c-records")?, namespace)
}

/// Lower the bounded scalar subset to a freestanding no_std C-ABI object source.
/// Also returns the exact function symbols the object must expose. The native
/// CLI selects and checks the target after compiling the generated source.
pub fn emit_freestanding_file(
    entry: &Path,
    namespace: &str,
) -> Result<(CAbi, Vec<String>), String> {
    c_abi::emit_freestanding(&abi_program(entry, "build-freestanding")?, namespace)
}

fn abi_program(entry: &Path, command: &'static str) -> Result<ast::Program, String> {
    let mut program = project::load_for_c_abi(entry, command)?;
    if !program.functions.iter().any(|f| f.name == "main") {
        // The ordinary front end currently requires an entry, but a C library
        // does not. This checker-only entry is not callable or exported.
        program.functions.push(ast::Function {
            pure: false,
            name: "main".into(),
            type_params: Vec::new(),
            type_bounds: Vec::new(),
            bound_equalities: Vec::new(),
            has_concrete_projections: false,
            params: Vec::new(),
            ret: ast::Type::Int,
            return_borrow: None,
            source_file: None,
            body: vec![ast::Stmt::Return(ast::Expr::Int(0), Default::default())],
        });
    }
    check_program(&mut program).map_err(|failure| failure.message)?;
    Ok(program)
}

/// Render the DUR front-end diagnostic, including checked byte loans.
pub fn check_json_file(entry: &Path) -> (String, bool) {
    diagnostics::check_report(check_file_with_stage(entry))
}

/// Observe the actual ordinary native renderer choices without emitting or building.
pub fn plan_native_json_file(entry: &Path) -> (String, bool) {
    native_plan(project::load_diagnostic(entry).map_err(project::LoadError::diagnostic))
}

/// Observe the same native renderer choices through an ordinary package entry.
pub fn plan_native_json_package(directory: &Path) -> (String, bool) {
    native_plan(
        package_entry(directory)
            .map_err(|message| Stage::Project.failure(message))
            .and_then(|entry| project::load_diagnostic(&entry).map_err(project::LoadError::diagnostic)),
    )
}

fn native_plan(input: Result<ast::Program, Failure>) -> (String, bool) {
    let plan = input.and_then(|mut program| {
        check_program(&mut program)?;
        let decisions = scalar_ir::plan_general(&program)
            .map_err(|message| Stage::NativeIr.failure(message))?;
        let mut functions = String::from("[");
        for (index, (function, decision)) in program.functions.iter().zip(decisions).enumerate() {
            if index != 0 {
                functions.push(',');
            }
            functions.push_str(r#"{"name":"#);
            diagnostics::append_json_string(&mut functions, &function.name);
            if let Some(reason) = decision.reason() {
                functions.push_str(r#","lowering":"checked-ast","reason":"#);
                diagnostics::append_json_string(&mut functions, reason);
                functions.push('}');
            } else {
                functions.push_str(r#","lowering":"verified-ir","reason":null}"#);
            }
        }
        functions.push(']');
        Ok(functions)
    });
    let (report, functions, ok) = match plan {
        Ok(functions) => (diagnostics::check_report(Ok(())).0, functions, true),
        Err(failure) => (diagnostics::check_report(Err(failure)).0, "null".to_owned(), false),
    };
    (format!(r#"{{"schema":1,"report":{report},"functions":{functions}}}"#), ok)
}

/// Observe the three ordinary checking phases without generating code.
pub fn check_metrics_json(entry: &Path) -> (String, bool) {
    use std::time::Instant;

    let start = Instant::now();
    let loaded = project::load_diagnostic(entry).map_err(project::LoadError::diagnostic);
    let load_ns = start.elapsed().as_nanos();
    let mut type_ns = None;
    let mut ownership_ns = None;
    let result = loaded.and_then(|mut program| {
        let start = Instant::now();
        let checked = check_types(&mut program);
        type_ns = Some(start.elapsed().as_nanos());
        checked?;
        let start = Instant::now();
        let owned = check_ownership(&program);
        ownership_ns = Some(start.elapsed().as_nanos());
        owned
    });
    let decimal = |ns: Option<u128>| ns.map_or_else(|| "null".to_owned(), |ns| ns.to_string());
    let (report, success) = diagnostics::check_report(result);
    (
        format!(
            "{{\"schema\":1,\"timings\":{{\"load_ns\":{load_ns},\"type_ns\":{},\"ownership_ns\":{}}},\"report\":{report}}}",
            decimal(type_ns),
            decimal(ownership_ns)
        ),
        success,
    )
}

/// Check one in-memory entry using the ordinary local project and diagnostic rules.
/// Existing imports are read by the normal loader; no source files are modified.
pub fn check_json_overlay(entry: &Path, input: impl std::io::Read) -> (String, bool) {
    use std::io::Read as _;
    let result = (|| {
        let mut bytes = Vec::new();
        input
            .take(project::FILE_BYTES as u64 + 1)
            .read_to_end(&mut bytes)
            .map_err(|error| Stage::Load.failure(format!("entry overlay: {error}")))?;
        if bytes.len() > project::FILE_BYTES {
            return Err(Stage::Load.failure(format!(
                "entry overlay: source byte limit ({})",
                project::FILE_BYTES
            )));
        }
        let text = String::from_utf8(bytes).map_err(|error| {
            Stage::Load.failure(format!(
                "entry overlay: byte {}: invalid UTF-8",
                error.utf8_error().valid_up_to()
            ))
        })?;
        let mut program =
            project::load_overlay(entry, text).map_err(project::LoadError::diagnostic)?;
        check_program(&mut program)
    })();
    diagnostics::check_report(result)
}

/// Check the ordinary reachable graph with a bounded set of source buffers.
pub fn check_project_overlays_json(entry: &Path, input: impl std::io::Read) -> (String, bool) {
    let result = (|| {
        let buffers = overlays::read(input).map_err(|message| Stage::Load.failure(message))?;
        let mut program = project::load_project_overlays(entry, buffers)
            .map_err(project::LoadError::diagnostic)?;
        check_program(&mut program)
    })();
    diagnostics::check_report(result)
}

/// Validate a local DUR package and report failures at the stage that raised them.
pub fn check_json_package(directory: &Path) -> (String, bool) {
    diagnostics::check_report(
        package_entry(directory)
            .map_err(|message| Stage::Project.failure(message))
            .and_then(|entry| check_file_with_stage(&entry)),
    )
}

/// Select the canonical entry of a validated local DUR package.
pub fn package_entry(directory: &Path) -> Result<std::path::PathBuf, String> {
    manifest::entry(directory)
}

/// Render an arbitrary validation result in the legacy format, without a DUR stage.
pub fn diagnostic_report(result: Result<(), String>) -> (String, bool) {
    diagnostics::legacy_report(result)
}
