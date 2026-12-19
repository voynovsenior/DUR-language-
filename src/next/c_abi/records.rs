//! Explicit hosted-only ABI for passing bounded flat integer records by value.
use super::{encoded, json_text, safe_c_name, Program, Type};
use std::fmt::Write as _;

pub(super) struct Record {
    pub name: String,
    pub tag: String,
    fields: Vec<String>,
}

pub(super) fn collect(p: &Program, stem: &str) -> Result<Vec<Record>, String> {
    if !(1..=16).contains(&p.structs.len()) {
        return Err("C record ABI v1 expects 1..=16 flat records".into());
    }
    p.structs.iter().map(|d| {
        if !d.type_params.is_empty() || !safe_c_name(&d.name)
            || !(1..=4).contains(&d.fields.len())
            || d.fields.iter().any(|(ty, name)| *ty != Type::Int || !safe_c_name(name))
        {
            return Err(format!("C record ABI v1: {} must be a named flat record with 1..=4 portable int64 fields", d.name));
        }
        Ok(Record {
            name: d.name.clone(), tag: format!("{stem}_record_{}", d.name),
            fields: d.fields.iter().map(|(_, name)| name.clone()).collect(),
        })
    }).collect()
}

impl Record {
    pub fn declare(&self, rust: &mut String, header: &mut String) {
        let ident = encoded("DurRecord", &self.name);
        writeln!(
            rust,
            "#[repr(C)] #[derive(Clone, Copy)] pub struct {ident} {{"
        )
        .unwrap();
        writeln!(header, "struct {} {{", self.tag).unwrap();
        for field in &self.fields {
            writeln!(rust, "    dur_{field}: i64,").unwrap();
            writeln!(header, "    int64_t dur_{field};").unwrap();
        }
        header.push_str("};\n");
        writeln!(header, "DUR_RECORD_ABI_V1_LAYOUT_ASSERT(sizeof(struct {}) == {} && DUR_RECORD_ABI_V1_LAYOUT_ALIGN(struct {}) == 8, \"DUR record layout mismatch\");", self.tag, self.fields.len()*8, self.tag).unwrap();
        for (index, field) in self.fields.iter().enumerate() {
            writeln!(header, "DUR_RECORD_ABI_V1_LAYOUT_ASSERT(offsetof(struct {}, dur_{field}) == {}, \"DUR record field offset mismatch\");", self.tag, index*8).unwrap();
        }
        rust.push_str("}\nconst _: () = {\n");
        writeln!(
            rust,
            "    assert!(core::mem::size_of::<{ident}>() == {});",
            self.fields.len() * 8
        )
        .unwrap();
        writeln!(rust, "    assert!(core::mem::align_of::<{ident}>() == 8);").unwrap();
        for (index, field) in self.fields.iter().enumerate() {
            writeln!(
                rust,
                "    assert!(core::mem::offset_of!({ident}, dur_{field}) == {});",
                index * 8
            )
            .unwrap();
        }
        rust.push_str("};\n");
    }

    pub fn describe(&self, out: &mut String) {
        out.push_str("{\"name\":");
        json_text(out, &self.name);
        out.push_str(",\"tag\":");
        json_text(out, &self.tag);
        write!(
            out,
            ",\"size\":{},\"align\":8,\"field_type\":\"int64_t\",\"fields\":[",
            self.fields.len() * 8
        )
        .unwrap();
        for (index, field) in self.fields.iter().enumerate() {
            if index != 0 {
                out.push(',');
            }
            out.push_str("{\"name\":");
            json_text(out, field);
            out.push_str(",\"member\":");
            json_text(out, &format!("dur_{field}"));
            write!(out, ",\"offset\":{}}}", index * 8).unwrap();
        }
        out.push_str("]}");
    }
}
