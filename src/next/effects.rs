//! Check opt-in purity on the resolved, fully type-checked call graph.
use super::ast::{Function, Program};
use std::collections::{btree_map::Entry, BTreeMap, BTreeSet, VecDeque};

pub(super) fn check<'a>(
    program: &'a Program,
    calls: &BTreeSet<(&'a str, &'a str)>,
    mut direct: BTreeMap<&'a str, &'static str>,
    pure_methods: &BTreeSet<&'a str>,
) -> Result<(), String> {
    let promised = |f: &Function| f.pure || pure_methods.contains(f.name.as_str());
    if !program.functions.iter().any(promised) {
        return Ok(());
    }
    for f in &program.functions {
        if f.params
            .iter()
            .any(|(t, _)| t.reference().is_some_and(|(_, exclusive)| exclusive))
        {
            direct
                .entry(f.name.as_str())
                .or_insert("exclusive reference parameter");
        }
    }
    if direct.is_empty() {
        return Ok(());
    }
    let mut callers = BTreeMap::<_, Vec<_>>::new();
    for &(from, to) in calls {
        callers.entry(to).or_default().push(from);
    }

    // One iterative multi-source BFS. Each function is queued once, even
    // in a recursive component. The successor map is also a shortest witness.
    let mut next = BTreeMap::new();
    let mut queue = VecDeque::new();
    for &f in direct.keys() {
        next.insert(f, None);
        queue.push_back(f);
    }
    while let Some(to) = queue.pop_front() {
        if let Some(incoming) = callers.get(to) {
            for &from in incoming {
                if let Entry::Vacant(slot) = next.entry(from) {
                    slot.insert(Some(to));
                    queue.push_back(from);
                }
            }
        }
    }
    for f in program.functions.iter().filter(|f| promised(f)) {
        let mut current = f.name.as_str();
        if !next.contains_key(current) {
            continue;
        }
        let mut path = vec![current];
        let mut omitted = false;
        while let Some(&Some(to)) = next.get(current) {
            current = to;
            if path.len() < 8 {
                path.push(to);
            } else {
                omitted = true;
            }
        }
        if omitted {
            path.extend(["...", current]);
        }
        return Err(format!(
            "pure function {} has external effect: {} -> {}",
            f.name,
            path.join(" -> "),
            direct[current]
        ));
    }
    Ok(())
}
