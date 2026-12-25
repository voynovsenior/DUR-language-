"""One intentional standalone JS path fix; all other export bytes remain exact."""
OLD_IMPORT = b"import { pathToFileURL } from 'node:url';"
NEW_IMPORT = b"import { fileURLToPath } from 'node:url';\nimport { realpathSync } from 'node:fs';"
OLD_ENTRY = b"if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {"
NEW_ENTRY = b"""function durIsMain() {
    const entry = process.argv[1];
    if (!entry || entry === '-' || process.execArgv.some(arg =>
        arg === '-e' || arg === '--eval' || arg === '-p' || arg === '--print' ||
        arg.startsWith('--eval=') || arg.startsWith('--print='))) return false;
    try {
        return realpathSync(fileURLToPath(import.meta.url)) === realpathSync(entry);
    } catch { return false; }
}
if (durIsMain()) {"""

def expected_export(old:bytes, lang:str, allow_js_realpath_delta:bool=False)->bytes:
    if lang not in ('javascript','js') or not allow_js_realpath_delta:
        return old
    if old.count(OLD_IMPORT)==1 and old.count(OLD_ENTRY)==1 and NEW_IMPORT not in old and NEW_ENTRY not in old:
        return old.replace(OLD_IMPORT,NEW_IMPORT,1).replace(OLD_ENTRY,NEW_ENTRY,1)
    if old.count(NEW_IMPORT)==1 and old.count(NEW_ENTRY)==1 and OLD_IMPORT not in old and OLD_ENTRY not in old:
        return old
    raise AssertionError("unrecognized historical JS entry wrapper; refusing byte exception")
