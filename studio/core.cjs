'use strict';
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { execFile } = require('node:child_process');
const LIMIT = 65536;
const SAMPLE = '// Первый проект на DUR\nint main() {\n    int answer = 6 * 7;\n    return answer;\n}\n';

function validateText(text) {
  if (typeof text !== 'string' || Buffer.byteLength(text, 'utf8') > LIMIT)
    throw Error('Размер файла превышает 64 КиБ.');
}
async function load(file) {
  const stat = await fs.lstat(file);
  if (!stat.isFile() || stat.size > LIMIT) throw Error('Нужен обычный текстовый файл до 64 КиБ.');
  const handle = await fs.open(file, 'r');
  try {
    const buffer = Buffer.alloc(LIMIT + 1);
    const { bytesRead } = await handle.read(buffer, 0, buffer.length, 0);
    if (bytesRead > LIMIT) throw Error('Размер файла превышает 64 КиБ.');
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, bytesRead));
  } finally { await handle.close(); }
}

function call(binary, args, dir) {
  return new Promise((resolve) => execFile(binary, args, {
    cwd: dir, timeout: 10000, maxBuffer: 128 * 1024, windowsHide: true,
    encoding: 'utf8', shell: false
  }, (error, stdout, stderr) => resolve({
    ok: !error, stdout, stderr: stderr || (error ? error.message : '')
  })));
}
async function execute(binary, mode, text) {
  validateText(text);
  if (!['run', 'check'].includes(mode)) throw Error('Неизвестная команда.');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'dur-studio-'));
  const started = Date.now();
  try {
    const source = path.join(dir, 'buffer.dur'), code = path.join(dir, 'buffer.durb');
    await fs.writeFile(source, text, { flag: 'wx' });
    let r = mode === 'check' ? await call(binary, ['check', source], dir) :
      await call(binary, ['build', source, code], dir);
    if (mode === 'run' && r.ok) r = await call(binary, ['run', code], dir);
    return { ...r, elapsed: Date.now() - started };
  } finally { await fs.rm(dir, { recursive: true, force: true }); }
}
// A separate bounded Genesis conversion path; target and source are the only
// renderer inputs. Never execute generated output or renderer-chosen files.
async function morphPreview(binary, target, text) {
  validateText(text);
  if (!['c', 'rust', 'python'].includes(target)) throw Error('Неизвестный язык Morph.');
  if (typeof binary !== 'string' || !binary) throw Error('DUR Genesis недоступен.');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'dur-morph-'));
  const started = Date.now();
  try {
    const source = path.join(dir, 'buffer.dur');
    await fs.writeFile(source, text, { flag: 'wx', mode: 0o600 });
    const result = await call(path.resolve(binary), ['convert', source, '--to', target], dir);
    // Do not display a partial conversion if a child exceeded the timeout or
    // output limit. Fail closed and allow the next preview to try again.
    return { ok: result.ok, stdout: result.ok ? result.stdout : '',
      stderr: result.stderr.slice(0, 4096), elapsed: Date.now() - started };
  } finally { await fs.rm(dir, { recursive: true, force: true }); }
}
async function indexProject(root) {
  const entries = [], skip = new Set(['node_modules','target','vendor','dist','build']);
  let truncated = false, visited = 0;
  async function visit(dir, depth) {
    if (depth > 8 || visited >= 3000 || entries.length >= 400) { truncated = true; return; }
    const items = (await fs.readdir(dir, { withFileTypes: true })).sort((a,b) =>
      Number(b.isDirectory())-Number(a.isDirectory()) || a.name.localeCompare(b.name));
    for (const item of items) {
      if (++visited > 3000 || entries.length >= 400) { truncated = true; return; }
      if (item.name.startsWith('.') || item.isSymbolicLink() || skip.has(item.name)) continue;
      const abs = path.join(dir, item.name);
      if (item.isDirectory()) { try { await visit(abs, depth + 1); } catch { truncated = true; } }
      else if (item.isFile() && /\.dur$/i.test(item.name)) entries.push(path.relative(root, abs));
    }
  }
  await visit(root, 0);
  return { entries, truncated };
}
module.exports = { SAMPLE, validateText, execute, morphPreview, indexProject, load };
