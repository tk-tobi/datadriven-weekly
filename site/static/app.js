(function () {
  /* ------------------------------------------------------------------
     1. Theme Switcher (Light / Dark) + Mermaid Theme Sync
     ------------------------------------------------------------------ */
  const root = document.documentElement;
  const mermaidSources = Array.from(document.querySelectorAll(".mermaid")).map((el) => ({
    el,
    src: el.textContent || "",
  }));

  function renderMermaid(theme) {
    if (!window.mermaid || !mermaidSources.length) return;
    window.mermaid.initialize({
      startOnLoad: false,
      theme: theme === "dark" ? "dark" : "neutral",
      fontFamily: '"Plus Jakarta Sans", -apple-system, sans-serif',
    });
    mermaidSources.forEach(({ el, src }) => {
      el.removeAttribute("data-processed");
      el.textContent = src;
    });
    try {
      window.mermaid.run({ querySelector: ".mermaid" });
    } catch (err) {
      // Fallback for older mermaid runtimes
      window.mermaid.init(undefined, ".mermaid");
    }
  }

  function applyTheme(theme) {
    root.dataset.theme = theme;
    try {
      localStorage.setItem("ddw-theme", theme);
    } catch (e) {}
    renderMermaid(theme);
  }

  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = root.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next);
    });
  });

  renderMermaid(root.dataset.theme || "light");

  /* ------------------------------------------------------------------
     2. Mobile Sidebar Drawer
     ------------------------------------------------------------------ */
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const menuToggle = document.getElementById("menu-toggle");

  function closeMenu() {
    if (!sidebar || !backdrop || !menuToggle) return;
    sidebar.classList.remove("is-open");
    backdrop.classList.remove("is-open");
    menuToggle.setAttribute("aria-expanded", "false");
  }

  if (menuToggle && sidebar && backdrop) {
    menuToggle.addEventListener("click", () => {
      const open = !sidebar.classList.contains("is-open");
      sidebar.classList.toggle("is-open", open);
      backdrop.classList.toggle("is-open", open);
      menuToggle.setAttribute("aria-expanded", String(open));
    });
    backdrop.addEventListener("click", closeMenu);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeMenu();
    });
  }

  /* ------------------------------------------------------------------
     3. Season Overview Card Search & Filter
     ------------------------------------------------------------------ */
  const search = document.getElementById("week-search");
  const grid = document.getElementById("week-grid");
  const empty = document.getElementById("empty-filter");
  const filters = Array.from(document.querySelectorAll(".filter"));

  function applyCardFilters() {
    if (!grid) return;
    const query = (search && search.value ? search.value : "").trim().toLowerCase();
    const active = (filters.find((btn) => btn.classList.contains("is-active")) || {}).dataset;
    const mode = (active && active.filter) || "all";
    let visible = 0;
    grid.querySelectorAll(".week-card").forEach((card) => {
      const shape = card.dataset.shape;
      const solved = card.dataset.solved === "true";
      const haystack = card.dataset.search || "";
      const matchesQuery = !query || haystack.includes(query);
      const matchesMode =
        mode === "all" ||
        mode === shape ||
        (mode === "solved" && solved) ||
        (mode === "practice" && !solved);
      const show = matchesQuery && matchesMode;
      card.hidden = !show;
      if (show) visible += 1;
    });
    if (empty) empty.classList.toggle("hidden", visible !== 0);
  }

  filters.forEach((button) => {
    button.addEventListener("click", () => {
      filters.forEach((btn) => btn.classList.remove("is-active"));
      button.classList.add("is-active");
      applyCardFilters();
    });
  });
  if (search) search.addEventListener("input", applyCardFilters);

  /* ------------------------------------------------------------------
     4. Lessons & Results Hazard Table Live Filtering
     ------------------------------------------------------------------ */
  const lessonsTable = document.getElementById("lessons-table");
  const tableSearch = document.getElementById("table-search");
  const tableFilters = Array.from(document.querySelectorAll(".table-filter"));

  function applyLessonsFilter() {
    if (!lessonsTable) return;
    const q = (tableSearch && tableSearch.value ? tableSearch.value : "").trim().toLowerCase();
    const active = (tableFilters.find((b) => b.classList.contains("is-active")) || {}).dataset;
    const mode = (active && active.tfilter) || "all";
    lessonsTable.querySelectorAll("tbody tr").forEach((tr) => {
      const matchesShape = mode === "all" || tr.dataset.shape === mode;
      const matchesQuery = !q || (tr.dataset.search || "").includes(q);
      tr.hidden = !(matchesShape && matchesQuery);
    });
  }

  tableFilters.forEach((btn) => {
    btn.addEventListener("click", () => {
      tableFilters.forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      applyLessonsFilter();
    });
  });
  if (tableSearch) tableSearch.addEventListener("input", applyLessonsFilter);

  const hazardTable = document.getElementById("hazard-table");
  const hazardSearch = document.getElementById("hazard-search");
  const hazardFilters = Array.from(document.querySelectorAll(".hazard-filter"));

  function applyHazardFilter() {
    if (!hazardTable) return;
    const q = (hazardSearch && hazardSearch.value ? hazardSearch.value : "").trim().toLowerCase();
    const active = (hazardFilters.find((b) => b.classList.contains("is-active")) || {}).dataset;
    const mode = (active && active.hfilter) || "all";
    hazardTable.querySelectorAll("tbody tr").forEach((tr) => {
      const matchesState = mode === "all" || tr.dataset.hstate === mode;
      const matchesQuery = !q || (tr.dataset.search || "").includes(q);
      tr.hidden = !(matchesState && matchesQuery);
    });
  }

  hazardFilters.forEach((btn) => {
    btn.addEventListener("click", () => {
      hazardFilters.forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      applyHazardFilter();
    });
  });
  if (hazardSearch) hazardSearch.addEventListener("input", applyHazardFilter);

  /* ------------------------------------------------------------------
     5. Keyboard Shortcut ("/" or Cmd/Ctrl+K focuses search)
     ------------------------------------------------------------------ */
  const primarySearch = search || tableSearch || hazardSearch;
  if (primarySearch) {
    document.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName) || "";
      const typing = tag === "INPUT" || tag === "TEXTAREA" || e.target.isContentEditable;
      if ((e.key === "/" && !typing) || ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")) {
        e.preventDefault();
        primarySearch.focus();
        primarySearch.select();
      }
    });
  }

  /* ------------------------------------------------------------------
     6. Copy Code Buttons (Solution Window + Prose Code Blocks) & Wrap
     ------------------------------------------------------------------ */
  async function copyText(text, btn, defaultLabel) {
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "Copied ✓";
      setTimeout(() => {
        btn.textContent = defaultLabel;
      }, 1400);
    } catch (err) {
      btn.textContent = "Copy failed";
    }
  }

  document.querySelectorAll("[data-copy]").forEach((button) => {
    const label = button.textContent || "Copy code";
    button.addEventListener("click", () => {
      const target = document.getElementById(button.getAttribute("data-copy"));
      if (target) copyText(target.value, button, label);
    });
  });

  document.querySelectorAll("[data-wrap-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const win = document.getElementById(button.getAttribute("data-wrap-toggle"));
      if (!win) return;
      const wrapped = win.classList.toggle("is-wrapped");
      button.classList.toggle("is-active", wrapped);
      button.textContent = wrapped ? "Unwrap" : "Wrap";
    });
  });

  // Add subtle hover copy buttons to Markdown fenced code blocks in notes/briefs
  document.querySelectorAll(".prose .codehilite").forEach((block) => {
    const pre = block.querySelector("pre");
    if (!pre) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "code-copy-inline";
    btn.textContent = "Copy";
    btn.addEventListener("click", () => copyText(pre.innerText, btn, "Copy"));
    block.appendChild(btn);
  });

  /* ------------------------------------------------------------------
     7. Reading Progress Bar & TOC Scroll-Spy
     ------------------------------------------------------------------ */
  const progress = document.getElementById("reading-progress");
  const tocLinks = Array.from(document.querySelectorAll(".toc-card .toc a"));
  const headings = tocLinks
    .map((a) => {
      const id = (a.getAttribute("href") || "").replace(/^#/, "");
      return id ? { link: a, el: document.getElementById(id) } : null;
    })
    .filter((item) => item && item.el);

  function onScroll() {
    if (progress) {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const pct = max > 0 ? Math.min(100, Math.max(0, (window.scrollY / max) * 100)) : 0;
      progress.style.width = pct.toFixed(1) + "%";
    }
    if (headings.length) {
      let current = headings[0];
      const offset = 110;
      for (const item of headings) {
        if (item.el.getBoundingClientRect().top <= offset) {
          current = item;
        }
      }
      headings.forEach((item) => item.link.classList.toggle("is-active", item === current));
    }
  }

  if (progress || headings.length) {
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }
})();
