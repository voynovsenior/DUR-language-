//! Versioned discovery for CLI integrations. This does not execute a backend.

/// Which shipped entry point is responding to discovery.
#[derive(Clone, Copy)]
pub enum CliTool {
    Next,
    Portable,
}

/// A single compact, newline-free JSON response for `--protocol-json`.
pub fn describe(tool: CliTool) -> String {
    // All interpolated values are compile-time suite/binary version constants.
    let (binary, tool_version, interfaces) = match tool {
        CliTool::Next => (
            "dur-next",
            crate::SUITE_VERSION,
            concat!(
                r#"{"check_json":1,"check_primary_range":1,"check_metrics_json":1,"check_batch_json":1,"check_overlay_json":1,"check_project_overlay_json":1,"check_project_overlay_session":1,"package_check_json":1,"check_deterministic_json":1,"package_check_deterministic_json":1,"deterministic_native":1,"#,
                r#""c_abi":1,"c_word_abi":1,"c_record_abi":1,"freestanding_scalar":1,"#,
                r#""scalar_interfaces":1,"provider_object":1,"provider_consumer_set":1,"build_batch":1,"format_stdin":1}"#
            ),
        ),
        CliTool::Portable => (
            "dur",
            env!("CARGO_PKG_VERSION"),
            concat!(
                r#"{"dur0":1,"dur1":1,"dur2_integer":1,"dur3_transaction":1,"#,
                r#""d3s_state":1,"d3t_state_text":1,"dur3_batch":1,"ledger_transfer":1,"#,
                r#""dur3_source_conditions":1,"dur3_source_helpers":1,"dur3_args":1,"dur3_readonly_batch_args":1,"dur3_helper_chains":1,"dur3_bool_locals":1}"#
            ),
        ),
    };
    format!(
        r#"{{"protocol":"dur-cli","schema":1,"binary":"{binary}","suite_version":"{}","tool_version":"{tool_version}","interfaces":{interfaces}}}"#,
        crate::SUITE_VERSION
    )
}
