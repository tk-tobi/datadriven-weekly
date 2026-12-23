(() => {
  "use strict";
  const root = document.documentElement;
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];
  const store = {
    get(key) { try { return localStorage.getItem(key); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* private mode */ } },
  };

  /* Theme: light until the reader picks dark, then remembered. ------------- */
  const theme = () => root.dataset.theme || "light";
  const toggle = $("#theme-toggle");
  function labelToggle() {
    toggle.setAttribute("aria-label", `Switch to ${theme() === "dark" ? "light" : "dark"} theme`);
  }
  toggle.addEventListener("click", () => {
    root.dataset.theme = theme() === "dark" ? "light" : "dark";
    store.set("ddw-theme", root.dataset.theme);
    labelToggle();
    drawDiagrams();
  });
  labelToggle();

  /* Keep the current week in view in the top bar on small screens. -------- */
  const rail = $(".rail");
  const here = $("[aria-current]", rail);
  if (here) rail.scrollLeft = here.offsetLeft - rail.offsetLeft - rail.clientWidth / 2 + here.offsetWidth / 2;

  /* Filters. State lives in the URL, so Back and shared links restore it. - */
  const filters = $$("[data-filter-for]").map((bar) => {
    const id = bar.dataset.filterFor;
    const list = document.getElementById(id);
    const box = list.tagName === "TABLE" ? list.tBodies[0] : list;
    const items = $$("[data-q]", box);
    const search = $("input", bar);
    const buttons = $$("[data-show]", bar);
    const sort = $("[data-sort]", bar);
    const empty = document.getElementById(`${id}-empty`);
    const count = $(".count", bar);
    let show = "all";

    function apply(save = true) {
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      let visible = 0;
      for (const item of items) {
        const match =
          (show === "all" || item.dataset.tags.split(" ").includes(show)) &&
          words.every((word) => item.dataset.q.includes(word));
        item.hidden = !match;
        visible += match;
      }
      for (const button of buttons) button.setAttribute("aria-pressed", button.dataset.show === show);
      list.hidden = visible === 0;
      empty.hidden = visible !== 0;
      count.textContent = visible === items.length ? "" : `${visible} of ${items.length} ${bar.dataset.noun}`;
      if (!save) return;
      const url = new URL(location.href);
      const state = { show: show === "all" ? "" : show, q: search.value.trim(), sort: sort && sort.selectedIndex ? sort.value : "" };
      for (const [key, value] of Object.entries(state)) {
        if (value) url.searchParams.set(key, value);
        else url.searchParams.delete(key);
      }
      history.replaceState(history.state, "", url);
    }
    function order() {
      const key = sort.value;
      const by = (name, sign = 1) => (a, b) => sign * (a.dataset[name] - b.dataset[name]);
      const compare = by(key, key === "records" ? -1 : 1);
      box.append(...items.sort((a, b) => compare(a, b) || by("survived")(a, b)));
    }
    function restore() {
      const params = new URLSearchParams(location.search);
      const wanted = params.get("show");
      show = buttons.some((button) => button.dataset.show === wanted) ? wanted : "all";
      search.value = params.get("q") || "";
      if (sort) {
        const option = [...sort.options].findIndex((o) => o.value === params.get("sort"));
        sort.selectedIndex = Math.max(0, option);
        order();
      }
      apply(false);
    }
    function clear() {
      show = "all";
      search.value = "";
      apply();
    }
    for (const button of buttons) button.addEventListener("click", () => { show = button.dataset.show; apply(); });
    search.addEventListener("input", () => apply());
    if (sort) sort.addEventListener("change", () => { order(); apply(); });
    $("[data-clear]", empty).addEventListener("click", () => { clear(); search.focus(); });
    restore();
    // Browsers refill form fields after load when going Back; the URL wins.
    addEventListener("pageshow", restore);
    return { items, search, clear };
  });

  // A link to a filtered-out row brings it back first.
  function revealTarget() {
    const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (!target) return;
    for (const filter of filters) {
      if (target.hidden && filter.items.includes(target)) {
        filter.clear();
        target.scrollIntoView();
      }
    }
  }
  addEventListener("hashchange", revealTarget);
  revealTarget();

  addEventListener("keydown", (event) => {
    if (!filters.length || event.altKey) return;
    const typing = event.target.closest?.("input, textarea, select, [contenteditable]");
    const slash = event.key === "/" && !typing && !event.metaKey && !event.ctrlKey;
    const palette = event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey);
    if (!slash && !palette) return;
    event.preventDefault();
    filters[0].search.focus();
    filters[0].search.select();
  });

  /* What this reader has tried, saved by the "Try it" pages. --------------- */
  let tried = {};
  try { tried = JSON.parse(store.get("ddw-try")) || {}; } catch { /* unreadable: start clean */ }
  for (const row of $$(".ledger [data-week]")) {
    const { sample, harder } = tried[row.dataset.week] || {};
    if (!sample) continue;
    const mark = $(".you", row);
    mark.textContent = `You: ${sample[0]} of ${sample[1]} on the sample${harder ? `, ${harder[0]} of ${harder[1]} harder` : ""}`;
    mark.hidden = false;
  }
  const path = $(".path");
  if (path) {
    const { guess, sample } = tried[path.dataset.week] || {};
    $("[data-step=guess]", path).classList.toggle("done", Boolean(guess?.trim()));
    $("[data-step=try]", path).classList.toggle("done", Boolean(sample && sample[0] === sample[1]));
  }

  /* Tooltips for the hazard bars and the week numbers. -------------------- */
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  document.body.append(tip);
  function showTip(target) {
    tip.hidden = !target;
    if (!target) return;
    tip.textContent = target.dataset.tip;
    const mark = target.getBoundingClientRect();
    const size = tip.getBoundingClientRect();
    const left = mark.left + mark.width / 2 - size.width / 2;
    const above = mark.top - size.height - 8;
    tip.style.left = `${Math.max(8, Math.min(left, innerWidth - size.width - 8))}px`;
    tip.style.top = `${above < 8 ? mark.bottom + 14 : above}px`;
  }
  document.addEventListener("pointerover", (event) => showTip(event.target.closest?.("[data-tip]")));
  document.addEventListener("focusin", (event) => showTip(event.target.matches(":focus-visible") ? event.target.closest("[data-tip]") : null));
  document.addEventListener("focusout", () => showTip(null));
  addEventListener("scroll", () => showTip(null), { passive: true });

  /* Code: copy, wrap, and links to line ranges. --------------------------- */
  async function copy(text, button) {
    const label = button.dataset.label || (button.dataset.label = button.textContent);
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Could not copy";
    }
    clearTimeout(button.timer);
    button.timer = setTimeout(() => { button.textContent = label; }, 1600);
  }
  for (const block of $$(".codeblock")) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy";
    button.textContent = "Copy";
    button.addEventListener("click", () => copy($("code", block).textContent, button));
    block.append(button);
  }
  const source = $("#source");
  if (source) {
    $("#copy-source").addEventListener("click", (event) => copy($("code", source).textContent, event.currentTarget));
    const wrap = $("#wrap-toggle");
    const setWrap = (on) => {
      source.parentElement.classList.toggle("wrapped", on);
      wrap.setAttribute("aria-pressed", on);
    };
    setWrap(store.get("ddw-wrap") === "1");
    wrap.addEventListener("click", () => {
      const on = wrap.getAttribute("aria-pressed") !== "true";
      setWrap(on);
      store.set("ddw-wrap", on ? "1" : "0");
    });

    const lines = $$(".line", source);
    const lineOf = (id) => Number((/^#?L-(\d+)$/.exec(id) || [])[1] || 0);
    function markLines() {
      const first = lineOf(location.hash);
      const last = Math.max(first, Number(new URLSearchParams(location.search).get("to")) || first);
      lines.forEach((line, index) => line.classList.toggle("marked", first > 0 && index + 1 >= first && index + 1 <= last));
      if (first && lines[first - 1]) lines[first - 1].scrollIntoView({ block: "center", inline: "start" });
    }
    addEventListener("hashchange", markLines);
    markLines();
    const numberAt = (event) => {
      const line = event.target.closest(".line");
      const edge = line && line.getBoundingClientRect().left + parseFloat(getComputedStyle(line).paddingLeft) - 8;
      return line && event.clientX <= edge ? line : null;
    };
    // Click a number to link to it; shift-click a second one to link to the range.
    source.addEventListener("mousedown", (event) => {
      if (event.shiftKey && numberAt(event)) event.preventDefault(); // no text selection
    });
    source.addEventListener("click", (event) => {
      const line = numberAt(event);
      if (!line || (!event.shiftKey && !getSelection().isCollapsed)) return;
      const picked = lineOf(line.id);
      const start = event.shiftKey ? lineOf(location.hash) || picked : picked;
      const [first, last] = [Math.min(start, picked), Math.max(start, picked)];
      const url = new URL(location.href);
      if (last > first) url.searchParams.set("to", last);
      else url.searchParams.delete("to");
      url.hash = `L-${first}`;
      history.replaceState(null, "", url);
      lines.forEach((each, index) => each.classList.toggle("marked", index + 1 >= first && index + 1 <= last));
    });
  }

  /* Contents list follows the reader. ------------------------------------- */
  const toc = $(".toc");
  if (toc) {
    const sections = $$("a", toc)
      .map((link) => ({ link, heading: document.getElementById(decodeURIComponent(link.hash.slice(1))) }))
      .filter((section) => section.heading);
    let current;
    const follow = () => {
      const next = sections.findLast((section) => section.heading.getBoundingClientRect().top < 140) || sections[0];
      if (!next || next === current) return;
      current?.link.classList.remove("here");
      current?.link.removeAttribute("aria-current");
      current = next;
      current.link.classList.add("here");
      current.link.setAttribute("aria-current", "location");
      const top = current.link.offsetTop - toc.offsetTop;
      if (top < toc.scrollTop || top > toc.scrollTop + toc.clientHeight - 60) toc.scrollTop = top - toc.clientHeight / 2;
    };
    addEventListener("scroll", follow, { passive: true });
    follow();
  }

  /* Diagrams, drawn in the page's own colours. ---------------------------- */
  const diagrams = $$(".mermaid").map((element) => ({ element, text: element.textContent }));
  function color(name) {
    const probe = document.createElement("i");
    probe.style.color = `var(${name})`;
    document.body.append(probe);
    const value = getComputedStyle(probe).color;
    probe.remove();
    return value;
  }
  let drawing = Promise.resolve();
  function drawDiagrams() {
    if (diagrams.length && window.mermaid) drawing = drawing.then(draw);
  }
  async function draw() {
    const [paper, bar, ink, line] = ["--paper", "--bar", "--ink", "--ink-2"].map(color);
    window.mermaid.initialize({
      startOnLoad: false,
      theme: "base",
      themeVariables: {
        fontFamily: getComputedStyle(document.body).fontFamily, fontSize: "15px",
        background: paper, primaryColor: paper, primaryTextColor: ink, primaryBorderColor: ink,
        secondaryColor: bar, tertiaryColor: bar, lineColor: line, textColor: ink,
        clusterBkg: bar, clusterBorder: line, edgeLabelBackground: bar,
      },
    });
    for (const [index, { element, text }] of diagrams.entries()) {
      try {
        const { svg } = await window.mermaid.render(`diagram-${index}`, text);
        element.innerHTML = svg;
        // Wide diagrams scroll instead of shrinking until the labels are unreadable.
        const drawn = element.querySelector("svg");
        drawn.style.minWidth = `${Math.round(drawn.viewBox.baseVal.width * 0.85)}px`;
      } catch {
        element.textContent = text; // the source is still readable
      }
      element.classList.remove("loading");
    }
  }
  if (diagrams.length && window.mermaid) {
    for (const { element } of diagrams) element.classList.add("loading");
    // Labels are measured while drawing, so wait for the web font or they clip.
    drawing = document.fonts.ready.then(draw);
  }
})();
