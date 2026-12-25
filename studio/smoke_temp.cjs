'use strict';
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');

// Simulated native pickers must return canonical paths, just as required by
// the production identity checks. Never canonicalize a user-selected file
// here: doing so would turn a rejected leaf symlink into an accepted target.
async function pickerFixtureDir(prefix, base=os.tmpdir()){
  if(!/^[a-z-]+-$/.test(prefix))throw Error('Invalid fixture prefix');
  return fs.mkdtemp(path.join(await fs.realpath(base),prefix));
}
module.exports={pickerFixtureDir};
