(() => {
  const $ = (s) => document.querySelector(s);

  const state = {
    links: [],
    search: "",
    lastCreated: null,
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied to clipboard!");
    } catch {
      toast(text);
    }
  }

  async function refresh() {
    const q = state.search ? `?search=${encodeURIComponent(state.search)}` : "";
    const [linksRes, statsRes] = await Promise.all([
      api(`/api/links${q}`),
      api("/api/stats"),
    ]);
    state.links = linksRes.links;
    $("#stat-links").textContent = statsRes.total_links;
    $("#stat-clicks").textContent = statsRes.total_clicks;
    $("#stat-cache").textContent = statsRes.cache.hits;
    renderLinks();
  }

  function renderLinks() {
    const box = $("#links-list");
    if (!state.links.length) {
      box.innerHTML = `<p class="muted">No short links yet — paste a URL above to create your first one.</p>`;
      return;
    }

    box.innerHTML = state.links
      .map((l) => {
        const inactive = !l.active || l.is_expired || l.limit_reached;
        return `
        <div class="link-row ${inactive ? "inactive" : ""}">
          <div class="link-main">
            <div class="short-link-line">
              <a href="${esc(l.short_url)}" target="_blank" rel="noopener">${esc(l.short_url)}</a>
              ${l.title ? `<strong>· ${esc(l.title)}</strong>` : ""}
            </div>
            <div class="target-url">→ ${esc(l.target_url)}</div>
            <div class="pills">
              <span class="pill pill-clicks">${l.clicks} click${l.clicks === 1 ? "" : "s"}${l.max_clicks ? ` / ${l.max_clicks}` : ""}</span>
              ${l.password_protected ? `<span class="pill pill-warn">🔒 Password</span>` : ""}
              ${l.expires_at ? `<span class="pill ${l.is_expired ? "pill-danger" : ""}">⏳ ${l.is_expired ? "Expired" : "Expires"} ${esc(l.expires_at.replace("T", " "))}</span>` : ""}
              ${l.limit_reached ? `<span class="pill pill-danger">Limit Reached</span>` : ""}
              ${!l.active ? `<span class="pill pill-danger">Paused</span>` : ""}
            </div>
          </div>
          <div class="actions">
            <button class="btn btn-ghost btn-sm" data-copy="${esc(l.short_url)}">📋 Copy</button>
            <button class="btn btn-ghost btn-sm" data-qr="${esc(l.code)}" data-url="${esc(l.short_url)}">📱 QR</button>
            <button class="btn btn-ghost btn-sm" data-analytics="${esc(l.code)}">📊 Stats</button>
            <button class="btn btn-ghost btn-sm" data-toggle="${esc(l.code)}" data-active="${l.active ? "1" : "0"}">${l.active ? "⏸" : "▶"}</button>
            <button class="btn btn-ghost btn-sm" data-del="${esc(l.code)}">🗑️</button>
          </div>
        </div>`;
      })
      .join("");
  }

  function openQR(code, shortUrl) {
    $("#qr-title").textContent = `QR Code — /${code}`;
    $("#qr-img").src = `/qr/${encodeURIComponent(code)}.svg`;
    $("#qr-url-text").textContent = shortUrl;
    $("#qr-download").href = `/qr/${encodeURIComponent(code)}.svg`;
    $("#qr-download").download = `qr-${code}.svg`;
    $("#qr-modal").classList.remove("hidden");
  }

  function renderBars(items) {
    if (!items.length) return `<p class="muted">No data yet.</p>`;
    const max = Math.max(...items.map((i) => i.count), 1);
    return `<div class="bar-list">
      ${items
        .map(
          (i) => `
        <div class="bar-row">
          <span>${esc(i.label || i.day)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((i.count / max) * 100)}%"></div></div>
          <strong>${i.count}</strong>
        </div>`
        )
        .join("")}
    </div>`;
  }

  async function openAnalytics(code) {
    try {
      const data = await api(`/api/links/${encodeURIComponent(code)}/analytics`);
      $("#an-title").textContent = `Analytics — /${code}`;
      $("#an-sub").textContent = data.link.target_url;
      $("#an-body").innerHTML = `
        <div class="an-grid">
          <div class="an-kpi"><span class="muted">Total Clicks</span><strong>${data.link.clicks}</strong></div>
          <div class="an-kpi"><span class="muted">Unique Visitors</span><strong>${data.unique_visitors}</strong></div>
          <div class="an-kpi"><span class="muted">Status</span><strong>${data.link.active ? "Active" : "Paused"}</strong></div>
        </div>
        <h4>Clicks by Day</h4>
        ${renderBars(data.clicks_by_day)}
        <h4>Top Referrers</h4>
        ${renderBars(data.referrers)}
        <h4>Browsers</h4>
        ${renderBars(data.browsers)}
        <h4>Devices</h4>
        ${renderBars(data.devices)}
      `;
      $("#analytics-modal").classList.remove("hidden");
    } catch (err) {
      toast(err.message);
    }
  }

  // Events
  $("#create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const link = await api("/api/links", {
        method: "POST",
        body: JSON.stringify({
          target_url: $("#target-url").value.trim(),
          custom_alias: $("#custom-alias").value.trim(),
          title: $("#link-title").value.trim(),
          expires_at: $("#expires-at").value || null,
          max_clicks: $("#max-clicks").value || null,
          password: $("#link-password").value || null,
        }),
      });
      state.lastCreated = link;
      $("#created-url").textContent = link.short_url;
      $("#created-url").href = link.short_url;
      $("#just-created").classList.remove("hidden");
      $("#create-form").reset();
      toast("Short link created!");
      refresh();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#btn-copy-created").addEventListener("click", () => {
    if (state.lastCreated) copyText(state.lastCreated.short_url);
  });

  $("#btn-qr-created").addEventListener("click", () => {
    if (state.lastCreated) openQR(state.lastCreated.code, state.lastCreated.short_url);
  });

  $("#links-list").addEventListener("click", async (e) => {
    const copy = e.target.closest("[data-copy]");
    if (copy) return copyText(copy.dataset.copy);

    const qr = e.target.closest("[data-qr]");
    if (qr) return openQR(qr.dataset.qr, qr.dataset.url);

    const an = e.target.closest("[data-analytics]");
    if (an) return openAnalytics(an.dataset.analytics);

    const toggle = e.target.closest("[data-toggle]");
    if (toggle) {
      const nextActive = toggle.dataset.active !== "1";
      await api(`/api/links/${encodeURIComponent(toggle.dataset.toggle)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: nextActive }),
      });
      toast(nextActive ? "Link resumed" : "Link paused");
      refresh();
      return;
    }

    const del = e.target.closest("[data-del]");
    if (del) {
      await api(`/api/links/${encodeURIComponent(del.dataset.del)}`, { method: "DELETE" });
      toast("Link deleted");
      refresh();
    }
  });

  let searchTimer;
  $("#search-links").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.search = e.target.value;
      refresh();
    }, 180);
  });

  $("#btn-close-qr").addEventListener("click", () => $("#qr-modal").classList.add("hidden"));
  $("#qr-modal .modal-backdrop").addEventListener("click", () => $("#qr-modal").classList.add("hidden"));
  $("#btn-close-an").addEventListener("click", () => $("#analytics-modal").classList.add("hidden"));
  $("#analytics-modal .modal-backdrop").addEventListener("click", () => $("#analytics-modal").classList.add("hidden"));

  const savedTheme = localStorage.getItem("sp_theme") || "dark";
  document.documentElement.setAttribute("data-theme", savedTheme);
  $("#btn-theme").textContent = savedTheme === "dark" ? "☀️" : "🌙";
  $("#btn-theme").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("sp_theme", next);
    $("#btn-theme").textContent = next === "dark" ? "☀️" : "🌙";
  });

  refresh();
})();
