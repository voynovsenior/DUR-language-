//! The opt-in Genesis CLI is deliberately separate from established DUR VM and native profiles.
#[path = "genesis_object.rs"]
mod genesis_object;
#[path = "genesis_trinity.rs"]
mod genesis_trinity;
use durc::next::{
    genesis, genesis_go, genesis_import_c, genesis_import_python, genesis_import_rust,
    genesis_llvm, genesis_morph, genesis_morph_import, genesis_project, genesis_chain, genesis_python,
    genesis_recover, genesis_shield, genesis_vm,
    genesis_typed, genesis_typed_vm, genesis_typed_parallel, genesis_typed_flow, genesis_typed_async, genesis_typed_aux, genesis_typed_morph, genesis_typed_llvm,
    genesis_typed_morph_import, genesis_typed_import_c, genesis_typed_import_rust, genesis_typed_import_python, genesis_typed_import_go, genesis_typed_import_js, genesis_typed_import_kotlin, genesis_typed_import_csharp, genesis_typed_import_swift, genesis_typed_import_zig, genesis_typed_import_cpp, genesis_typed_import_wat,
};
use std::{
    fs,
    io::{self, Read, Write},
};

const TYPED_USAGE: &str = "usage: dur-genesis typed ir|check INPUT.dur|INPUT.durir | typed run INPUT [--function NAME] [--arg true|false|I64 ...] [--fuel N] [--trace N | --slot-budget N] | typed parallel INPUT --jobs JOBS --workers N [--fuel N] [--slot-budget N] | typed flow INPUT --jobs JOBS --workers N [--fuel N] [--slot-budget N] | typed lower-flow INPUT --flow FILE | typed async-flow INPUT --flow FILE --workers N [--fuel N] [--slot-budget N] | typed convert INPUT --to c|rust|python|go|javascript|js|cpp|c++|typescript|ts|java|wat|webassembly|zig|kotlin|csharp|cs|swift | typed recover INPUT.durir | typed import TARGET --from c|rust|python|go --ir INPUT.durir | typed import-source TARGET --from c|rust|python|go|javascript|js|java|typescript|ts|kotlin|csharp|cs|swift|zig|cpp|c++|wat|webassembly | typed llvm INPUT --target arm64-macos|arm64-linux|x86_64-linux | typed object INPUT --target arm64-macos|arm64-linux|x86_64-linux --llc ABSOLUTE_PATH --llc-sha256 HEX --out NEW.o | typed shield INPUT [--function NAME] [--budget N] [--slot-budget N] | typed new DIR | typed project lock|check|inventory|doc|build|run|test|fmt-check DIR | typed project convert DIR --to c|rust|go|python|javascript|typescript|cpp|kotlin --lock-sha256 HEX --into NEW_DIR | typed project import-source DIR --from go|rust|c|python|typescript|javascript|cpp --manifest-sha256 HEX --into NEW_DIR | typed project verify-morph DIR --to c|rust|go|python|javascript|typescript|cpp|kotlin --lock-sha256 HEX --target-dir EXPORTED_DIR | typed project trinity DIR --to c|rust|go|cpp --lock-sha256 HEX --target-dir EXPORTED_DIR --vectors FILE --compiler ABSOLUTE --compiler-sha256 HEX | typed project trinity DIR --to python --lock-sha256 HEX --target-dir EXPORTED_DIR --vectors FILE --interpreter ABSOLUTE --interpreter-sha256 HEX | typed project verify|run-verified DIR --lock-sha256 HEX --budget N [--slot-budget N] | typed project pack DIR --lock-sha256 HEX --budget N | typed project cache-build|cache-restore DIR --lock-sha256 HEX --cache DIR | typed project audit DIR --lock-sha256 HEX --deps-sha256 HEX --registry DIR --budget N | typed project deps-plan|deps-lock DIR --lock-sha256 HEX --registry DIR --budget N [--package NAME VERSION SHA256 ...] | typed project deps-edit-plan|deps-edit-lock DIR --lock-sha256 HEX --deps-sha256 HEX --registry DIR --budget N --add|--remove NAME VERSION SHA256 (or --update NAME OLD_VERSION OLD_SHA256 NEW_VERSION NEW_SHA256) | typed project deps-activate DIR --lock-sha256 HEX --deps-sha256 HEX --proposed-sha256 HEX --registry DIR --budget N --into NEW_DIR | typed project deps-resolve DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --budget N [--require NAME SPEC ...] | typed project deps-resolve-graph DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --graph FILE --graph-sha256 HEX --budget N [--require NAME SPEC ...] | typed project deps-graph-lock DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --graph FILE --graph-sha256 HEX --budget N [--require NAME SPEC ...] | typed project deps-verify-graph-lock DIR --lock-sha256 HEX --registry DIR --catalog-sha256 HEX --graph FILE --graph-sha256 HEX --graph-lock-sha256 HEX --budget N | typed registry catalog DIR --budget N | typed registry metadata DIR --sha256 HEX --budget N | typed registry verify-metadata DIR --sha256 HEX --metadata FILE --metadata-sha256 HEX --budget N | typed package metadata FILE --sha256 HEX --budget N | typed package verify-metadata FILE --sha256 HEX --metadata FILE --metadata-sha256 HEX --budget N | typed package verify|run-verified FILE --sha256 HEX --budget N [--slot-budget N] | typed package import FILE --sha256 HEX --budget N --into DIR | typed registry publish DIR FILE --sha256 HEX --budget N [--slot-budget N] | typed registry verify|run-verified DIR --sha256 HEX --budget N [--slot-budget N] | typed registry restore DIR --sha256 HEX --budget N [--slot-budget N] --into NEW_DIR | typed registry inventory DIR --budget N [--slot-budget N] | typed trinity INPUT --to javascript --vectors FILE --node ABSOLUTE_PATH --node-sha256 HEX | typed capabilities (optional --out NEW_FILE for emitted/reported results)";

pub const USAGE: &str = "usage: dur-genesis new DIR | dur-genesis project lock|check|build|run|test DIR | dur-genesis test DIR | dur-genesis run FILE [--function NAME] [--arg I64 ...] [--fuel N] [--trace N] [--out NEW.json] | dur-genesis shield FILE [--function NAME] [--budget N] [--out NEW.json] | dur-genesis check INPUT.dur|INPUT.durir | dur-genesis capabilities | dur-genesis ir INPUT.dur [--out NEW.durir] | dur-genesis convert INPUT.dur|INPUT.durir --to c|rust|python|go [--out NEW_FILE] | dur-genesis recover INPUT.durir [--out NEW.dur] | dur-genesis import TARGET.c|TARGET.rs --from c|rust --ir INPUT.durir [--out NEW.dur] | dur-genesis import-source TARGET.c|TARGET.rs|TARGET.py --from c|rust|python [--out NEW.dur] | dur-genesis llvm INPUT.dur|INPUT.durir --target arm64-macos|arm64-linux|x86_64-linux [--out NEW.ll] | dur-genesis --version | dur-genesis typed --help | dur-genesis chain (init|batch|replay|verify)";

