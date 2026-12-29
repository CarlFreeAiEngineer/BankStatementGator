// The gator, running inside the page. This is the same Python program people
// download; nothing here is rewritten for the web.
import { loadPyodide } from './py/pyodide.mjs';

const base = new URL('./py/', import.meta.url).href;
let py;

const ready = (async () => {
  const { packages, wheels } = await (await fetch(base + 'wheels.json')).json();
  py = await loadPyodide({ indexURL: base, packageBaseUrl: base });
  await py.loadPackage(packages, { messageCallback() {} });
  for (const name of wheels) {
    py.unpackArchive(await (await fetch(base + name)).arrayBuffer(), 'whl');
  }
  py.runPython(`
import contextlib, io, os, sys, types
# The PDF library wants this one for drawing pages as pictures, which the gator never does.
sys.modules["pypdfium2"] = types.ModuleType("pypdfium2")
os.environ["BSGATOR_HOME"] = "/home/pyodide/gator"
from pathlib import Path
from bankstatementgator import cli

def gator(args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            cli.main(list(args))
        except SystemExit:
            pass
    return out.getvalue()

def pile(folder):
    return [[p.name, p.stat().st_size] for p in sorted(Path(folder).iterdir()) if p.is_file()]
`);
})();

const jobs = {
  gator: (args) => py.globals.get('gator')(args),
  pile: (folder) => py.globals.get('pile')(folder).toJs(),
  save: ({ folder, files }) => {
    py.FS.mkdirTree(folder);
    for (const f of files) py.FS.writeFile(`${folder}/${f.name.replace(/[/\\]/g, '_')}`, new Uint8Array(f.data));
  },
  read: (path) => py.FS.readFile(path),
};

onmessage = async ({ data: { id, job, arg } }) => {
  try {
    await ready;
    postMessage({ id, result: job === 'ready' ? true : jobs[job](arg) });
  } catch (err) {
    postMessage({ id, error: String(err.message || err) });
  }
};
