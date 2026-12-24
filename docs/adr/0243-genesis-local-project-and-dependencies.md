# ADR 0243 — content-locked local Genesis project and pinned offline dependency adapter

Experimental and deliberately split. A project is one pure Genesis entry source file; the Genesis compiler does not yet link dependencies or compile arbitrary module graphs. The new project commands do not alter historical `dur build FILE FILE.durb` or `dur run FILE.durb`.

## Project and lock

`dur-genesis new DIR` (also `dur new DIR`) exclusively creates a directory named by a portable lowercase slug, a canonical UTF-8/ASCII `dur.project`, and the default `main.dur` starter. It refuses to overwrite an existing directory. Manifest format:

```text
DURPROJECT 1
name alpha
version 0.1.0
entry main.dur
```

Only one regular, local `.dur` basename is supported. Strict version fields and no additional manifest keys. `project lock DIR` lowers the actual source and emits a canonical `DURLOCK 1` with SHA-256 digests of the exact manifest, source and canonical lowered IR. All three are independently recomputed before `project check/build/run DIR`, which refuse a missing, stale or malformed lock. Build writes a new `project.durir` without replacement; run executes the locked in-memory module in the bounded Genesis reference VM. No native binary emission, machine certification, network, automatic package installation, arbitrary command execution, or sandbox. The lock protects consistency of selected bytes, not authorship; a trusted local owner and stable project directory are assumptions. Direct link/reparse entries are rejected; concurrent hostile filesystem changes are outside the contract. Outputs publish through exclusive same-filesystem hard links, fail closed when unavailable. No automatic lock update or deletion; inspect changes and preserve/move the old lock before creating a new one.

Use vetted pinned RustCrypto `sha2` 0.10.9 (existing host runtime dependency family), lock all transitive package checksums, preserve legacy `ethnum` version. No new custom crypto.

## Independent offline dependency envelope

`tools/genesis/dpm_resolve.py` wraps the already implemented offline bounded legacy resolver and validates source-object pins and graph. The caller supplies the pinned index and local requirements. It returns a distinct `dur-genesis-offline-dependencies/1` envelope with exact requirements/index hashes, resolved workspace metadata and canonical workspace lock hash, published exclusively. It does not modify the source workspace or execute a compiler, fetch any registry or stage packages automatically. Dependency metadata verification must not be represented as Genesis compile/link support. See [offline adapter usage](../GENESIS-DPM-OFFLINE-DEPS-RU.md).
