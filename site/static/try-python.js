// Runs Python in a worker, so a slow or endless loop never freezes the page.
// 0.27.7 is Python 3.12, the version the platform uses.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.mjs";

const python = (async () => {
  const [{ loadPyodide }, harness] = await Promise.all([
    import(PYODIDE),
    fetch(new URL("harness.py", import.meta.url)).then((response) => response.text()),
  ]);
  const runtime = await loadPyodide();
  runtime.runPython(harness);
  return runtime;
})();
python.catch(() => {}); // reported to whoever asks for a run

onmessage = async ({ data }) => {
  try {
    const runtime = await python;
    if (data.includes("zoneinfo")) await runtime.loadPackage("tzdata");
    postMessage({ state: "running" });
    postMessage({ state: "done", runs: JSON.parse(runtime.globals.get("main")(data)) });
  } catch (error) {
    postMessage({ state: "failed", message: String(error.message || error) });
  }
};
