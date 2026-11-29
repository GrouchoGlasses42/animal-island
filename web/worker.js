/* Runs the ROM builder (Python, via Pyodide) off the main thread.
 * Messages in:  {type: "inspect", disc}  /  {type: "build", disc, options}
 *               disc = a File, or {url, size} (test mode: read over HTTP range requests)
 * Messages out: {type: "status", text}, {type: "ready"}, {type: "inspect", result},
 *               {type: "done", rom, info}, {type: "error", message}
 */
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/";
importScripts(PYODIDE + "pyodide.js", "https://cdn.jsdelivr.net/npm/fzstd@0.1.1/umd/index.js");

const status = (text) => postMessage({ type: "status", text });

// --- synchronous access to the disc image (workers may read Files and do XHR synchronously) ---
let readDisc = null;
function useDisc(disc) {
  if (disc instanceof Blob) {
    const fr = new FileReaderSync();
    readDisc = (off, n) => new Uint8Array(fr.readAsArrayBuffer(disc.slice(off, off + n)));
    return disc.size;
  }
  readDisc = (off, n) => {
    const x = new XMLHttpRequest();
    x.open("GET", disc.url, false);
    x.responseType = "arraybuffer";
    x.setRequestHeader("Range", `bytes=${off}-${off + n - 1}`);
    x.send();
    return new Uint8Array(x.response);
  };
  return disc.size;
}
self.readDisc = (off, n) => readDisc(off, n);
self.zstdDecompress = (data) => fzstd.decompress(data);

// --- Python ---
async function boot() {
  status("Python starts…");
  const py = await loadPyodide({ indexURL: PYODIDE });
  status("The builder loads…");
  const files = await (await fetch("manifest.json")).json();
  for (const path of files) {
    const data = new Uint8Array(await (await fetch(path)).arrayBuffer());
    const dest = "/app/" + path.replace(/^py\//, "");
    py.FS.mkdirTree(dest.slice(0, dest.lastIndexOf("/")));
    py.FS.writeFile(dest, data);
  }
  py.runPython("import sys; sys.path.insert(0, '/app'); import webglue");
  return py.pyimport("webglue");
}
const ready = boot().then(
  (glue) => { postMessage({ type: "ready" }); return glue; },
  (e) => { postMessage({ type: "error", message: "The builder did not start: " + e }); throw e; });

onmessage = async ({ data: msg }) => {
  let glue;
  try { glue = await ready; } catch { return; }
  try {
    const size = useDisc(msg.disc);
    if (msg.type === "inspect") {
      postMessage({ type: "inspect", result: JSON.parse(glue.inspect(size)) });
    } else if (msg.type === "build") {
      status("The builder makes your ROM…");
      const t0 = performance.now();
      const [romProxy, info] = glue.build(size, JSON.stringify(msg.options)).toJs();
      const rom = romProxy instanceof Uint8Array ? romProxy : new Uint8Array(romProxy);
      postMessage({ type: "done", rom, info: { ...JSON.parse(info), seconds: (performance.now() - t0) / 1000 } },
                  [rom.buffer]);
    }
  } catch (e) {
    const text = String(e && e.message || e);
    const last = text.trim().split("\n").pop();             // a Python traceback ends with "Error: message"
    postMessage({ type: "error", message: last.replace(/^\w+Error: /, "") || text, detail: text });
  }
};
