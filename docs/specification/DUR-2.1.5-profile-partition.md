# Ordinary and deterministic source profile boundaries (draft)

The same compiler and source must accept each fixture in the ordinary
frontend. Its deterministic check then either accepts a supported program
or reports the defined profile rejection, without doing code generation.

The [tracked observations](DUR-2.1.5-profile-partition-observations.json)
distinguish core Boolean/signed input, pure scoped imports, types outside
the restricted profile, and host calls in otherwise unused functions or
unreachable branches. They include separate executable assertions of
deterministic exclusion for arrays, nominal Copy records, and standard
sums, including an unused array parameter and an unused scalar sum result.
Selected negative profile cases link to an existing draft rule through
`draft_rule`; inventory verification rejects unknown links. They also check all ten ordinary integer widths other than the
deterministic signed int64, nine of them in an otherwise unused function. Above-cap verified IR functions that are valid on the ordinary
checked AST are a different concern; these fixtures do not expect those
programs to fail ordinary checking.

Run `python3 tools/release/profile_partition215.py --compiler /path/to/dur-next`.
The tool compares exact checked diagnostics using a PATH without Rust or
Cargo. It builds and executes no fixture, proves no runtime semantics,
and does not authorize publication.
