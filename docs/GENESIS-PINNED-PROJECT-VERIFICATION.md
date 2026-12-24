# Experimental typed DPM: independently pinned build verification

Existing DURPROJECT 2 and 3, DURLOCK 2 and 3 and IR8 are unchanged.
From a previously reviewed, trusted source of the expected **lock SHA-256**:

```
dur-genesis typed project verify ./my-project --lock-sha256 <64-lowercase-hex> --budget 100
dur-genesis typed project run-verified ./my-project --lock-sha256 <64-lowercase-hex> --budget 100
```

Preparation uses the existing `typed project lock DIR` and `typed project build DIR`.
The independently supplied digest should be kept outside the project by the
reviewer; computing a fresh digest from the suspect project does not establish
authenticity. There is no signing or trust store provided here. For a known
trusted lock, use a SHA-256 implementation (e.g. `sha256sum dur.lock`) to create
the pin, not a purported digest from an uncontrolled package.

Both commands require canonical lowercase SHA-256 and canonical decimal
budget 1..65536. The project is admitted again from its bounded source
snapshot; its lock bytes must match the generated canonical lock exactly and
the separately supplied pin. Its *existing* built `project.durir` must match
canonical generated IR byte-for-byte; missing, altered, oversized or nonregular
artifact fails. The compiler calculates the conservative typed Shield main
function fuel/stack/local/call envelope and refuses a budget below its bound.
The verifier neither creates files nor executes project code. The run command
then executes only the exact admitted in-memory module in the pure typed VM
using the supplied fuel, not an external artifact or re-opened source. Returned
integer or typed trap is reported explicitly, with actual fuel. A trap is an
execution outcome, not proof of successful computation. The JSON profile
`genesis-typed-project-verified-v1` identifies exact lock and IR digests, budget,
resources and whether execution occurred.

Scope: this is a content-identity check against a caller's trusted pin and a
static resource bound for pure IR, not machine certification, OS isolation,
identity verification, package signing or dependency resolution. No network,
installer, shell, arbitrary commands or native code execution. Filesystem
model remains the existing local DPM one: regular roots/files, no final
symlink/reparse point, bounded reads, cooperative working directory, no promise
of resistance to adversarial concurrent mutation or ancestor directory aliases.
The existing unpinned `run` is separate and unchanged. Historical wire formats
and prior project commands are not rewritten.
