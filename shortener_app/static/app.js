(() => {
  const state = {
    links: [],
    filter: "all",
    search: "",
    qrCode: null,
    qrColor: "#09090B",
    editingCode: null,
    deletingCode: null,
  };

  const els = {
    kpiTotalLinks: document.getElementById("kpi-total-links"),
    kpiActiveLinks: document.getElementById("kpi-active-links"),
    kpiTotalClicks: document.getElementById("kpi-total-clicks"),
    kpiCacheSize: document.getElementById("kpi-cache-size"),
    form: document.getElementById("create-link-form"),
    targetUrl: document.getElementById("target-url"),
    customAlias: document.getElementById("custom-alias"),
    linkTitle: document.getElementById("link-title"),
    utmSource: document.getElementById("utm-source"),
    utmMedium: document.getElementById("utm-medium"),
    utmCampaign: document.getElementById("utm-campaign"),
    utmPreviewUrl: document.getElementById("utm-preview-url"),
    linkPassword: document.getElementById("link-password"),
    maxClicks: document.getElementById("max-clicks"),
    expiresAt: document.getElementById("expires-at"),
    fetchTitleBtn: document.getElementById("fetch-title-btn"),
    resetFormBtn: document.getElementById("reset-form-btn"),
    errorBanner: document.getElementById("error-banner"),
    errorBannerText: document.getElementById("error-banner-text"),
    searchInput: document.getElementById("search-input"),
    linksList: document.getElementById("links-list"),
    emptyState: document.getElementById("empty-state"),
    inventoryCountLabel: document.getElementById("inventory-count-label"),
    themeToggle: document.getElementById("theme-toggle"),
    themeMoon: document.getElementById("theme-icon-moon"),
    themeSun: document.getElementById("theme-icon-sun"),
    qrModal: document.getElementById("qr-modal"),
    qrModalSubtitle: document.getElementById("qr-modal-subtitle"),
    qrPreviewImg: document.getElementById("qr-preview-img"),
    qrShortUrl: document.getElementById("qr-short-url"),
    qrCustomColor: document.getElementById("qr-custom-color"),
    qrCopyUrlBtn: document.getElementById("qr-copy-url-btn"),
    qrDownloadSvg: document.getElementById("qr-download-svg"),
    qrDownloadPng: document.getElementById("qr-download-png"),
    analyticsModal: document.getElementById("analytics-modal"),
    analyticsSubtitle: document.getElementById("analytics-modal-subtitle"),
    anTotalClicks: document.getElementById("an-total-clicks"),
    anLastClicked: document.getElementById("an-last-clicked"),
    anStatus: document.getElementById("an-status"),
    anTimelineChart: document.getElementById("an-timeline-chart"),
    anReferrers: document.getElementById("an-referrers"),
    anBrowsers: document.getElementById("an-browsers"),
    anDevices: document.getElementById("an-devices"),
    editModal: document.getElementById("edit-modal"),
    editSubtitle: document.getElementById("edit-modal-subtitle"),
    editForm: document.getElementById("edit-link-form"),
    editTitle: document.getElementById("edit-title"),
    editTargetUrl: document.getElementById("edit-target-url"),
    deleteModal: document.getElementById("delete-modal"),
    deleteSubtitle: document.getElementById("delete-modal-subtitle"),
    confirmDeleteBtn: document.getElementById("confirm-delete-btn"),
    toastContainer: document.getElementById("toast-container"),
  };

  function showToast(message) {
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = message;
    els.toastContainer.appendChild(toast);
    window.setTimeout(() => toast.remove(), 2600);
  }

  function showError(message) {
    els.errorBannerText.textContent = message;
    els.errorBanner.hidden = false;
  }

  function clearError() {
    els.errorBanner.hidden = true;
    els.errorBannerText.textContent = "";
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  // Theme management
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("linkmark-theme", theme);
    const dark = theme === "dark";
    els.themeMoon.hidden = dark;
    els.themeSun.hidden = !dark;
  }

  applyTheme(localStorage.getItem("linkmark-theme") || "light");

  els.themeToggle.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(current === "dark" ? "light" : "dark");
  });

  // Live UTM Destination Preview
  function updateUtmPreview() {
    const base = els.targetUrl.value.trim();
    if (!base) {
      els.utmPreviewUrl.textContent = "Enter a destination URL above";
      return;
    }
    try {
      const parsed = new URL(base);
      const utmPairs = [
        ["utm_source", els.utmSource.value.trim()],
        ["utm_medium", els.utmMedium.value.trim()],
        ["utm_campaign", els.utmCampaign.value.trim()],
      ];
      utmPairs.forEach(([k, v]) => {
        if (v) parsed.searchParams.set(k, v);
      });
      els.utmPreviewUrl.textContent = parsed.toString();
    } catch {
      els.utmPreviewUrl.textContent = base;
    }
  }

  [els.targetUrl, els.utmSource, els.utmMedium, els.utmCampaign].forEach((input) => {
    input.addEventListener("input", updateUtmPreview);
  });

  // Fetch destination page title
  els.fetchTitleBtn.addEventListener("click", async () => {
    clearError();
    const url = els.targetUrl.value.trim();
    if (!url) {
      showError("Enter a destination URL before fetching its page title.");
      return;
    }
    els.fetchTitleBtn.disabled = true;
    try {
      const result = await apiFetch("/api/preview-url", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      if (result.title) {
        els.linkTitle.value = result.title;
        showToast("Fetched destination title.");
      } else {
        showToast("No HTML title detected on destination page.");
      }
    } catch (err) {
      showError(err.message);
    } finally {
      els.fetchTitleBtn.disabled = false;
    }
  });

  // Create link
  els.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();
    const payload = {
      target_url: els.targetUrl.value.trim(),
      custom_alias: els.customAlias.value.trim(),
      title: els.linkTitle.value.trim(),
      utm_source: els.utmSource.value.trim(),
      utm_medium: els.utmMedium.value.trim(),
      utm_campaign: els.utmCampaign.value.trim(),
      password: els.linkPassword.value.trim() || null,
      max_clicks: els.maxClicks.value ? Number(els.maxClicks.value) : null,
      expires_at: els.expiresAt.value || null,
    };
    if (!payload.target_url) {
      showError("Destination URL is required.");
      return;
    }
    try {
      const created = await apiFetch("/api/links", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      els.form.reset();
      updateUtmPreview();
      showToast(`Created /${created.code}`);
      await refreshAll();
    } catch (err) {
      showError(err.message);
    }
  });

  els.resetFormBtn.addEventListener("click", () => {
    clearError();
    els.form.reset();
    updateUtmPreview();
  });

  // Load KPIs and links
  async function loadStats() {
    const [stats, health] = await Promise.all([
      apiFetch("/api/stats"),
      apiFetch("/api/health"),
    ]);
    els.kpiTotalLinks.textContent = String(stats.total_links ?? 0);
    els.kpiActiveLinks.textContent = String(stats.active_links ?? 0);
    els.kpiTotalClicks.textContent = String(stats.total_clicks ?? 0);
    els.kpiCacheSize.textContent = String(health.cache_size ?? 0);
  }

  async function loadLinks() {
    const query = state.search.trim();
    const url = query ? `/api/links?q=${encodeURIComponent(query)}` : "/api/links";
    const data = await apiFetch(url);
    state.links = data.links || [];
    renderLinks();
  }

  async function refreshAll() {
    await Promise.all([loadStats(), loadLinks()]);
  }

  function formatDateShort(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }

  function hasUtm(url) {
    try {
      const u = new URL(url);
      return ["utm_source", "utm_medium", "utm_campaign"].some((k) => u.searchParams.has(k));
    } catch {
      return false;
    }
  }

  function filteredLinks() {
    return state.links.filter((link) => {
      if (state.filter === "active") return link.active && !link.is_expired && !link.limit_reached;
      if (state.filter === "paused") return !link.active;
      if (state.filter === "protected") return Boolean(link.password_protected);
      return true;
    });
  }

  function renderLinks() {
    const items = filteredLinks();
    els.inventoryCountLabel.textContent = `${items.length} ${items.length === 1 ? "link" : "links"} shown`;
    els.linksList.innerHTML = "";
    els.emptyState.hidden = items.length > 0;

    items.forEach((link) => {
      const row = document.createElement("article");
      row.className = "link-row";

      const meta = document.createElement("div");
      meta.className = "link-meta";

      const top = document.createElement("div");
      top.className = "link-top";

      const anchor = document.createElement("a");
      anchor.className = "short-link-anchor";
      anchor.href = `/${link.code}`;
      anchor.target = "_blank";
      anchor.rel = "noopener";
      anchor.textContent = `/${link.code}`;
      top.appendChild(anchor);

      if (link.title) {
        const titleSpan = document.createElement("span");
        titleSpan.className = "link-title-text";
        titleSpan.textContent = link.title;
        top.appendChild(titleSpan);
      }

      const statusBadge = document.createElement("span");
      if (link.is_expired) {
        statusBadge.className = "status-badge badge-expired";
        statusBadge.textContent = "Expired";
      } else if (link.limit_reached) {
        statusBadge.className = "status-badge badge-expired";
        statusBadge.textContent = "Limit Reached";
      } else if (!link.active) {
        statusBadge.className = "status-badge badge-paused";
        statusBadge.textContent = "Paused";
      } else {
        statusBadge.className = "status-badge badge-active";
        statusBadge.textContent = "Active";
      }
      top.appendChild(statusBadge);

      if (link.password_protected) {
        const pwBadge = document.createElement("span");
        pwBadge.className = "status-badge badge-protected";
        pwBadge.textContent = "Locked";
        top.appendChild(pwBadge);
      }

      if (hasUtm(link.target_url)) {
        const utmBadge = document.createElement("span");
        utmBadge.className = "status-badge badge-utm";
        utmBadge.textContent = "UTM";
        top.appendChild(utmBadge);
      }

      const targetLine = document.createElement("div");
      targetLine.className = "target-url-line";
      targetLine.title = link.target_url;
      targetLine.textContent = link.target_url;

      const subfacts = document.createElement("div");
      subfacts.className = "link-subfacts";
      const createdSpan = document.createElement("span");
      createdSpan.textContent = `Created ${formatDateShort(link.created_at)}`;
      subfacts.appendChild(createdSpan);
      if (link.max_clicks) {
        const maxSpan = document.createElement("span");
        maxSpan.textContent = `Cap: ${link.clicks}/${link.max_clicks}`;
        subfacts.appendChild(maxSpan);
      }
      if (link.expires_at) {
        const expSpan = document.createElement("span");
        expSpan.textContent = `Expires: ${formatDateShort(link.expires_at)}`;
        subfacts.appendChild(expSpan);
      }

      meta.appendChild(top);
      meta.appendChild(targetLine);
      meta.appendChild(subfacts);

      const actions = document.createElement("div");
      actions.className = "link-actions";

      const clickPill = document.createElement("span");
      clickPill.className = "click-pill";
      clickPill.textContent = `${link.clicks} clicks`;
      actions.appendChild(clickPill);

      actions.appendChild(
        makeIconButton(
          "Copy short link",
          `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>`,
          () => copyShortUrl(link.short_url || `${window.location.origin}/${link.code}`)
        )
      );

      actions.appendChild(
        makeIconButton(
          "QR Studio",
          `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7"></rect><rect x="14" y="3" width="7" height="7"></rect><rect x="14" y="14" width="7" height="7"></rect><rect x="3" y="14" width="7" height="7"></rect></svg>`,
          () => openQrModal(link)
        )
      );

      actions.appendChild(
        makeIconButton(
          "Click Telemetry",
          `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"></line><line x1="12" y1="20" x2="12" y2="4"></line><line x1="6" y1="20" x2="6" y2="14"></line></svg>`,
          () => openAnalyticsModal(link.code)
        )
      );

      actions.appendChild(
        makeIconButton(
          link.active ? "Pause link" : "Resume link",
          link.active
            ? `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>`
            : `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>`,
          () => toggleLinkActive(link)
        )
      );

      actions.appendChild(
        makeIconButton(
          "Edit link",
          `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path></svg>`,
          () => openEditModal(link)
        )
      );

      const delBtn = makeIconButton(
        "Delete link",
        `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path><path d="M10 11v6"></path><path d="M14 11v6"></path><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"></path></svg>`,
        () => openDeleteModal(link.code)
      );
      delBtn.classList.add("danger-icon");
      actions.appendChild(delBtn);

      row.appendChild(meta);
      row.appendChild(actions);
      els.linksList.appendChild(row);
    });
  }

  function makeIconButton(label, svgMarkup, onClick) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "icon-btn";
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.innerHTML = svgMarkup;
    btn.addEventListener("click", onClick);
    return btn;
  }

  async function copyShortUrl(url) {
    try {
      await navigator.clipboard.writeText(url);
      showToast(`Copied ${url}`);
    } catch {
      showToast(url);
    }
  }

  async function toggleLinkActive(link) {
    try {
      await apiFetch(`/api/links/${encodeURIComponent(link.code)}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !link.active }),
      });
      showToast(link.active ? `Paused /${link.code}` : `Resumed /${link.code}`);
      await refreshAll();
    } catch (err) {
      showToast(err.message);
    }
  }

  // Search & Filter
  els.searchInput.addEventListener("input", () => {
    state.search = els.searchInput.value;
    loadLinks();
  });

  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("is-active"));
      pill.classList.add("is-active");
      state.filter = pill.dataset.filter || "all";
      renderLinks();
    });
  });

  // QR Studio Modal
  function refreshQrPreview() {
    if (!state.qrCode) return;
    const dark = encodeURIComponent(state.qrColor);
    els.qrPreviewImg.src = `/qr/${encodeURIComponent(state.qrCode)}.svg?dark=${dark}&t=${Date.now()}`;
    els.qrDownloadSvg.href = `/qr/${encodeURIComponent(state.qrCode)}.svg?dark=${dark}&download=1`;
    els.qrDownloadPng.href = `/qr/${encodeURIComponent(state.qrCode)}.png?dark=${dark}&download=1`;
  }

  function openQrModal(link) {
    state.qrCode = link.code;
    const fullUrl = link.short_url || `${window.location.origin}/${link.code}`;
    els.qrModalSubtitle.textContent = `/${link.code}`;
    els.qrShortUrl.textContent = fullUrl;
    refreshQrPreview();
    els.qrModal.hidden = false;
  }

  document.querySelectorAll(".swatch-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".swatch-btn").forEach((b) => b.classList.remove("is-selected"));
      btn.classList.add("is-selected");
      state.qrColor = btn.dataset.color || "#09090B";
      els.qrCustomColor.value = state.qrColor;
      refreshQrPreview();
    });
  });

  els.qrCustomColor.addEventListener("input", () => {
    document.querySelectorAll(".swatch-btn").forEach((b) => b.classList.remove("is-selected"));
    state.qrColor = els.qrCustomColor.value;
    refreshQrPreview();
  });

  els.qrCopyUrlBtn.addEventListener("click", () => {
    copyShortUrl(els.qrShortUrl.textContent || "");
  });

  // Analytics Modal
  function renderTimelineSvg(series) {
    if (!series || series.length === 0) {
      return '<p class="muted-small">No click timeline data yet.</p>';
    }
    const width = 660;
    const height = 140;
    const padX = 18;
    const padY = 18;
    const maxVal = Math.max(1, ...series.map((s) => s.clicks));
    const plotW = width - padX * 2;
    const plotH = height - padY * 2;
    const stepX = series.length > 1 ? plotW / (series.length - 1) : 0;

    const coords = series.map((item, idx) => {
      const x = padX + idx * stepX;
      const y = padY + plotH - (item.clicks / maxVal) * plotH;
      return { x, y, day: item.day, clicks: item.clicks };
    });

    const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const areaPoints = `${padX},${padY + plotH} ${linePoints} ${padX + plotW},${padY + plotH}`;
    const circles = coords
      .map(
        (c) =>
          `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="3.5" fill="#1D4ED8"><title>${c.day}: ${c.clicks} clicks</title></circle>`
      )
      .join("");

    return `
      <svg viewBox="0 0 ${width} ${height}" aria-label="14-day click timeline">
        <line x1="${padX}" y1="${padY + plotH}" x2="${padX + plotW}" y2="${padY + plotH}" stroke="currentColor" stroke-opacity="0.15" />
        <polygon points="${areaPoints}" fill="#1D4ED8" fill-opacity="0.12" />
        <polyline points="${linePoints}" fill="none" stroke="#1D4ED8" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
        ${circles}
      </svg>
    `;
  }

  function renderBreakdown(container, items) {
    if (!items || items.length === 0) {
      container.innerHTML = '<p class="muted-small">No clicks recorded yet.</p>';
      return;
    }
    const maxCount = Math.max(1, ...items.map((i) => i.count));
    container.innerHTML = items
      .map((item) => {
        const pct = Math.round((item.count / maxCount) * 100);
        const label = String(item.label)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;");
        return `
          <div class="bar-item">
            <div class="bar-item-head">
              <span>${label}</span>
              <strong>${item.count}</strong>
            </div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
          </div>
        `;
      })
      .join("");
  }

  async function openAnalyticsModal(code) {
    try {
      const report = await apiFetch(`/api/links/${encodeURIComponent(code)}/analytics`);
      const link = report.link;
      els.analyticsSubtitle.textContent = `/${link.code} -> ${link.target_url}`;
      els.anTotalClicks.textContent = String(link.clicks);
      els.anLastClicked.textContent = link.last_clicked_at ? formatDateShort(link.last_clicked_at) : "Never";
      els.anStatus.textContent = link.active ? "Active" : "Paused";
      els.anTimelineChart.innerHTML = renderTimelineSvg(report.timeline);
      renderBreakdown(els.anReferrers, report.referrers);
      renderBreakdown(els.anBrowsers, report.browsers);
      renderBreakdown(els.anDevices, report.devices);
      els.analyticsModal.hidden = false;
    } catch (err) {
      showToast(err.message);
    }
  }

  // Edit Modal
  function openEditModal(link) {
    state.editingCode = link.code;
    els.editSubtitle.textContent = `/${link.code}`;
    els.editTitle.value = link.title || "";
    els.editTargetUrl.value = link.target_url || "";
    els.editModal.hidden = false;
  }

  els.editForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.editingCode) return;
    try {
      await apiFetch(`/api/links/${encodeURIComponent(state.editingCode)}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: els.editTitle.value.trim(),
          target_url: els.editTargetUrl.value.trim(),
        }),
      });
      els.editModal.hidden = true;
      showToast(`Updated /${state.editingCode}`);
      await refreshAll();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Delete Modal
  function openDeleteModal(code) {
    state.deletingCode = code;
    els.deleteSubtitle.textContent = `/${code}`;
    els.deleteModal.hidden = false;
  }

  els.confirmDeleteBtn.addEventListener("click", async () => {
    if (!state.deletingCode) return;
    const code = state.deletingCode;
    try {
      await apiFetch(`/api/links/${encodeURIComponent(code)}`, { method: "DELETE" });
      els.deleteModal.hidden = true;
      state.deletingCode = null;
      showToast(`Deleted /${code}`);
      await refreshAll();
    } catch (err) {
      showToast(err.message);
    }
  });

  // Close Modals
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.closeModal;
      const modal = document.getElementById(targetId);
      if (modal) modal.hidden = true;
    });
  });

  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) backdrop.hidden = true;
    });
  });

  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      document.querySelectorAll(".modal-backdrop").forEach((m) => {
        m.hidden = true;
      });
    }
  });

  refreshAll();
})();