fn load(input: &str) -> Result<genesis::Module, String> {
    let path = std::path::Path::new(input);
    let ext = path
        .extension()
        .and_then(|v| v.to_str())
        .ok_or("expected .dur or .durir file")?;
    let limit = match ext {
        "dur" => 65_536,
        "durir" => 262_144,
        _ => return Err("expected .dur or .durir file".into()),
    };
    let source = read_text(input, limit)?;
    if ext == "dur" {
        genesis::lower(&source)
    } else {
        genesis::decode(&source)
    }
}

fn read_text(path: &str, limit: usize) -> Result<String, String> {
    if !fs::metadata(path).map_err(|e| e.to_string())?.is_file() {
        return Err("Genesis requires a regular input file".into());
    }
    let mut bytes = Vec::new();
    fs::File::open(path)
        .map_err(|e| e.to_string())?
        .take((limit + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > limit {
        return Err("Genesis input too large".into());
    }
    String::from_utf8(bytes).map_err(|_| "Genesis input must be UTF-8".into())
}

fn ir_text(path: &str) -> Result<String, String> {
    if std::path::Path::new(path)
        .extension()
        .and_then(|v| v.to_str())
        != Some("durir")
    {
        return Err("Genesis recovery/import requires .durir metadata".into());
    }
    read_text(path, 262_144)
}

fn output(text: &str, path: Option<&str>) -> Result<(), String> {
    if let Some(path) = path {
        fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(path)
            .and_then(|mut f| f.write_all(text.as_bytes()))
            .map_err(|e| e.to_string())
    } else {
        io::stdout()
            .lock()
            .write_all(text.as_bytes())
            .map_err(|e| e.to_string())
    }
}

fn quote(text: &str) -> String {
    let mut out = String::from("\"");
    for ch in text.chars() {
        match ch {
            '\"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if c <= '\u{001f}' => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('\"');
    out
}
fn numeric_list(values: &[i64]) -> String {
    values
        .iter()
        .map(|n| quote(&n.to_string()))
        .collect::<Vec<_>>()
        .join(",")
}
fn value_json(v: &genesis_vm::Value) -> String {
    match v {
        genesis_vm::Value::Int(n) => format!(r#"{{"int":{}}}"#, quote(&n.to_string())),
        genesis_vm::Value::Bool(b) => format!(r#"{{"bool":{b}}}"#),
    }
}
fn span_json(span: (u32, u32)) -> String {
    format!("[{},{}]", span.0, span.1)
}
fn report_json(report: &genesis_vm::RunReport) -> String {
    use genesis_vm::{Outcome, Phase, TrapKind};
    let outcome = match &report.outcome {
        Outcome::Value(n) => format!(r#""outcome":"returned","value":{}"#, quote(&n.to_string())),
        Outcome::Trap(t) => format!(
            r#""outcome":"trapped","trap":{{"kind":{},"function":{},"pc":{},"span":{}}}"#,
            quote(match t.kind {
                TrapKind::Overflow => "overflow",
                TrapKind::DivisionByZero => "division_by_zero",
                TrapKind::InvalidShift => "invalid_shift",
                TrapKind::FuelExhausted => "fuel_exhausted",
            }),
            quote(&t.function),
            t.pc,
            span_json(t.span)
        ),
    };
    let events=report.trace.iter().map(|e|format!(r#"{{"function":{},"pc":{},"span":{},"op":{},"phase":{},"depth":{},"fuel_used":{},"stack":[{}],"locals":[{}]}}"#,
        quote(&e.function),e.pc,span_json(e.span),quote(&format!("{:?}",e.op)),quote(match e.phase {Phase::Before=>"before",Phase::After=>"after"}),e.depth,e.fuel_used,e.stack.iter().map(value_json).collect::<Vec<_>>().join(","),numeric_list(&e.locals))).collect::<Vec<_>>().join(",");
    format!(
        r#"{{"profile":"genesis-vm-v1",{outcome},"fuel_used":{},"trace_truncated":{},"trace":[{events}]}}"#,
        report.fuel_used, report.trace_truncated
    ) + "\n"
}
fn unsigned(value: &str, label: &str) -> Result<u64, String> {
    if value.is_empty() || !value.bytes().all(|c| c.is_ascii_digit()) {
        return Err(format!("Genesis: {label} must be unsigned decimal"));
    }
    value
        .parse()
        .map_err(|_| format!("Genesis: invalid {label}"))
}
fn vm_command(input: &str, flags: &[&str]) -> Result<String, String> {
    let mut function = None;
    let mut vals = Vec::new();
    let mut fuel = None;
    let mut trace = None;
    let (pairs, remainder) = flags.as_chunks::<2>();
    if !remainder.is_empty() {
        return Err(USAGE.to_owned());
    }
    for entry in pairs {
        match entry {
            ["--function", v] if function.is_none() => function = Some(*v),
            ["--arg", v] if vals.len() < 16 => vals.push(
                v.parse::<i64>()
                    .map_err(|_| "Genesis: arg must fit signed i64")?,
            ),
            ["--fuel", v] if fuel.is_none() => fuel = Some(unsigned(v, "fuel")?),
            ["--trace", v] if trace.is_none() => {
                trace = Some(
                    usize::try_from(unsigned(v, "trace")?)
                        .map_err(|_| "Genesis: invalid trace limit")?,
                )
            }
            _ => return Err(USAGE.to_owned()),
        }
    }
    let report = genesis_vm::execute(
        &load(input)?,
        function.unwrap_or("main"),
        &vals,
        fuel.unwrap_or(65_536),
        trace.unwrap_or(0),
    )?;
    Ok(report_json(&report))
}
fn shield_command(input: &str, flags: &[&str]) -> Result<String, String> {
    let mut function = None;
    let mut budget = None;
    let (pairs, remainder) = flags.as_chunks::<2>();
    if !remainder.is_empty() {
        return Err(USAGE.to_owned());
    }
    for entry in pairs {
        match entry {
            ["--function", v] if function.is_none() => function = Some(*v),
            ["--budget", v] if budget.is_none() => budget = Some(unsigned(v, "budget")?),
            _ => return Err(USAGE.to_owned()),
        }
    }
    let f = function.unwrap_or("main");
    let plan = genesis_shield::plan(&load(input)?, f)?;
    if let Some(b) = budget {
        plan.require_budget(b)?;
    }
    Ok(format!(
        r#"{{"profile":"genesis-shield-v1","scope":"admitted pure scalar IR; not OS isolation","function":{},"effects":[],"capabilities":[],"max_fuel":{},"max_call_depth":{},"max_frame_stack":{},"max_frame_locals":{},"budget":{}}}"#,
        quote(f),
        plan.max_fuel,
        plan.max_call_depth,
        plan.max_frame_stack,
        plan.max_frame_locals,
        budget.map_or("null".to_owned(), |v| v.to_string())
    ) + "\n")
}

fn load_typed(input: &str) -> Result<genesis_typed::Module, String> {
    match std::path::Path::new(input).extension().and_then(|v| v.to_str()) {
        Some("dur") => genesis_typed::lower(&read_text(input, 65_536)?),
        Some("durir") => genesis_typed::decode(&read_text(input, 262_144)?),
        _ => Err("Typed Genesis requires .dur or .durir file".into()),
    }
}

fn typed_arg(text: &str) -> Result<genesis_typed_vm::Value, String> {
    use genesis_typed_vm::Value;
    match text {
        "true" => Ok(Value::Bool(true)),
        "false" => Ok(Value::Bool(false)),
        _ => {
            let n = text.parse::<i64>().map_err(|_| "Typed Genesis arg must be true, false or canonical signed i64")?;
            if n.to_string() != text { return Err("Typed Genesis arg must be canonical signed i64".into()); }
            Ok(Value::Int(n))
        }
    }
}

fn typed_value_json(v: &genesis_typed_vm::Value) -> String {
    match v {
        genesis_typed_vm::Value::Int(n) => format!(r#"{{"int":{}}}"#, quote(&n.to_string())),
        genesis_typed_vm::Value::Bool(b) => format!(r#"{{"bool":{b}}}"#),
    }
}

fn typed_report_json(report: &genesis_typed_vm::RunReport) -> String {
    use genesis_typed_vm::{Outcome, Phase, TrapKind};
    let outcome = match &report.outcome {
        Outcome::Value(v) => format!(r#""outcome":"returned","value":{}"#, typed_value_json(v)),
        Outcome::Trap(t) => format!(r#""outcome":"trapped","trap":{{"kind":{},"function":{},"pc":{},"span":{}}}"#,
            quote(match t.kind { TrapKind::Overflow=>"overflow",TrapKind::DivisionByZero=>"division_by_zero",TrapKind::InvalidShift=>"invalid_shift",TrapKind::FuelExhausted=>"fuel_exhausted" }),
            quote(&t.function),t.pc,span_json(t.span)),
    };
    let events=report.trace.iter().map(|e|format!(r#"{{"function":{},"pc":{},"span":{},"op":{},"phase":{},"depth":{},"fuel_used":{},"stack":[{}],"locals":[{}]}}"#,
        quote(&e.function),e.pc,span_json(e.span),quote(&format!("{:?}",e.op)),quote(match e.phase { Phase::Before=>"before",Phase::After=>"after" }),e.depth,e.fuel_used,
        e.stack.iter().map(typed_value_json).collect::<Vec<_>>().join(","), e.locals.iter().map(typed_value_json).collect::<Vec<_>>().join(","))).collect::<Vec<_>>().join(",");
    format!(r#"{{"profile":"genesis-typed-vm-v1",{outcome},"fuel_used":{},"trace_truncated":{},"trace":[{events}]}}"#,report.fuel_used,report.trace_truncated)+"\n"
}

fn typed_run(input: &str, flags: &[&str]) -> Result<String, String> {
    let mut function = None;
    let mut values = Vec::new();
    let mut fuel = None;
    let mut trace = None;
    let mut slot_budget = None;
    let (pairs,remainder)=flags.as_chunks::<2>();
    if !remainder.is_empty(){return Err(TYPED_USAGE.into());}
    for entry in pairs {
        match entry {
            ["--function",v] if function.is_none()=>function=Some(*v),
            ["--arg",v] if values.len()<16 =>values.push(typed_arg(v)?),
            ["--fuel",v] if fuel.is_none()=>fuel=Some(unsigned(v,"fuel")?),
            ["--trace",v] if trace.is_none()=>trace=Some(usize::try_from(unsigned(v,"trace")?).map_err(|_|"invalid trace limit")?),
            ["--slot-budget",v] if slot_budget.is_none()=>slot_budget=Some(usize::try_from(unsigned(v,"slot budget")?).map_err(|_|"invalid slot budget")?),
            _=>return Err(TYPED_USAGE.into()),
        }
    }
    let m=load_typed(input)?;
    if let Some(cap)=slot_budget {
        if trace.unwrap_or(0)!=0 {return Err("Genesis: slot-budget mode excludes trace snapshots".into());}
        let r=genesis_typed_vm::execute_with_slot_budget(&m,function.unwrap_or("main"),&values,fuel.unwrap_or(65536),cap)?;
        let base=typed_report_json(&r.report);
        return Ok(format!(r#"{},"slot_budget":{},"static_live_scalar_slots":{},"peak_live_scalar_slots":{}}}"#,base.trim_end().strip_suffix('}').ok_or("invalid VM report")?,cap,r.static_bound,r.peak_slots)+"\n");
    }
    let report=genesis_typed_vm::execute(&m,function.unwrap_or("main"),&values,fuel.unwrap_or(65536),trace.unwrap_or(0))?;
    Ok(typed_report_json(&report))
}

fn typed_parallel(input: &str, flags: &[&str]) -> Result<String, String> {
    let mut jobs_path = None;
    let mut workers = None;
    let mut fuel = None;
    let mut slots = None;
    let (pairs,remainder)=flags.as_chunks::<2>();
    if !remainder.is_empty(){return Err(TYPED_USAGE.into());}
    for entry in pairs {
        match entry {
            ["--jobs",v] if jobs_path.is_none()=>jobs_path=Some(*v),
            ["--workers",v] if workers.is_none()=>workers=Some(usize::try_from(unsigned(v,"workers")?).map_err(|_|"invalid worker count")?),
            ["--fuel",v] if fuel.is_none()=>fuel=Some(unsigned(v,"fuel")?),
            ["--slot-budget",v] if slots.is_none()=>slots=Some(usize::try_from(unsigned(v,"slot budget")?).map_err(|_|"invalid slot budget")?),
            _=>return Err(TYPED_USAGE.into()),
        }
    }
    let text=read_text(jobs_path.ok_or(TYPED_USAGE)?,16_384)?;
    let text=text.strip_suffix('\n').ok_or("Genesis parallel jobs must end in LF")?;
    let mut lines=text.split('\n');
    if lines.next()!=Some("DURJOBS 1"){return Err("Genesis parallel jobs bad magic".into());}
    let mut jobs=Vec::new();
    for line in lines {
        if jobs.len()>=genesis_typed_parallel::MAX_JOBS{return Err("Genesis parallel requires 1..64 jobs".into());}
        let parts=line.split(' ').collect::<Vec<_>>();
        if parts.len()<2 || parts.len()>18 || parts[0]!="job" || parts.iter().any(|s|s.is_empty()){
            return Err("Genesis parallel jobs malformed row".into());
        }
        let args=parts[2..].iter().map(|s|typed_arg(s)).collect::<Result<Vec<_>,_>>()?;
        jobs.push(genesis_typed_parallel::Job{function:parts[1].into(),args});
    }
    let batch=genesis_typed_parallel::execute(&load_typed(input)?,&jobs,workers.ok_or(TYPED_USAGE)?,fuel.unwrap_or(65536),slots.unwrap_or(4096))?;
    let rows=batch.rows.iter().map(|r|format!(r#"{{"index":{},"worker":{},"function":{},"static_live_scalar_slots":{},"peak_live_scalar_slots":{},"result":{}}}"#,
        r.index,r.worker,quote(&jobs[r.index].function),r.result.static_bound,r.result.peak_slots,typed_report_json(&r.result.report).trim_end())).collect::<Vec<_>>().join(",");
    Ok(format!(r#"{{"profile":"genesis-typed-parallel-v1","scope":"independent pure scalar VM jobs; no shared mutable user state","workers_started":{},"job_fuel":{},"job_slot_budget":{},"total_fuel_limit":{},"concurrent_slot_limit":{},"rows":[{}]}}"#,
        batch.workers_started,batch.job_fuel,batch.job_slot_budget,batch.total_fuel_limit,batch.concurrent_slot_limit,rows)+"\n")
}

fn typed_flow(input: &str, flags: &[&str]) -> Result<String, String> {
    use genesis_typed_flow::{Argument, Task};
    let mut jobs_path = None;
    let mut workers = None;
    let mut fuel = None;
    let mut slots = None;
    let (pairs,remainder)=flags.as_chunks::<2>();
    if !remainder.is_empty(){return Err(TYPED_USAGE.into());}
    for entry in pairs {
        match entry {
            ["--jobs",v] if jobs_path.is_none()=>jobs_path=Some(*v),
            ["--workers",v] if workers.is_none()=>workers=Some(usize::try_from(unsigned(v,"workers")?).map_err(|_|"invalid worker count")?),
            ["--fuel",v] if fuel.is_none()=>fuel=Some(unsigned(v,"fuel")?),
            ["--slot-budget",v] if slots.is_none()=>slots=Some(usize::try_from(unsigned(v,"slot budget")?).map_err(|_|"invalid slot budget")?),
            _=>return Err(TYPED_USAGE.into()),
        }
    }
    let text=read_text(jobs_path.ok_or(TYPED_USAGE)?,16_384)?;
    let text=text.strip_suffix('\n').ok_or("Genesis flow jobs must end in LF")?;
    let mut lines=text.split('\n');
    if lines.next()!=Some("DURFLOW 1"){return Err("Genesis flow bad magic".into());}
    let mut tasks=Vec::new();
    for line in lines {
        if tasks.len()>=genesis_typed_parallel::MAX_JOBS{return Err("Genesis flow requires 1..64 tasks".into());}
        let parts=line.split(' ').collect::<Vec<_>>();
        if parts.len()<2 || parts.len()>18 || parts[0]!="job" || parts.iter().any(|s|s.is_empty()){
            return Err("Genesis flow malformed row".into());
        }
        let args=parts[2..].iter().map(|s| {
            if let Some(dep)=s.strip_prefix('@') {
                let index=dep.parse::<usize>().map_err(|_|"Genesis flow invalid predecessor")?;
                if index.to_string()!=dep {return Err("Genesis flow noncanonical predecessor".into());}
                Ok(Argument::ResultOf(index))
            } else {typed_arg(s).map(Argument::Literal)}
        }).collect::<Result<Vec<_>,String>>()?;
        tasks.push(Task{function:parts[1].into(),args});
    }
    let report=genesis_typed_flow::execute(&load_typed(input)?,&tasks,workers.ok_or(TYPED_USAGE)?,fuel.unwrap_or(65536),slots.unwrap_or(4096))?;
    Ok(typed_flow_json(&report,&tasks))
}

fn typed_flow_json(report: &genesis_typed_flow::Report, tasks: &[genesis_typed_flow::Task]) -> String {
    use genesis_typed_flow::TaskOutcome;
    let rows=report.rows.iter().map(|r| {
        let outcome=match &r.outcome {
            TaskOutcome::Executed{worker,result}=>format!(r#""status":"executed","worker":{},"static_live_scalar_slots":{},"peak_live_scalar_slots":{},"result":{}"#,worker,result.static_bound,result.peak_slots,typed_report_json(&result.report).trim_end()),
            TaskOutcome::Cancelled{predecessor}=>format!(r#""status":"cancelled","predecessor":{}"#,predecessor),
        };
        format!(r#"{{"index":{},"wave":{},"function":{},{}}}"#,r.index,r.wave,quote(&tasks[r.index].function),outcome)
    }).collect::<Vec<_>>().join(",");
    let counts=report.workers_per_wave.iter().map(usize::to_string).collect::<Vec<_>>().join(",");
    format!(r#"{{"profile":"genesis-typed-flow-v1","scope":"bounded pure scalar task dependencies; no language async or external cancellation","workers_per_wave":[{}],"total_fuel_limit":{},"concurrent_slot_limit":{},"rows":[{}]}}"#,counts,report.total_fuel_limit,report.concurrent_slot_limit,rows)+"\n"
}

fn typed_async_flow(input: &str, flags: &[&str]) -> Result<String, String> {
    let mut path = None;
    let mut workers = None;
    let mut fuel = None;
    let mut slots = None;
    let (pairs,remainder)=flags.as_chunks::<2>();
    if !remainder.is_empty(){return Err(TYPED_USAGE.into());}
    for entry in pairs {
        match entry {
            ["--flow",v] if path.is_none()=>path=Some(*v),
            ["--workers",v] if workers.is_none()=>workers=Some(usize::try_from(unsigned(v,"workers")?).map_err(|_|"invalid worker count")?),
            ["--fuel",v] if fuel.is_none()=>fuel=Some(unsigned(v,"fuel")?),
            ["--slot-budget",v] if slots.is_none()=>slots=Some(usize::try_from(unsigned(v,"slot budget")?).map_err(|_|"invalid slot budget")?),
            _=>return Err(TYPED_USAGE.into()),
        }
    }
    let m=load_typed(input)?;
    let program=genesis_typed_async::lower(&m,&read_text(path.ok_or(TYPED_USAGE)?,16_384)?)?;
    let report=genesis_typed_flow::execute(&m,&program.tasks,workers.ok_or(TYPED_USAGE)?,fuel.unwrap_or(65536),slots.unwrap_or(4096))?;
    let names=program.names.iter().map(|name|quote(name)).collect::<Vec<_>>().join(",");
    let awaited=program.awaited.iter().map(usize::to_string).collect::<Vec<_>>().join(",");
    Ok(format!(r#"{{"profile":"genesis-typed-async-source-v1","future_names":[{}],"terminal_awaits":[{}],"flow":{}}}"#,names,awaited,typed_flow_json(&report,&program.tasks).trim_end())+"\n")
}

fn typed_shield(input: &str, flags: &[&str]) -> Result<String,String> {
    let mut function=None;
    let mut budget=None;
    let mut slot_budget=None;
    let (pairs,remainder)=flags.as_chunks::<2>();
    if !remainder.is_empty(){return Err(TYPED_USAGE.into());}
    for entry in pairs {
        match entry {
            ["--function",v] if function.is_none()=>function=Some(*v),
            ["--budget",v] if budget.is_none()=>budget=Some(unsigned(v,"budget")?),
            ["--slot-budget",v] if slot_budget.is_none()=>slot_budget=Some(usize::try_from(unsigned(v,"slot budget")?).map_err(|_|"invalid slot budget")?),
            _=>return Err(TYPED_USAGE.into()),
        }
    }
    let function=function.unwrap_or("main");
    let plan=genesis_typed_aux::plan(&load_typed(input)?,function)?;
    if let Some(b)=budget{plan.require_budget(b)?;}
    if let Some(cap)=slot_budget{plan.require_slot_budget(cap)?;}
    let base=format!(r#"{{"profile":"genesis-typed-shield-v1","scope":"admitted pure typed scalar IR; not OS isolation","function":{},"effects":[],"capabilities":[],"max_fuel":{},"max_call_depth":{},"max_frame_stack":{},"max_frame_locals":{},"budget":{}}}"#,
        quote(function),plan.max_fuel,plan.max_call_depth,plan.max_frame_stack,plan.max_frame_locals,budget.map_or("null".to_owned(),|v|v.to_string()));
    if let Some(cap)=slot_budget {
        Ok(format!(r#"{},"slot_budget":{},"max_live_scalar_slots":{}}}"#,base.strip_suffix('}').ok_or("invalid Shield report")?,cap,plan.max_live_scalar_slots)+"\n")
    } else {Ok(base+"\n")}
}

fn typed_command(args:&[&str],out:Option<&str>)->Result<String,String>{
    match args {
        ["--help"|"-h"] if out.is_none()=>Ok(format!("{TYPED_USAGE}\n")),
        ["capabilities"] if out.is_none()=>Ok(concat!(r#"{"stage":"experimental","format":"DURIR 8 i64-bool-checked","types":["i64","bool"],"source":"typed signatures, immutable root bindings, bounded linear mutable scalar local rewrites, direct bounded calls and terminal branches; no implicit conversions; short-circuit terminal conditions and Bool returns only","export":["c","rust","python","go","javascript","cpp","typescript","java","wat","zig","kotlin","csharp","swift"],"llvm_targets":["arm64-macos","arm64-linux","x86_64-linux"],"reference_executor":"genesis-typed-vm-v1","shield":"pure typed scalar envelope; not OS isolation","legacy_compatibility":"separate explicit command; IR1-7 bytes unchanged","source_import":true,"source_import_languages":["c","rust","python","go","javascript","java","typescript","kotlin","csharp","swift","zig","cpp","wat"],"source_import_wat":"explicit named exported flat WebAssembly text i64 stacks, read-only named parameters, prior scalar calls, signed bitwise and statically checked arithmetic/div/rem; no wrap, shifts, state, arbitrary WAT or metadata import","source_import_cpp":"explicit C++17 namespace dur_source std::int64_t/bool scalar functions, typed root locals, checked brace literals/arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary C++ or metadata import","source_import_zig":"explicit Zig pub fn i64/bool scalar functions, typed const/var locals, checked @as literals and arithmetic/@divTrunc/@rem, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Zig or metadata import","source_import_swift":"explicit Swift Int64/Bool functions and locals, checked Int64 decimal literals/arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Swift or metadata import","source_import_csharp":"explicit C# public static scalar methods in one static class, long/bool locals, statically checked L-suffixed arithmetic, signed bitwise, root scalar writes/joins; no coercion, shifts, arbitrary C# or metadata import","source_import_kotlin":"explicit Kotlin Long/Boolean top-level functions, scalar locals, statically checked L-suffixed arithmetic, signed infix bitwise, root scalar writes/joins; no coercion, shifts, arbitrary Kotlin or metadata import","source_import_typescript":"explicit bigint/boolean signatures and scalar locals; strict equality, bitwise, statically checked arithmetic, bounded root writes/joins; no coercion, arbitrary TypeScript or metadata import","source_import_java":"one public final class of public static primitive long/boolean methods; explicit locals, static checked L-suffixed arithmetic, signed bitwise, root scalar writes/joins; no Java objects, coercion or metadata import","source_import_javascript":"canonical JSDoc bigint/boolean signatures and scalar locals; strict equality, bitwise, statically checked arithmetic, bounded root writes/joins; no coercion, arbitrary JS or metadata import","source_import_python":"explicit Bool/int, immutable local witnesses and nested local tuple literals with scalar constant projections, checked i64 arithmetic and shifts, floor division/remainder only when truncation agrees","source_import_go":"explicit Bool/int64; immutable local witnesses, checked static arithmetic, division/remainder/shifts and signed bitwise","source_import_c":"explicit Bool/int64_t; immutable local witnesses and checked static arithmetic/div/rem/nonnegative safe shifts","source_import_rust":"explicit Bool/i64; immutable local witnesses and fixed scalar literal arrays with in-range literal projections, checked static arithmetic, division/remainder/shifts and signed bitwise","local_tuples":"explicit immutable tuple tree up to 3 levels, 1..8 per node, 32 Bool/i64 leaves; scalar projections only","local_records":"explicit immutable used non-generic root records 1..8 scalar fields, 32 declarations; literal written-order evaluation; no ABI","local_arrays":"explicit immutable root int/Bool arrays 1..64, constant literal in-bounds indices only; no ABI","linear_mutation":"explicit initialized scalar root mut locals, linear checked assignments rewritten to eager immutable slots, no loops/references or aggregate mixtures","conditional_join":"one bounded root nonterminal scalar if/else, assignments to initialized scalar mutable roots and common continuation via selected generated helper; no nested joins, early return or loops","generic_specialization":"explicit Bool and/or i64 for one or two independent scalar parameters per template; deterministic multi names; nested concrete calls; empty scalar marker bounds","static_trait_dispatch":"one or two explicit pure static scalar value methods; Bool/i64 implementations; no dynamic dispatch or defaults","generic_static_trait_receiver_chains":"pure abstract static dispatch through typed immutable root locals and nested Self-returning methods, preserving evaluation order; no arbitrary receiver expressions or dynamic dispatch","generic_static_trait_dispatch":"explicit scalar generic specialization with direct named generic input receivers and direct pure static trait bounds; concrete static erasure; no dynamic dispatch, projections or aggregate types","static_trait_defaults":"pure bounded static scalar value defaults instantiating each declared Bool/i64 receiver; original frontend rechecks even overridden bodies; no dynamic dispatch or aggregate receivers","multi_static_trait_dispatch":"up to four independent named pure static scalar traits, one or two methods each, explicit Bool/i64 receiver; no inheritance, defaults, dynamic dispatch or generic combination","parallel_jobs":"bounded actual host workers for independent pure typed VM jobs; deterministic input order; no shared mutable user state","task_flow":"bounded typed predecessor results, actual ready-wave workers, deterministic trap-dependent cancellation; no language async or external cancellation","async_source":"bounded structured async flow source with typed named futures, explicit spawn and await dependencies; no general language async or detached tasks","scalar_match":"existing exhaustive Bool match; bounded root terminal signed i64 literals with mandatory final default and single scrutinee evaluation","comptime_calls":"bounded explicit scalar compile-time pure calls and prior comptime values under checked IR8 VM; no runtime inputs or effects","local_standard_sums":"explicit local Option and Result with Bool/i64 payloads, bounded static or single selecting-if terminal match; no sum ABI or propagation operator","lexical_blocks":"bounded root scalar lexical blocks with explicit locals, shadowing and linear mutable assignments; no branch-local scope or reference lifetime lowering","checked_array_get":"bounded immutable Bool/i64 array_get terminal Option match with single dynamic index evaluation and explicit None for out of bounds; direct dynamic indexing unsupported","guarded_dynamic_range":"bounded dynamic range 0..n guarded by explicit 0<=n<=K parameter check and user fallback; K<=7 finite selected literal helper, no general loop","local_scalar_loans":"explicit local shared/exclusive Bool/i64 reference loans checked by original ownership analysis then scalar owner substitution; no reference ABI or escape","local_shared_reborrows":"bounded explicit shared Bool/i64 reborrow chains from checked local loans; exclusive parent conflicts checked before erasure; no exclusive reborrow or reference ABI","scoped_scalar_loans":"bounded linear lexical blocks with checked direct Bool/i64 loans and shared reborrows; no shadowing in loan functions, branch-local loans or reference escape","shadowed_scalar_loans":"extends scoped and branch scalar loan profiles with checked lexical shadowing of local owners or aliases; original initializer binding, no reference escapes or reference ABI","nonterminal_branch_loans":"one bounded root loan-containing nonterminal if with lexical arm scope and selected loan-free scalar continuation; no escaping references or reference ABI","terminal_branch_loans":"bounded final root if with branch-local checked scalar loans; selected pure scalar continuation helpers, no escaping reference or branch join","metadata_import":["c","rust","python","go"],"project_manager":true,"project_morph":"pinned typed DURPROJECT2/3 flat declaration-unit C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin export; checked artifact, editable target modules, provenance; no dependencies, execution or proof","project_morph_verify":"regenerate pinned typed C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin project; exact directory membership and bytes including metadata; read-only, no execution or proof","project_morph_trinity":"finite Linux native C11/Rust/Go project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, coarse arithmetic trap comparison; no sandbox or proof","project_morph_trinity_cpp":"finite Linux C++17 project differential; exact regenerated modules, pinned same-host ELF compiler and artifact, trusted host dependencies, exact arithmetic trap categories; no sandbox or proof","project_morph_trinity_python":"finite Linux Python project differential; exact regenerated modules and driver, pinned same-host ELF interpreter, trusted host Python runtime, coarse arithmetic trap comparison; no compiled artifact, sandbox or proof","project_source_import":"pinned source-only Go package durproject flat declaration units; exact manifest and file hashes, checked static scalar semantics, editable locked DURPROJECT3; no dependencies, execution or proof","project_source_import_rust":"pinned source-only Rust crate durproject flat public scalar declaration units; exact manifest, canonical local include list and file hashes, checked static semantics, editable locked DURPROJECT3; no Cargo, dependencies, execution or proof","project_source_import_python":"pinned flat independent typed Python modules and exact entry imports; editable locked DURPROJECT3; no dependencies or execution","project_source_import_typescript":"pinned flat independent typed TypeScript ESM modules and exact entry imports; editable locked DURPROJECT3; no dependencies or execution","project_source_import_javascript":"pinned flat independent JSDoc typed JavaScript ESM modules and exact entry imports; editable locked DURPROJECT3; no dependencies or execution","project_source_import_cpp":"pinned flat typed C++17 namespace units and exact header prototypes; editable locked DURPROJECT3; no dependencies or execution","project_source_import_c":"pinned source-only C11 library durproject flat dp_ scalar units; exact manifest, canonical header prototypes and file hashes, dp_entry maps to main, editable locked DURPROJECT3; no arbitrary preprocessing, dependencies, execution or proof","project_dependency_intent":"canonical pinned local direct dependency edit plan and no-clobber dur.deps.next staging; no active edit, resolution or execution","project_dependency_activation":"pinned direct dependency proposal activation into a new isolated locked project; no active source or registry mutation, linking or execution","project_dependency_resolution":"pinned canonical local registry catalog and deterministic bounded direct numeric version selection; no linking, transitive resolution or execution","project_dependency_graph_resolution":"pinned complete external local dependency graph; deterministic bounded acyclic numeric backtracking and dependency-first order; no package-native metadata, linking or execution","project_dependency_graph_lock":"no-clobber dedicated external graph lock and independently pinned byte-exact canonical solver recheck; no active dependency change, linking or execution","package_canonical_metadata":"canonical pinned local package manifest/source/lock/IR hashes and logical resource envelope metadata plus independent byte-exact recheck; no execution or signature","registry_canonical_metadata":"read-only content-addressed package metadata and independent canonical verification via exact caller pin; no catalog trust, signature or execution","project_inventory":true,"project_pinned_verification":true,"portable_pinned_package":true,"local_data_chain":true,"project_profile":"DURPROJECT 2 single-entry or 3 explicitly listed flat multi-source; typed scalar locked; no dependency execution","machine_certification":false}"#,"\n").into()),
        ["check",input] if out.is_none()=>{let m=load_typed(input)?;Ok(format!("OK DURIR 8 i64-bool-checked ({} functions; no machine certification)\n",m.functions.len()))},
        ["ir",input]=>Ok(load_typed(input)?.encode()),
        ["run",input,flags @ ..]=>typed_run(input,flags),
        ["parallel",input,flags @ ..]=>typed_parallel(input,flags),
        ["flow",input,flags @ ..]=>typed_flow(input,flags),
        ["lower-flow",input,"--flow",path]=>Ok(genesis_typed_async::encode(&genesis_typed_async::lower(&load_typed(input)?,&read_text(path,16_384)?)?)),
        ["async-flow",input,flags @ ..]=>typed_async_flow(input,flags),
        ["shield",input,flags @ ..]=>typed_shield(input,flags),
        ["convert",input,"--to",target @ ("c"|"rust"|"python"|"go"|"javascript"|"js"|"cpp"|"c++"|"typescript"|"ts"|"java"|"wat"|"webassembly"|"zig"|"kotlin"|"csharp"|"cs"|"swift")]=>genesis_typed_morph::emit(&load_typed(input)?,target),
        ["recover",input]=>genesis_typed_aux::recover(&genesis_typed::decode(&ir_text(input)?)?),
        ["import",input,"--from",target @ ("c"|"rust"|"python"|"go"),"--ir",ir]=>{
            let ext=std::path::Path::new(input).extension().and_then(|v|v.to_str());
            let expected=match *target {"c"=>"c","rust"=>"rs","python"=>"py","go"=>"go",_=>unreachable!()};
            if ext!=Some(expected){return Err("Typed Morph metadata import: unexpected target extension".into());}
            genesis_typed_morph_import::import_verified(&read_text(input,32*1024*1024)?,&ir_text(ir)?,target)
        },
        ["import-source",input,"--from",target @ ("c"|"rust"|"python"|"go"|"javascript"|"js"|"java"|"typescript"|"ts"|"kotlin"|"csharp"|"cs"|"swift"|"zig"|"cpp"|"c++"|"wat"|"webassembly")]=>{
            let ext=std::path::Path::new(input).extension().and_then(|v|v.to_str());
            let expected=match *target {"c"=>"c","rust"=>"rs","python"=>"py","go"=>"go","javascript"|"js"=>"js","java"=>"java","typescript"|"ts"=>"ts","kotlin"=>"kt","csharp"|"cs"=>"cs","swift"=>"swift","zig"=>"zig","cpp"|"c++"=>"cpp","wat"|"webassembly"=>"wat",_=>unreachable!()};
            if ext!=Some(expected)&&!(expected=="js"&&ext==Some("mjs"))&&!(expected=="ts"&&ext==Some("mts")){return Err("Typed Morph source import: unexpected target extension".into());}
            let source=read_text(input,65_536)?;
            match *target {"c"=>genesis_typed_import_c::import_c(&source),"rust"=>genesis_typed_import_rust::import_rust(&source),"python"=>genesis_typed_import_python::import_python(&source),"go"=>genesis_typed_import_go::import_go(&source),"java"=>genesis_typed_import_js::import_java_named(&source,std::path::Path::new(input).file_stem().and_then(|v|v.to_str()).ok_or("Typed Java import: invalid filename")?),"typescript"|"ts"=>genesis_typed_import_js::import_typescript(&source),"kotlin"=>genesis_typed_import_kotlin::import_kotlin(&source),"csharp"|"cs"=>genesis_typed_import_csharp::import_csharp(&source),"swift"=>genesis_typed_import_swift::import_swift(&source),"zig"=>genesis_typed_import_zig::import_zig(&source),"cpp"|"c++"=>genesis_typed_import_cpp::import_cpp(&source),"wat"|"webassembly"=>genesis_typed_import_wat::import_wat(&source),_=>genesis_typed_import_js::import_js(&source)}
        },
        ["llvm",input,"--target",target @ ("arm64-macos"|"arm64-linux"|"x86_64-linux")]=>genesis_typed_llvm::emit(&load_typed(input)?,target),
        _=>Err(TYPED_USAGE.into()),
    }
}

// Always admit the exact source or canonical wire before emitting anything. No external program is executed here.
pub fn run(args: &[String]) -> Result<(), String> {
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let (argv, out) = match args.as_slice() {
        [rest @ .., "--out", path] if !path.is_empty() => (rest, Some(*path)),
        x => (x, None),
    };
    let text = match argv {
        ["typed","project","trinity",dir,"--to",target @ ("c"|"rust"|"go"|"cpp"),"--lock-sha256",pin,"--target-dir",exported,"--vectors",vectors,"--compiler",compiler,"--compiler-sha256",compiler_pin] if out.is_none() => {
            let (receipt,code)=genesis_project::typed_project_trinity(dir,target,pin,exported,vectors,compiler,compiler_pin);
            output(&receipt,None)?;
            if code!=0 { std::process::exit(code); }
            return Ok(());
        },
        ["typed","project","trinity",dir,"--to","python","--lock-sha256",pin,"--target-dir",exported,"--vectors",vectors,"--interpreter",interpreter,"--interpreter-sha256",interpreter_pin] if out.is_none() => {
            let (receipt,code)=genesis_project::typed_project_python_trinity(dir,pin,exported,vectors,interpreter,interpreter_pin);
            output(&receipt,None)?;
            if code!=0 { std::process::exit(code); }
            return Ok(());
        },
        ["typed","trinity",input,"--to","javascript","--vectors",vectors,"--node",node,"--node-sha256",pin] if out.is_none() => {
            let (receipt,code)=genesis_trinity::command(input,vectors,node,pin);
            output(&receipt,None)?;
            if code!=0 { std::process::exit(code); }
            return Ok(());
        },
        ["typed","object",input,"--target",target @ ("arm64-macos"|"arm64-linux"|"x86_64-linux"),"--llc",llc,"--llc-sha256",pin] => {
            let dest=out.ok_or("Turbo object: --out NEW.o required")?;
            let llvm=genesis_typed_llvm::emit(&load_typed(input)?,target)?;
            let receipt=genesis_object::emit(&llvm,target,std::path::Path::new(llc),pin,std::path::Path::new(dest))?;
            output(&receipt,None)?; return Ok(());
        },
        ["chain", rest @ ..] if out.is_none() => genesis_chain::command(rest)?,
        ["typed","project","fmt-check",dir] if out.is_none() => {
            let report=genesis_project::typed_format_project(dir)?;
            output(&report.json,None)?;
            return if report.clean { Ok(()) } else { Err("DPM: typed project needs formatting".into()) };
        }
        ["typed","project","test",dir] if out.is_none() => {
            let report=genesis_project::typed_test_project(dir)?;
            output(&report.json,None)?;
            return if report.passed { Ok(()) } else { Err("DPM: typed project tests failed".into()) };
        }
        ["typed", rest @ ..] if out.is_none() && matches!(rest, ["new", _] | ["project","lock"|"check"|"inventory"|"doc"|"build"|"run",_] | ["project","convert",_,"--to","c"|"rust"|"go"|"python"|"javascript"|"typescript"|"cpp"|"kotlin","--lock-sha256",_,"--into",_] | ["project","import-source",_,"--from","go"|"rust"|"c"|"python"|"typescript"|"javascript"|"cpp","--manifest-sha256",_,"--into",_] | ["project","verify-morph",_,"--to","c"|"rust"|"go"|"python"|"javascript"|"typescript"|"cpp"|"kotlin","--lock-sha256",_,"--target-dir",_] | ["project","verify"|"run-verified"|"pack",_,"--lock-sha256",_,"--budget",_] | ["project","cache-build"|"cache-restore",_,"--lock-sha256",_,"--cache",_] | ["project","audit",_,"--lock-sha256",_,"--deps-sha256",_,"--registry",_,"--budget",_] | ["project","deps-plan"|"deps-lock",_,"--lock-sha256",_,"--registry",_,"--budget",_,..] | ["project","deps-edit-plan"|"deps-edit-lock",_,"--lock-sha256",_,"--deps-sha256",_,"--registry",_,"--budget",_,..] | ["project","deps-activate",_,"--lock-sha256",_,"--deps-sha256",_,"--proposed-sha256",_,"--registry",_,"--budget",_,"--into",_] | ["project","deps-resolve",_,"--lock-sha256",_,"--registry",_,"--catalog-sha256",_,"--budget",_,..] | ["project","deps-resolve-graph",_,"--lock-sha256",_,"--registry",_,"--catalog-sha256",_,"--graph",_,"--graph-sha256",_,"--budget",_,..] | ["project","deps-graph-lock",_,"--lock-sha256",_,"--registry",_,"--catalog-sha256",_,"--graph",_,"--graph-sha256",_,"--budget",_,..] | ["project","deps-verify-graph-lock",_,"--lock-sha256",_,"--registry",_,"--catalog-sha256",_,"--graph",_,"--graph-sha256",_,"--graph-lock-sha256",_,"--budget",_] | ["registry","catalog",_,"--budget",_] | ["registry","metadata",_,"--sha256",_,"--budget",_] | ["registry","verify-metadata",_,"--sha256",_,"--metadata",_,"--metadata-sha256",_,"--budget",_] | ["package","metadata",_,"--sha256",_,"--budget",_] | ["package","verify-metadata",_,"--sha256",_,"--metadata",_,"--metadata-sha256",_,"--budget",_] | ["package","verify"|"run-verified",_,"--sha256",_,"--budget",_] | ["project","verify"|"run-verified",_,"--lock-sha256",_,"--budget",_,"--slot-budget",_] | ["package","verify"|"run-verified",_,"--sha256",_,"--budget",_,"--slot-budget",_] | ["package","import",_,"--sha256",_,"--budget",_,"--into",_] | ["registry","publish",_,_,"--sha256",_,"--budget",_] | ["registry","publish",_,_,"--sha256",_,"--budget",_,"--slot-budget",_] | ["registry","verify"|"run-verified",_,"--sha256",_,"--budget",_] | ["registry","verify"|"run-verified",_,"--sha256",_,"--budget",_,"--slot-budget",_] | ["registry","restore",_,"--sha256",_,"--budget",_,"--into",_] | ["registry","restore",_,"--sha256",_,"--budget",_,"--slot-budget",_,"--into",_] | ["registry","inventory",_,"--budget",_] | ["registry","inventory",_,"--budget",_,"--slot-budget",_]) => genesis_project::typed_command(rest)?,
        ["typed", rest @ ..] => typed_command(rest,out)?,
        ["--version"] if out.is_none() => "DUR Genesis 3.0.0-dev (IR1/IR2/IR3/IR4/IR5/IR6/IR7 experimental)\n".to_owned(),
        ["--help" | "-h"] if out.is_none() => format!("{USAGE}\n"),
        ["check", input] if out.is_none() => {
            let module = load(input)?;
            let encoded = module.encode();
            format!("OK {} ({} functions; no machine certification)\n", encoded.lines().next().ok_or("missing IR profile")?, module.functions.len())
        }
        ["capabilities"] if out.is_none() => concat!(r#"{"stage":"experimental","formats":["DURIR 1 i64-checked","DURIR 2 i64-checked","DURIR 3 i64-checked","DURIR 4 i64-checked","DURIR 5 i64-checked","DURIR 6 i64-checked","DURIR 7 i64-checked"],"source":"signed int64; immutable locals; nonrecursive calls; checked add/sub/mul/neg/div/rem; signed i64 bitwise and/or/xor/not; checked signed shl/shr (counts 0..63, signed left overflow traps); signed comparisons; Boolean literals and short-circuit logical AND OR NOT in nested terminal lazy conditionals (depth <= 16)","export":["c","rust","python","go"],"llvm_targets":["arm64-macos","arm64-linux","x86_64-linux"],"machine_certification":"not provided by this CLI; separate limited Sentinel checker","reference_executor":"genesis-vm-v1","trace":"bounded before/after snapshots","shield":"pure scalar static resource envelope; not OS isolation","metadata_recovery":true,"canonical_c_rust_import":true,"bounded_source_import":["c","rust","python"],"local_project":"single-entry content-locked; no resolved dependencies or network","project_test":"nullary test_ functions; 1..32 tests; zero passes; nonzero or trap fails; bounded fuel","universal_import":false,"native_m5_verified":false}"#, "\n").to_owned(),
        ["project","test",dir] | ["test",dir] if out.is_none()=>{
            let report=genesis_project::test_project(dir)?;
            output(&report.json,None)?;
            return if report.passed {Ok(())} else {Err("DPM: project tests failed".into())};
        }
        ["new", _] | ["project", "lock" | "check" | "build" | "run", _] if out.is_none() => genesis_project::command(argv)?,
        ["run", input, flags @ ..] => vm_command(input, flags)?,
        ["shield", input, flags @ ..] => shield_command(input, flags)?,
        ["ir", input] => load(input)?.encode(),
        ["convert", input, "--to", target @ ("c" | "rust")] => {
            genesis_morph::emit(&load(input)?, target)?
        }
        ["convert", input, "--to", "python"] => genesis_python::emit(&load(input)?)?,
        ["convert", input, "--to", "go"] => genesis_go::emit(&load(input)?)?,
        ["recover", ir] => genesis_recover::recover(&genesis::decode(&ir_text(ir)?)?)?,
        ["import", input, "--from", target @ ("c" | "rust"), "--ir", ir] => {
            let ext = std::path::Path::new(input).extension().and_then(|v|v.to_str());
            if ext != Some(if *target=="c" {"c"} else {"rs"}) {return Err("Morph: unexpected target source extension".into());}
            genesis_morph_import::import_verified(&read_text(input, 32 * 1024 * 1024)?, &ir_text(ir)?, target)?
        }
        ["import-source", input, "--from", target @ ("c" | "rust" | "python")] => {
            let ext = std::path::Path::new(input).extension().and_then(|v| v.to_str());
            let expected = match *target { "c" => "c", "rust" => "rs", _ => "py" };
            if ext != Some(expected) {
                return Err("Morph: unexpected target source extension".into());
            }
            let source = read_text(input, 65_536)?;
            match *target {
                "c" => genesis_import_c::import_c(&source)?,
                "rust" => genesis_import_rust::import_rust(&source)?,
                _ => genesis_import_python::import_python(&source)?,
            }
        }
        ["llvm", input, "--target", target @ ("arm64-macos" | "arm64-linux" | "x86_64-linux")] => {
            genesis_llvm::emit(&load(input)?, target)?
        }
        _ => return Err(USAGE.to_owned()),
    };
    output(&text, out)
}
