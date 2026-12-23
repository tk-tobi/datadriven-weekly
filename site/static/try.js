// The "Try it" page: run the reader's code on the sample and mark every cell.
const DUCKDB = "https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/";
const LIMIT_S = 15;

const $ = (id) => document.getElementById(id);
const task = JSON.parse($("task").textContent);
const editor = $("code");
const guess = $("guess-text");
const status = $("status");

/* Saved work ------------------------------------------------------------- */

const saved = (() => {
  try { return JSON.parse(localStorage.getItem("ddw-try")) || {}; } catch { return {}; }
})();
const mine = (saved[task.week] ||= {});
function save(change) {
  Object.assign(mine, change);
  try { localStorage.setItem("ddw-try", JSON.stringify(saved)); } catch { /* private mode */ }
}
editor.value = mine.code ?? task.starter;
guess.value = mine.guess ?? "";
editor.addEventListener("input", () => save({ code: editor.value }));
guess.addEventListener("input", () => save({ guess: guess.value }));

$("reset").addEventListener("click", () => {
  if (editor.value !== task.starter && !confirm("Replace your code with the starter?")) return;
  editor.value = task.starter;
  save({ code: undefined });
  editor.focus();
});

// Tab indents. Escape first, then Tab, moves on to the next control.
let leaving = false;
editor.addEventListener("blur", () => { leaving = false; });
editor.addEventListener("keydown", (event) => {
  if (event.key === "Escape") { leaving = true; return; }
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    $("run").click();
    return;
  }
  const start = editor.value.lastIndexOf("\n", editor.selectionStart - 1) + 1;
  const before = editor.value.slice(start, editor.selectionStart);
  const insert = (text) => {
    event.preventDefault();
    editor.setRangeText(text, editor.selectionStart, editor.selectionEnd, "end");
    editor.dispatchEvent(new Event("input"));
  };
  if (event.key === "Tab" && !event.shiftKey && !leaving) insert("    ");
  if (event.key === "Enter") insert(`\n${before.match(/^\s*/)[0]}${/:\s*$/.test(before) && task.language === "python" ? "    " : ""}`);
  leaving = false;
});

/* Running ---------------------------------------------------------------- */

const tooLong = () => new Error(`Stopped after ${LIMIT_S} seconds. Is there a loop that never ends?`);
const offline = (what) => new Error(`${what} could not be loaded. Check your connection and run it again.`);

let worker;
function runPython(source, runs) {
  if (!worker) status.textContent = "Loading Python, about 6 MB. This happens once.";
  worker ||= new Worker(new URL("try-python.js", import.meta.url), { type: "module" });
  return new Promise((resolve, reject) => {
    let timer;
    const stop = (error) => {
      clearTimeout(timer);
      worker.terminate();
      worker = undefined;
      reject(error);
    };
    worker.onerror = () => stop(offline("Python"));
    worker.onmessage = ({ data }) => {
      if (data.state === "running") {
        status.textContent = "Running…";
        timer = setTimeout(() => stop(tooLong()), LIMIT_S * 1000);
      } else if (data.state === "failed") {
        stop(/import|fetch|load/i.test(data.message) ? offline("Python") : new Error(data.message));
      } else {
        clearTimeout(timer);
        resolve(data.runs);
      }
    };
    worker.postMessage(JSON.stringify({ source, runs }));
  });
}

let database;
async function openDatabase() {
  status.textContent = "Loading DuckDB, about 8 MB. This happens once.";
  const duckdb = await import(`${DUCKDB}+esm`);
  const script = new Blob([`importScripts("${DUCKDB}dist/duckdb-browser-eh.worker.js")`], { type: "text/javascript" });
  const thread = new Worker(URL.createObjectURL(script));
  const engine = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), thread);
  await engine.instantiate(`${DUCKDB}dist/duckdb-eh.wasm`);
  const connection = await engine.connect();
  await connection.query(task.setup);
  return { connection, thread };
}
async function runSql(source) {
  try {
    database ||= await openDatabase();
  } catch {
    throw offline("DuckDB");
  }
  status.textContent = "Running…";
  const { connection, thread } = database;
  const rowsOf = async (sql) => (await connection.query(sql)).toArray().map((row) => row.toJSON());
  const work = (async () => {
    try {
      await connection.query(`CREATE OR REPLACE TEMP TABLE answer AS ${source.trim().replace(/;\s*$/, "")}`);
      const types = Object.fromEntries((await rowsOf("DESCRIBE answer")).map((c) => [c.column_name, c.column_type]));
      const rows = await rowsOf("SELECT COLUMNS(*)::VARCHAR FROM answer LIMIT 500");
      return { error: null, printed: "", rows: rows.map((row) => sqlRow(row, types)) };
    } catch (error) {
      return { error: String(error.message), printed: "", rows: [] };
    }
  })();
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => { thread.terminate(); database = undefined; reject(tooLong()); }, LIMIT_S * 1000);
  });
  try {
    return [await Promise.race([work, limit])];
  } finally {
    clearTimeout(timer);
  }
}

