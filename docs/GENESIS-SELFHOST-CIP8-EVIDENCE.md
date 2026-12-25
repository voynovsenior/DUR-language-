# CIP8 graph resource evidence
A separate native DUR evidence generator and verifier. CIP8 is exactly 57
bytes: magic, SHA-256 digest of the complete CIB8 graph, three stage rows
(each six unsigned bytes: stage number, helper target, true-path charged count,
false-path charged count, maximum helper logical live cells, existing graph
slot count), then total upper fuel bound (u16 LE) and logical slot envelope
(u8). For straight-line helpers both counts coincide.
The verifier first revalidates the entire graph and helper IR, independently
walks both static PC paths, counts abstract live cells, and cross-checks the
aggregate against the separately implemented CIR8 bound. It rejects stale
hash pins, noncanonical data, modified claims or unsupported graphs. It does
not execute helper arithmetic or infer path feasibility; considering both
paths is deliberately conservative. These are reproducible, hash-bound
resource analysis records, not signed or mathematical proof certificates,
nor a replacement for execution metering or OS limits. No old wire formats
or adapters change.
