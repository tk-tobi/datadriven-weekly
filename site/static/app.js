(function () {
  const search = document.getElementById("week-search");
  const grid = document.getElementById("week-grid");
  const empty = document.getElementById("empty-filter");
  const filters = Array.from(document.querySelectorAll(".filter"));

  function applyFilters() {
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
      applyFilters();
    });
  });
  if (search) search.addEventListener("input", applyFilters);

  document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const target = document.getElementById(button.getAttribute("data-copy"));
      if (!target) return;
      try {
        await navigator.clipboard.writeText(target.value);
        button.textContent = "Copied";
        setTimeout(() => {
          button.textContent = "Copy code";
        }, 1200);
      } catch (err) {
        button.textContent = "Copy failed";
      }
    });
  });

  if (window.mermaid) {
    window.mermaid.initialize({ startOnLoad: true, theme: "neutral" });
  }
})();