// SQL cells become JSON text like Python's, read the way the brief says:
// numbers at their scale, true and false as 1 and 0.
function sqlCell(column, value, isText) {
  if (value === null || value === undefined) return "null";
  if (column.type === "NUMERIC" && value !== "" && Number.isFinite(Number(value))) {
    return JSON.stringify(Number(value).toFixed(column.scale ?? 2));
  }
  if (column.type === "INTEGER" && !isText) return String({ true: 1, false: 0 }[value] ?? value);
  return JSON.stringify(String(value));
}
function sqlRow(row, types) {
  const byName = Object.fromEntries(Object.keys(row).map((name) => [name.toLowerCase(), name]));
  const cells = {};
  for (const column of task.columns) {
    const name = byName[column.name];
    if (name) cells[column.name] = sqlCell(column, row[name], types[name] === "VARCHAR");
  }
  return cells;
}
const expected = task.language === "sql"
  ? task.expected.map((row) => Object.fromEntries(task.columns.map((c) => [c.name, sqlCell(c, row[c.name], false)])))
  : task.expected;

/* Marking, by the platform's rules --------------------------------------- */

function mark(rows) {
  const keys = task.columns.filter((column) => column.key).map((column) => column.name);
  const id = (row) => keys.map((key) => row[key]).join("\u0000");
  const extra = [];
  const byId = new Map();
  for (const row of rows) {
    if (byId.has(id(row))) extra.push(byId.get(id(row))); // the last row for a key counts
    byId.set(id(row), row);
  }
  let right = 0;
  let wrong = 0;
  const lines = expected.map((want) => {
    const got = byId.get(id(want));
    byId.delete(id(want));
    return task.columns.map(({ name }) => {
      const sent = got?.[name];
      const state = got && sent === want[name] ? "right" : sent === undefined || sent === "null" ? "missed" : "wrong";
      right += state === "right";
      wrong += state === "wrong";
      return { state, sent: sent ?? "nothing", want: want[name] };
    });
  });
  extra.push(...byId.values());
  return { lines, extra, right, wrong, points: right - wrong - 2 * extra.length, possible: expected.length * task.columns.length };
}

/* Showing ---------------------------------------------------------------- */

function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}
const plain = (json) => { const value = JSON.parse(json); return typeof value === "string" ? value : json; };

function showSample({ rows, error, printed }) {
  const result = mark(rows);
  const all = result.points === result.possible;
  const missed = result.possible - result.right - result.wrong;
  const parts = [`${result.right} right`, `${missed} missed`, `${result.wrong} wrong at −1 each`];
  if (result.extra.length) parts.push(`${result.extra.length} extra ${result.extra.length === 1 ? "row" : "rows"} at −2 each`);
  const output = [
    el("p", { class: "lead" }, el("b", {}, `${result.points} of ${result.possible} points.`), ` ${all ? "Every cell matches." : `${parts.join(", ")}.`}`),
  ];
  if (error) output.push(el("p", { class: "problem" }, error));
  if (printed) output.push(el("pre", { class: "printed" }, printed));
  const head = el("tr", {}, ...task.columns.map((column) => el("th", {}, column.name)));
  const body = result.lines.map((line) =>
    el("tr", {}, ...line.map(({ state, sent, want }) =>
      state === "right"
        ? el("td", {}, plain(want))
        : el("td", { class: state }, el("s", {}, sent), " ", el("b", {}, want)))));
  const extra = result.extra.map((row) =>
    el("tr", { class: "extra" }, ...task.columns.map(({ name }) => el("td", {}, row[name] ?? ""))));
  output.push(
    el("div", { class: "scroll", tabindex: "0" }, el("table", { class: "data sample marks" }, el("thead", {}, head), el("tbody", {}, ...body, ...extra))),
  );
  if (!all) output.push(el("p", { class: "muted" }, `Struck through is what you sent. Bold is what was expected.${result.extra.length ? " A red row matches no expected key, so check its key for stray spaces or case." : ""}`));
  $("output").replaceChildren(...output);
  if (rows.length || error) save({ sample: [result.points, result.possible] });
  $("next")?.toggleAttribute("hidden", !all);
}

function showHarder(runs) {
  let passed = 0;
  const items = task.harder.map((record, index) => {
    const { rows, error } = runs[index];
    const sent = rows.at(-1)?.[record.field] ?? "nothing";
    const ok = sent === record.want;
    passed += ok;
    if (ok) return el("li", { class: "ok" }, el("b", {}, record.title), ` `, el("code", {}, `${record.field} = ${plain(record.want)}`));
    return el("li", { class: "no" },
      el("b", {}, record.title),
      el("p", {}, el("code", {}, record.field), " should be ", el("code", {}, record.want), ". Yours was ", el("code", {}, sent), error ? `. ${error.replace(/ \(on record \d+\)$/, "")}` : ""),
      el("pre", { class: "raw", tabindex: "0" }, record.raw),
      el("p", {}, "Read about it: ", el("a", { href: record.link }, record.pattern)));
  });
  $("harder-output").replaceChildren(
    el("p", { class: "lead" }, el("b", {}, `${passed} of ${task.harder.length}`), passed === task.harder.length ? " solved. That is every one the archived solution got wrong here." : " solved. The archived solution got all of these wrong."),
    el("ol", { class: "harder" }, ...items),
  );
  save({ harder: [passed, task.harder.length] });
}

const buttons = [$("run"), $("run-harder")].filter(Boolean);
async function go(runs, show) {
  for (const button of buttons) button.disabled = true;
  try {
    show(task.language === "sql" ? await runSql(editor.value) : await runPython(editor.value, runs));
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  }
  for (const button of buttons) button.disabled = false;
}
$("run").addEventListener("click", () => go([task.sample], ([run]) => showSample(run)));
$("run-harder")?.addEventListener("click", () => go(task.harder.map((record) => record.raw.split("\n")), showHarder));
