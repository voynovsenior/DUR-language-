# ADR 0182: prune impossible offline resolver branches before cache reads

When a selected dependency introduces constraints on a pending package,
the pinned index itself may show that no version fits. Detect that before
selecting another package or opening its cached source. This prunes only
branches with no solution. It retains existing lexicographic package order,
descending stable version preference, the search limits, and all source
pin and graph validations on inspected and selected objects. The pinned
index remains the only source of version candidates. This does not add
network resolution, a new lock format, or transitive range syntax.
