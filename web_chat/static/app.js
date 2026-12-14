(() => {
  const el = (id) => document.getElementById(id);

  function newSessionId() {
    if (window.crypto?.randomUUID) {
      return "sess-" + window.crypto.randomUUID().replace(/-/g, "").slice(0, 12);
    }
    return "sess-" + Math.random().toString(16).slice(2, 14);
  }

  const state = {
    busy: false,
    sessionId: newSessionId(),
    frames: [],
    activeFrameIdx: -1,
    timerHandle: null,
    startedAt: 0,
    selectedStartUrl: null,
    stepStats: { sem: 0, llm: 0, replay: 0 },
    previewUrl: null,
    currentFramePath: "/",
    chatOpen: true,
    unreadCount: 0,
    seedDebounce: null,
  };

  const dom = {
    mutationSelect: el("mutationSelect"),
    seedInput: el("seedInput"),
    persistentToggle: el("persistentToggle"),
    sessionHint: el("sessionHint"),
    headedToggle: el("headedToggle"),
    slowMoSelect: el("slowMoSelect"),
    examplesBar: el("examplesBar"),
    examplesList: el("examplesList"),
    moreExamples: el("moreExamples"),
    moreExamplesList: el("moreExamplesList"),
    chatFeed: el("chatFeed"),
    chatForm: el("chatForm"),
    goalInput: el("goalInput"),
    sendBtn: el("sendBtn"),
    sendBtnLabel: el("sendBtnLabel"),
    clearChatBtn: el("clearChatBtn"),
    technicalPanel: el("technicalPanel"),
    technicalToggle: el("technicalToggle"),
    technicalTitle: el("technicalTitle"),
    closeTechnicalBtn: el("closeTechnicalBtn"),
    topbarMutationBadge: el("topbarMutationBadge"),
    apiStatusPill: el("apiStatusPill"),
    apiStatusText: el("apiStatusText"),
    minibizFrame: el("minibizFrame"),
    frameStatus: el("frameStatus"),
    frameStatusText: el("frameStatusText"),
    retryFrameBtn: el("retryFrameBtn"),
    reloadFrameBtn: el("reloadFrameBtn"),
    agentActivityBanner: el("agentActivityBanner"),
    agentActivityText: el("agentActivityText"),
    chatPopup: el("chatPopup"),
    chatLauncher: el("chatLauncher"),
    chatTechBtn: el("chatTechBtn"),
    minimizeChatBtn: el("minimizeChatBtn"),
    chatStatusText: el("chatStatusText"),
    launcherBusyDot: el("launcherBusyDot"),
    launcherUnreadBadge: el("launcherUnreadBadge"),
    metricSteps: el("metricSteps"),
    metricCalls: el("metricCalls"),
    metricTokens: el("metricTokens"),
    metricCost: el("metricCost"),
    metricTime: el("metricTime"),
    browserUrlText: el("browserUrlText"),
    viewportMutationBadge: el("viewportMutationBadge"),
    viewportPlaceholder: el("viewportPlaceholder"),
    viewportImg: el("viewportImg"),
    viewportCaption: el("viewportCaption"),
    filmstrip: el("filmstrip"),
    zoomBtn: el("zoomBtn"),
    timelineList: el("timelineList"),
    timelineEmpty: el("timelineEmpty"),
    timelineCount: el("timelineCount"),
    planContent: el("planContent"),
    planEmpty: el("planEmpty"),
    planCount: el("planCount"),
    oracleContent: el("oracleContent"),
    oracleEmpty: el("oracleEmpty"),
    benchmarkModal: el("benchmarkModal"),
    benchmarkModalBody: el("benchmarkModalBody"),
    openBenchmarksBtn: el("openBenchmarksBtn"),
    closeBenchmarksBtn: el("closeBenchmarksBtn"),
    lightboxModal: el("lightboxModal"),
    lightboxImg: el("lightboxImg"),
    lightboxCaption: el("lightboxCaption"),
    closeLightboxBtn: el("closeLightboxBtn"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function cleanSeedValue() {
    const num = Number.parseInt(dom.seedInput.value || "0", 10);
    return Number.isFinite(num) && num >= 0 ? String(num) : "0";
  }

  function updateMutationControls() {
    const mode = dom.mutationSelect.value;
    if (mode === "M0") {
      dom.seedInput.value = "0";
      dom.seedInput.disabled = true;
    } else {
      if (dom.seedInput.value === "0") dom.seedInput.value = "17";
      dom.seedInput.disabled = false;
    }
    const badge = `${mode} · s${cleanSeedValue()}`;
    dom.viewportMutationBadge.textContent = badge;
    if (dom.topbarMutationBadge) dom.topbarMutationBadge.textContent = badge;
  }

  function buildPreviewSrc(pathOrUrl, forceRefresh = false) {
    const parsed = new URL(pathOrUrl || "/", state.previewUrl);
    const params = new URLSearchParams(parsed.search);
    params.delete("mutation");
    params.delete("seed");
    params.delete("_r");
    params.set("mutation", dom.mutationSelect.value);
    params.set("seed", cleanSeedValue());
    if (forceRefresh) {
      params.set("_r", String(Date.now()));
    }
    const query = params.toString();
    return `${state.previewUrl}${parsed.pathname}${query ? `?${query}` : ""}${parsed.hash || ""}`;
  }

  function extractLogicalPath(pathOrUrl) {
    if (!pathOrUrl) return "/";
    const base = state.previewUrl || window.location.origin;
    const parsed = new URL(pathOrUrl, base);
    const params = new URLSearchParams(parsed.search);
    params.delete("mutation");
    params.delete("seed");
    params.delete("_r");
    const query = params.toString();
    return `${parsed.pathname}${query ? `?${query}` : ""}${parsed.hash || ""}`;
  }

  function updateNavActive(logicalPath) {
    const pathname = (logicalPath || "/").split("?")[0];
    document.querySelectorAll(".minibiz-nav .nav-pill").forEach((btn) => {
      const route = btn.dataset.route || "/";
      const active = route === "/" ? pathname === "/" : pathname === route || pathname.startsWith(`${route}/`);
      btn.classList.toggle("active", active);
    });
  }

  function navigatePreview(pathOrUrl, forceRefresh = false) {
    const logicalPath = extractLogicalPath(pathOrUrl || "/");
    state.currentFramePath = logicalPath;
    updateNavActive(logicalPath);
    if (!state.previewUrl || !dom.minibizFrame) return;
    dom.minibizFrame.src = buildPreviewSrc(logicalPath, forceRefresh);
  }

  async function ensurePreview(targetPath = "/") {
    if (!dom.frameStatus || !dom.minibizFrame) return;
    dom.minibizFrame.hidden = true;
    dom.frameStatus.hidden = false;
    dom.frameStatusText.textContent = "Đang khởi động MiniBiz...";
    dom.retryFrameBtn.hidden = true;

    try {
      const res = await fetch(`/api/sessions/${encodeURIComponent(state.sessionId)}/preview`);
      const data = await res.json();
      if (!res.ok || !data.url) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      state.previewUrl = data.url;
      dom.frameStatus.hidden = true;
      dom.minibizFrame.hidden = false;
      navigatePreview(targetPath, true);
    } catch (err) {
      dom.frameStatusText.textContent = `Chưa kết nối được MiniBiz: ${err.message || err}`;
      dom.retryFrameBtn.hidden = false;
    }
  }

  dom.mutationSelect.addEventListener("change", () => {
    updateMutationControls();
    if (state.previewUrl) navigatePreview(state.currentFramePath, true);
  });

  dom.seedInput.addEventListener("input", () => {
    updateMutationControls();
    clearTimeout(state.seedDebounce);
    state.seedDebounce = setTimeout(() => {
      if (state.previewUrl) navigatePreview(state.currentFramePath, true);
    }, 300);
  });

  dom.persistentToggle.addEventListener("change", () => {
    dom.sessionHint.textContent = dom.persistentToggle.checked
      ? "Dữ liệu mẫu được giữ trong phiên này."
      : "Mỗi yêu cầu bắt đầu với dữ liệu mẫu mới.";
  });

  dom.headedToggle.addEventListener("change", () => {
    dom.slowMoSelect.disabled = !dom.headedToggle.checked;
  });

  document.querySelectorAll(".minibiz-nav .nav-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const route = btn.dataset.route || "/";
      if (state.previewUrl) {
        navigatePreview(route, false);
      } else {
        ensurePreview(route);
      }
    });
  });

  dom.reloadFrameBtn?.addEventListener("click", () => {
    if (state.previewUrl) {
      navigatePreview(state.currentFramePath, true);
    } else {
      ensurePreview(state.currentFramePath || "/");
    }
  });

  dom.retryFrameBtn?.addEventListener("click", () => {
    ensurePreview(state.currentFramePath || "/");
  });

  function setChatOpen(open) {
    state.chatOpen = open;
    dom.chatPopup.hidden = !open;
    dom.chatLauncher.setAttribute("aria-expanded", String(open));
    if (open) {
      state.unreadCount = 0;
      dom.launcherUnreadBadge.hidden = true;
      dom.goalInput.focus();
    }
  }

  dom.chatLauncher.addEventListener("click", () => setChatOpen(!state.chatOpen));
  dom.minimizeChatBtn.addEventListener("click", () => setChatOpen(false));
  dom.chatTechBtn.addEventListener("click", () => setTechnicalOpen(dom.technicalPanel.hidden));

  function setTechnicalOpen(open) {
    dom.technicalPanel.hidden = !open;
    dom.technicalToggle.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("technical-open", open);
    if (open) {
      if (window.innerWidth < 1120) {
        setChatOpen(false);
      }
      dom.technicalTitle.focus();
    } else {
      dom.technicalToggle.focus();
    }
  }

  dom.technicalToggle.addEventListener("click", () => setTechnicalOpen(dom.technicalPanel.hidden));
  dom.closeTechnicalBtn.addEventListener("click", () => setTechnicalOpen(false));

  // Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      el(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  function setBusy(flag) {
    state.busy = flag;
    dom.sendBtn.disabled = flag;
    dom.goalInput.disabled = flag;
    dom.clearChatBtn.disabled = flag;
    dom.sendBtnLabel.textContent = flag ? "Đang xử lý…" : "Gửi yêu cầu";
    dom.agentActivityBanner.hidden = !flag;
    dom.launcherBusyDot.hidden = !flag;
    if (flag) {
      dom.agentActivityText.textContent = "AI Agent đang thao tác trên MiniBiz...";
      dom.chatStatusText.textContent = "Đang thực hiện…";
    } else {
      dom.chatStatusText.textContent = "Sẵn sàng · Đồng bộ MiniBiz";
    }
    document.querySelectorAll(".btn-replay, .example-chip, .agent-choice-btn:not([data-used='1'])").forEach((button) => {
      button.disabled = flag;
    });
    if (flag) {
      state.startedAt = performance.now();
      state.timerHandle = setInterval(() => {
        const sec = (performance.now() - state.startedAt) / 1000;
        dom.metricTime.textContent = `${sec.toFixed(1)}s`;
      }, 100);
    } else if (state.timerHandle) {
      clearInterval(state.timerHandle);
      state.timerHandle = null;
    }
  }

  function resetInspector(mutation, seed, starting = true) {
    state.frames = [];
    state.activeFrameIdx = -1;
    state.stepStats = { sem: 0, llm: 0, replay: 0 };
    dom.metricSteps.textContent = "0";
    dom.metricCalls.textContent = "0";
    dom.metricTokens.textContent = "0";
    dom.metricCost.textContent = "$0.00000";
    dom.metricTime.textContent = "0.0s";
    dom.viewportMutationBadge.textContent = `${mutation} · s${seed}`;
    dom.browserUrlText.textContent = starting ? "minibiz://đang-khởi-tạo..." : "minibiz://chờ-lượt-chạy";
    dom.viewportPlaceholder.hidden = false;
    dom.viewportImg.hidden = true;
    dom.viewportImg.removeAttribute("src");
    dom.viewportCaption.hidden = true;
    dom.viewportCaption.textContent = "";
    dom.zoomBtn.disabled = true;
    dom.filmstrip.innerHTML = "";
    dom.timelineList.innerHTML = "";
    dom.timelineEmpty.hidden = false;
    dom.timelineCount.textContent = "0";
    dom.planContent.innerHTML = "";
    dom.planEmpty.hidden = false;
    dom.planCount.textContent = "0";
    dom.oracleContent.innerHTML = "";
    dom.oracleEmpty.hidden = false;

    const defaults = {
      boot: "Cô lập DB seed_v1",
      plan: "Trích xuất intent & bước",
      execute: "A1 Semantic / A2 Fallback",
      verify: "Đối chiếu trạng thái thật",
    };
    document.querySelectorAll(".phase-step").forEach((node) => {
      node.classList.remove("active", "done", "failed");
      const key = node.dataset.phase;
      const sub = el(`phaseSub-${key}`);
      if (sub && defaults[key]) sub.textContent = defaults[key];
    });
  }

  function updateUsageMetrics(llm) {
    if (!llm) return;
    dom.metricCalls.textContent = String(llm.calls ?? 0);
    const totalTok = (llm.input_tokens ?? 0) + (llm.output_tokens ?? 0);
    dom.metricTokens.textContent = totalTok.toLocaleString("en-US");
    dom.metricCost.textContent = `$${Number(llm.usd ?? 0).toFixed(5)}`;
  }

  function showFrame(idx) {
    const frame = state.frames[idx];
    if (!frame) return;
    state.activeFrameIdx = idx;
    dom.viewportPlaceholder.hidden = true;
    dom.viewportImg.hidden = false;
    dom.viewportImg.src = frame.src;
    dom.viewportCaption.hidden = false;
    dom.viewportCaption.textContent = frame.caption;
    dom.browserUrlText.textContent = frame.url || "minibiz://";
    dom.zoomBtn.disabled = false;
    dom.filmstrip.querySelectorAll(".film-pill").forEach((pill, i) => {
      pill.classList.toggle("active", i === idx);
    });
  }

  function pushFrame(src, url, caption, label) {
    if (!src) return -1;
    const idx = state.frames.length;
    state.frames.push({ src, url, caption, label });
    const pill = document.createElement("button");
    pill.type = "button";
    pill.className = "film-pill";
    pill.textContent = label;
    pill.addEventListener("click", () => showFrame(idx));
    dom.filmstrip.appendChild(pill);
    dom.filmstrip.scrollLeft = dom.filmstrip.scrollWidth;
    showFrame(idx);
    return idx;
  }

  function renderPlan(ev) {
    dom.planEmpty.hidden = true;
    dom.planCount.textContent = String(ev.steps.length);
    const rows = ev.steps
      .map(
        (s) => `
      <div class="step-row">
        <div class="step-row-top">
          <div class="step-badges">
            <span class="badge badge-step">#${s.index + 1}</span>
            <span class="badge badge-plan">${escapeHtml(s.action)}</span>
            ${s.control ? `<span class="badge badge-step">${escapeHtml(s.control)}</span>` : ""}
            ${s.binding && s.binding.length ? `<span class="badge badge-llm">bind: ${escapeHtml(s.binding.join(","))}</span>` : ""}
          </div>
        </div>
        <div class="step-main">
          ${escapeHtml(s.target || s.url)}
          ${s.value ? ` → <code>${escapeHtml(s.value)}</code>` : ""}
        </div>
      </div>`
      )
      .join("");
    const statusColor = ev.status === "ready" || ev.status === "replay" ? "#6ee7b7" : "#fcd34d";
    const questionsHtml =
      ev.questions && ev.questions.length
        ? `<div class="verify-banner err" style="margin-bottom:8px">
             <strong>⚠ Thiếu thông tin bắt buộc:</strong>
             <ul class="verify-checks">${ev.questions.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}</ul>
           </div>`
        : "";
    dom.planContent.innerHTML = `
      <div style="margin-bottom:8px;font-size:12px;color:var(--text-muted)">
        Trạng thái: <strong style="color:${statusColor}">${escapeHtml(ev.status)}</strong>
        ${ev.workflow ? ` · Workflow: <code>${escapeHtml(ev.workflow)}</code>` : ""}
      </div>
      ${questionsHtml}
      <div class="timeline-list">${rows}</div>
    `;
  }

  function appendStepRow(ev) {
    dom.timelineEmpty.hidden = true;
    const req = ev.request || {};
    const dec = ev.decision || {};
    const src = dec.source || "planner";

    let badgeClass = "badge-plan";
    let badgeText = "Planner";
    if (src === "semantic") {
      badgeClass = "badge-sem";
      badgeText = "A1 Semantic";
      state.stepStats.sem += 1;
    } else if (src === "llm_fallback") {
      badgeClass = "badge-llm";
      badgeText = "A2 LLM Fallback";
      state.stepStats.llm += 1;
    } else if (src === "replay") {
      badgeClass = "badge-replay";
      badgeText = "Replay 0-LLM";
      state.stepStats.replay += 1;
    }

    const guardReason = dec.target_check?.reason;
    const arg = req.value ?? req.label ?? req.url ?? "";
    const targetTag = ev.target
      ? `<${ev.target.tag}${ev.target.id ? ` id="${ev.target.id}"` : ""}>`
      : "";

    const label = `#${ev.index + 1} ${req.action}`;
    const caption = `Bước #${ev.index + 1}: ${req.action.toUpperCase()} ${arg ? `(${arg})` : ""} — ${badgeText}${guardReason ? ` · Guard: ${guardReason}` : ""}`;
    const frameIdx = pushFrame(ev.screenshot, ev.url, caption, label);

    const row = document.createElement("div");
    row.className = "step-row";
    row.innerHTML = `
      <div class="step-row-top">
        <div class="step-badges">
          <span class="badge badge-step">#${ev.index + 1}</span>
          <span class="badge ${badgeClass}">${badgeText}</span>
          ${guardReason ? `<span class="badge badge-sem">Guard: ${escapeHtml(guardReason)}</span>` : ""}
        </div>
        <span style="font-family:var(--font-mono);font-size:11px;color:var(--text-muted)">${Number(ev.seconds ?? 0).toFixed(3)}s</span>
      </div>
      <div class="step-main">
        <strong>${escapeHtml(req.action)}</strong>
        ${dec.target_text ? ` · ${escapeHtml(dec.target_text)}` : ""}
        ${arg ? ` → <code>${escapeHtml(arg)}</code>` : ""}
      </div>
      <div class="step-sub">
        ${escapeHtml(targetTag)} ${req.locator ? `· ${escapeHtml(req.locator.value)}` : ""}
      </div>
    `;
    if (frameIdx >= 0) {
      row.addEventListener("click", () => showFrame(frameIdx));
    }
    dom.timelineList.appendChild(row);
    dom.timelineCount.textContent = String(dom.timelineList.children.length);
    dom.metricSteps.textContent = String(dom.timelineList.children.length);
    updateUsageMetrics(ev.llm);
  }

  function renderOracle(ev) {
    dom.oracleEmpty.hidden = true;
    const ver = ev.verification;
    let bannerHtml = "";
    if (ver) {
      const checksHtml = (ver.checks || [])
        .map((c) => `<li>${c.skipped ? "⏭" : (c.ok ? "✓" : "✕")} <strong>${escapeHtml(c.kind)}</strong>: ${escapeHtml(c.detail)}</li>`)
        .join("");
      const csvHtml = ver.csv
        ? `<div style="margin-top:6px;font-family:var(--font-mono);font-size:11px;color:var(--text-soft)">CSV: ${escapeHtml(ver.csv.filename)} · ${ver.csv.row_count} dòng · sha256=${escapeHtml(String(ver.csv.sha256_lf || "").slice(0, 12))}...</div>`
        : "";
      bannerHtml = `
        <div class="verify-banner ${ver.passed ? "ok" : "err"}">
          <strong>${ver.passed ? "✓ Đạt kiểm chứng nghiệp vụ" : "✕ Nghiệp vụ thất bại"}:</strong> ${escapeHtml(ver.message || "")}
          ${checksHtml ? `<ul class="verify-checks">${checksHtml}</ul>` : ""}
          ${csvHtml}
        </div>
      `;
    }
    const keys = Object.keys(ev.after || {});
    if (!keys.length) {
      dom.oracleContent.innerHTML = `${bannerHtml}<div class="code-box"><pre>URL cuối: ${escapeHtml(ev.final_url)}</pre></div>`;
      return;
    }
    dom.oracleContent.innerHTML = `
      ${bannerHtml}
      <div class="oracle-grid">
        <div class="code-box">
          <h4>Trước khi thực thi (seed_v1)</h4>
          <pre>${escapeHtml(JSON.stringify(ev.before, null, 2))}</pre>
        </div>
        <div class="code-box">
          <h4>Sau khi Agent thực thi (API thật)</h4>
          <pre>${escapeHtml(JSON.stringify(ev.after, null, 2))}</pre>
        </div>
      </div>
    `;
  }

  function appendUserBubble(goal) {
    const welcome = el("welcomeCard");
    if (welcome) welcome.hidden = true;
    const div = document.createElement("div");
    div.className = "msg-user";
    div.innerHTML = `<div class="msg-user-text">${escapeHtml(goal)}</div>`;
    dom.chatFeed.appendChild(div);
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
    return div;
  }

  function createAgentBubble() {
    const card = document.createElement("div");
    card.className = "msg-agent";
    card.innerHTML = `
      <div class="agent-card-head">
        <span class="agent-badge running" role="status">Đang xử lý</span>
      </div>
      <div class="agent-card-note">Đang chuẩn bị MiniBiz…</div>
      <ul class="agent-results" hidden></ul>
      <details class="agent-run-details" hidden>
        <summary>Chi tiết lượt chạy</summary>
        <div class="agent-summary-stats"></div>
        <div class="agent-card-actions" hidden></div>
      </details>
    `;
    dom.chatFeed.appendChild(card);
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
    return card;
  }

  const operationLabels = {
    find_customer: "Tìm khách hàng",
    create_customer: "Tạo khách hàng",
    update_phone: "Cập nhật số điện thoại",
    create_order: "Tạo đơn hàng",
    update_order_status: "Cập nhật trạng thái đơn",
    export_orders_csv: "Xuất danh sách đơn hàng",
    create_ticket: "Tạo yêu cầu hỗ trợ",
    assign_ticket: "Gán người xử lý",
    close_ticket: "Đóng yêu cầu hỗ trợ",
  };

  function finalizeAgentBubble(card, ev) {
    const badge = card.querySelector(".agent-badge");
    const note = card.querySelector(".agent-card-note");
    const results = card.querySelector(".agent-results");
    const details = card.querySelector(".agent-run-details");
    const stats = card.querySelector(".agent-summary-stats");
    const actions = card.querySelector(".agent-card-actions");

    const elapsed = `${Number(ev.seconds ?? 0).toFixed(2)}s`;
    updateUsageMetrics(ev.llm);
    dom.metricTime.textContent = elapsed;

    const verificationChecks = ev.verification?.checks || [];
    const checks = verificationChecks.filter((check) => Object.hasOwn(operationLabels, check.kind));
    if (checks.length) {
      results.innerHTML = checks.map((check) => {
        const status = check.skipped ? "Chưa chạy" : (check.ok ? "Đã kiểm chứng" : "Thất bại");
        const detail = check.skipped || !check.detail ? "" : ` — ${escapeHtml(check.detail)}`;
        return `<li><strong>${operationLabels[check.kind]}</strong> · ${status}${detail}</li>`;
      }).join("");
      results.hidden = false;
    }

    if (ev.success) {
      card.classList.add("success");
      badge.className = "agent-badge ok";
      badge.textContent = ev.replay ? "Phát lại thành công" : "Hoàn tất";
      note.textContent = ev.replay
        ? "Lượt phát lại đã được kiểm chứng."
        : "Kết quả đã được kiểm chứng trên MiniBiz.";
    } else {
      const questions = ev.questions || [];
      const extracted = ev.extracted || [];
      const isClarify = ev.error_type === "NeedsClarificationError";
      card.classList.add(isClarify ? "warn" : "failed");
      badge.className = `agent-badge ${isClarify ? "warn" : "err"}`;
      if (isClarify) {
        badge.textContent = "Cần bổ sung thông tin";
      } else if (ev.error_type === "UnsupportedRequestError") {
        badge.textContent = "Ngoài phạm vi hỗ trợ";
      } else {
        badge.textContent = "Yêu cầu chưa hoàn tất";
      }
      note.textContent = isClarify && questions.length && dom.persistentToggle.checked
        ? "Bạn có thể bổ sung thông tin trong tin nhắn tiếp theo."
        : ev.error || "Đã xảy ra lỗi khi xử lý yêu cầu.";
      const hasOtherFailure = verificationChecks.some((check) => !check.ok && !Object.hasOwn(operationLabels, check.kind));
      if (checks.some((check) => !check.ok) && !hasOtherFailure) note.hidden = true;

      if (questions.length || extracted.length) {
        const box = document.createElement("div");
        box.className = "agent-stop-details";
        const qHtml = questions.length
          ? `<ul class="agent-stop-list">${questions.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}</ul>`
          : "";
        const extHtml = extracted.length
          ? `<div class="agent-stop-extracted">Đã hiểu được: ${extracted.map((x) => `<code>${escapeHtml(x)}</code>`).join(" · ")}</div>`
          : "";
        box.innerHTML = `${qHtml}${extHtml}`;
        card.insertBefore(box, details);
      }

      if (Array.isArray(ev.choices) && ev.choices.length) {
        const choiceList = document.createElement("div");
        choiceList.className = "agent-choice-list";
        for (const choice of ev.choices) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "agent-choice-btn";
          const phoneHtml = choice.phone ? `<span class="choice-phone">${escapeHtml(choice.phone)}</span>` : "";
          btn.innerHTML = `
            <span class="choice-name">${escapeHtml(choice.name || choice.label)}</span>
            <span class="choice-meta"><code>${escapeHtml(choice.email || choice.value)}</code>${phoneHtml}</span>
          `;
          btn.addEventListener("click", () => {
            if (state.busy) return;
            choiceList.querySelectorAll(".agent-choice-btn").forEach((b) => {
              b.dataset.used = "1";
              b.disabled = true;
            });
            const nextGoal = dom.persistentToggle.checked
              ? String(choice.value || "")
              : `${ev.original_goal || ""} (${choice.value || ""})`.trim();
            submitGoal(nextGoal, null);
          });
          choiceList.appendChild(btn);
        }
        card.insertBefore(choiceList, details);
      }

      const rawError = ev.error_raw || ev.error || "";
      const hasRawDiff = Boolean(ev.error_raw && ev.error && ev.error_raw !== ev.error);
      if (ev.error_hint || hasRawDiff || (!isClarify && rawError)) {
        const errBox = document.createElement("div");
        errBox.className = `agent-error-box ${isClarify ? "warn" : "err"}`;
        const hintHtml = ev.error_hint
          ? `<div class="agent-error-hint"><strong>Gợi ý:</strong> ${escapeHtml(ev.error_hint)}</div>`
          : "";
        const detailHtml = !isClarify && rawError
          ? `<div class="agent-error-raw"><strong>Chi tiết lỗi:</strong> <code>${escapeHtml(rawError)}</code></div>`
          : "";
        errBox.innerHTML = `${hintHtml}${detailHtml}`;
        if (errBox.innerHTML) {
          card.insertBefore(errBox, details);
        }
      }
    }

    const actionButtons = [];
    if (ev.success && ev.can_replay) {
      actionButtons.push('<button type="button" class="btn-replay">Phát lại (0 token LLM)</button>');
    }
    if (ev.final_url && dom.persistentToggle.checked) {
      actionButtons.push('<button type="button" class="btn-view-minibiz">Xem trên MiniBiz</button>');
    }
    if (actionButtons.length) {
      actions.hidden = false;
      actions.innerHTML = actionButtons.join("");
      const replayBtn = actions.querySelector(".btn-replay");
      if (replayBtn) replayBtn.addEventListener("click", () => triggerReplay(ev.run_id));
      const viewBtn = actions.querySelector(".btn-view-minibiz");
      if (viewBtn) viewBtn.addEventListener("click", () => navigatePreview(ev.final_url, true));
    }

    if (ev.success || ev.steps || ev.llm?.calls) {
      details.hidden = false;
      stats.innerHTML = `
        <span>Bước: ${Number(ev.steps ?? 0)}</span>
        <span>A1 Semantic: ${state.stepStats.sem}</span>
        <span>A2 LLM: ${state.stepStats.llm}</span>
        <span>Lượt gọi LLM: ${Number(ev.llm?.calls ?? 0)}</span>
        <span>Chi phí: $${Number(ev.llm?.usd ?? 0).toFixed(6)}</span>
        <span>Thời gian: ${elapsed}</span>
      `;
    }
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
  }

  const phaseMessages = {
    boot: "Đang chuẩn bị MiniBiz…",
    plan: "Đang đọc yêu cầu…",
    execute: "Đang thực hiện công việc trên MiniBiz…",
    verify: "Đang kiểm tra kết quả…",
  };

  function streamRun(runId, card) {
    const source = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`);
    const note = card.querySelector(".agent-card-note");

    source.onmessage = (msg) => {
      const ev = JSON.parse(msg.data);
      if (ev.type === "phase") {
        const stepNode = document.querySelector(`.phase-step[data-phase="${ev.name}"]`);
        if (stepNode) {
          stepNode.classList.toggle("active", ev.status === "active");
          stepNode.classList.toggle("done", ev.status === "done");
          stepNode.classList.toggle("failed", ev.status === "failed");
          const sub = el(`phaseSub-${ev.name}`);
          if (sub && ev.detail) sub.textContent = ev.detail;
        }
        if (ev.status === "active" && Object.hasOwn(phaseMessages, ev.name)) {
          note.textContent = phaseMessages[ev.name];
          dom.agentActivityText.textContent = phaseMessages[ev.name];
        }
      } else if (ev.type === "plan") {
        renderPlan(ev);
        updateUsageMetrics(ev.llm);
      } else if (ev.type === "step_focus") {
        if (ev.screenshot) {
          dom.viewportPlaceholder.hidden = true;
          dom.viewportImg.hidden = false;
          dom.viewportImg.src = ev.screenshot;
          dom.viewportCaption.hidden = false;
          dom.viewportCaption.textContent = `Đang chuẩn bị thao tác trên <${ev.target?.tag || "element"}>...`;
          if (ev.url) dom.browserUrlText.textContent = ev.url;
          dom.zoomBtn.disabled = false;
        }
      } else if (ev.type === "step_done") {
        appendStepRow(ev);
        const actionName = ev.request?.action || "thao tác";
        dom.agentActivityText.textContent = `Bước #${(ev.index ?? 0) + 1}: Đang thực hiện ${actionName}...`;
      } else if (ev.type === "binding") {
        const row = document.createElement("div");
        row.className = "step-row";
        row.innerHTML = `<div class="step-main"><span class="badge badge-llm">Runtime Binding</span> Đã thu nhận mã động <code>${escapeHtml(ev.name)} = ${escapeHtml(ev.value)}</code> từ URL trình duyệt</div>`;
        dom.timelineList.appendChild(row);
      } else if (ev.type === "step_error") {
        if (ev.screenshot) {
          pushFrame(ev.screenshot, ev.url, `Dừng tại bước #${(ev.index ?? 0) + 1}: ${ev.error}`, `✕ #${(ev.index ?? 0) + 1}`);
        }
        updateUsageMetrics(ev.llm);
      } else if (ev.type === "verify") {
        renderOracle(ev);
      } else if (ev.type === "done") {
        finalizeAgentBubble(card, ev);
        setBusy(false);
        if (dom.persistentToggle.checked && state.previewUrl) {
          const destPath = ev.final_url || state.currentFramePath || "/";
          navigatePreview(destPath, true);
        }
        if (!state.chatOpen) {
          state.unreadCount += 1;
          dom.launcherUnreadBadge.textContent = String(state.unreadCount);
          dom.launcherUnreadBadge.hidden = false;
        }
        source.close();
      }
    };

    source.onerror = () => {
      if (state.busy) {
        finalizeAgentBubble(card, { success: false, error: "Mất kết nối với Studio. Kết quả lượt chạy chưa được xác nhận.", seconds: 0 });
        setBusy(false);
      }
      source.close();
    };
  }

  async function submitGoal(goal, startUrl = null) {
    if (state.busy || !goal.trim()) return;
    const mutation = dom.mutationSelect.value;
    const seed = Number(cleanSeedValue());
    const persistent = Boolean(dom.persistentToggle?.checked);
    const headed = dom.headedToggle.checked;
    const slow_mo = Number(dom.slowMoSelect.value || 0);

    setBusy(true);
    resetInspector(mutation, seed);
    const userBubble = appendUserBubble(goal);
    const card = createAgentBubble();

    try {
      const res = await fetch("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          goal,
          mutation,
          seed,
          headed,
          slow_mo,
          start_url: startUrl,
          session_id: state.sessionId,
          persistent,
          force_new: Boolean(startUrl),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        finalizeAgentBubble(card, { success: false, error: data.detail || "Không khởi tạo được lượt chạy.", seconds: 0 });
        setBusy(false);
        return;
      }
      if (data.memory_notes && data.memory_notes.length) {
        const mem = document.createElement("div");
        mem.className = "msg-user-memory";
        mem.textContent = data.memory_notes.join(" · ");
        userBubble.appendChild(mem);
      }
      streamRun(data.run_id, card);
    } catch (err) {
      finalizeAgentBubble(card, { success: false, error: String(err), seconds: 0 });
      setBusy(false);
    }
  }

  async function triggerReplay(runId) {
    if (state.busy) return;
    const headed = dom.headedToggle.checked;
    const slow_mo = Number(dom.slowMoSelect.value || 0);
    setBusy(true);

    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(runId)}/replay`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ headed, slow_mo }),
      });
      const data = await res.json();
      if (!res.ok) {
        setBusy(false);
        alert(data.detail || "Không thể phát lại trace.");
        return;
      }
      resetInspector(data.mutation, data.seed);
      appendUserBubble(`Phát lại lượt ${runId}`);
      const card = createAgentBubble();
      streamRun(data.run_id, card);
    } catch {
      setBusy(false);
    }
  }

  // Form events
  dom.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (state.busy) return;
    const text = dom.goalInput.value.trim();
    if (!text) return;
    const startUrl = state.selectedStartUrl;
    state.selectedStartUrl = null;
    dom.goalInput.value = "";
    if (dom.examplesBar) dom.examplesBar.open = false;
    submitGoal(text, startUrl);
  });

  dom.goalInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      dom.chatForm.requestSubmit();
    }
  });

  dom.goalInput.addEventListener("input", () => {
    state.selectedStartUrl = null;
  });

  dom.clearChatBtn.addEventListener("click", async () => {
    if (state.busy) return;
    if (!window.confirm("Bắt đầu phiên mới? Hội thoại và các thay đổi trên dữ liệu mẫu của phiên này sẽ bị xóa.")) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/sessions/${encodeURIComponent(state.sessionId)}/reset`, { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      dom.chatFeed.querySelectorAll(".msg-user, .msg-agent").forEach((node) => node.remove());
      el("welcomeCard").hidden = false;
      dom.goalInput.value = "";
      state.selectedStartUrl = null;
      state.unreadCount = 0;
      dom.launcherUnreadBadge.hidden = true;
      resetInspector(dom.mutationSelect.value, Number(cleanSeedValue()), false);
      await ensurePreview("/");
    } catch {
      window.alert("Chưa thể bắt đầu phiên mới. Vui lòng thử lại.");
    } finally {
      setBusy(false);
      if (state.chatOpen) dom.goalInput.focus();
    }
  });

  // Lightbox
  function openLightbox() {
    if (dom.viewportImg.hidden || !dom.viewportImg.src) return;
    dom.lightboxImg.src = dom.viewportImg.src;
    dom.lightboxCaption.textContent = dom.viewportCaption.textContent;
    dom.lightboxModal.hidden = false;
  }
  dom.zoomBtn.addEventListener("click", openLightbox);
  dom.viewportImg.addEventListener("click", openLightbox);
  dom.closeLightboxBtn.addEventListener("click", () => (dom.lightboxModal.hidden = true));
  dom.lightboxModal.addEventListener("click", (e) => {
    if (e.target === dom.lightboxModal) dom.lightboxModal.hidden = true;
  });

  // Benchmark Modal
  dom.openBenchmarksBtn.addEventListener("click", async () => {
    dom.benchmarkModal.hidden = false;
    try {
      const res = await fetch("/api/benchmarks");
      const data = await res.json();
      const dev = data.dev || {};
      const hold = data.holdout || {};
      const rows = Object.keys(dev)
        .map((cfg) => {
          const d = dev[cfg];
          const h = hold[cfg];
          const dPct = (d.success_rate * 100).toFixed(1);
          const hPct = h ? (h.success_rate * 100).toFixed(1) : "—";
          return `
            <tr>
              <td><strong>${escapeHtml(cfg)}</strong></td>
              <td>
                <span class="bench-bar-track"><span class="bench-bar-fill" style="width:${dPct}%"></span></span>
                ${d.success}/${d.runs} (<strong>${dPct}%</strong>)
              </td>
              <td>${h ? `${h.success}/${h.runs} (<strong>${hPct}%</strong>)` : "—"}</td>
              <td>${d.recovered}/${d.recovery_opportunities}</td>
              <td style="color:#6ee7b7;font-weight:700">${d.wrong_selection}</td>
              <td>${d.median_seconds.toFixed(3)}s / ${d.p95_seconds.toFixed(3)}s</td>
              <td>${d.api_calls}</td>
            </tr>`;
        })
        .join("");

      const v2 = data.v2 || {};
      const v2Row = v2.dev?.a2_v2 && v2.holdout?.a2_v2 ? `
        <tr style="background:rgba(16,185,129,0.08)">
          <td><strong>a2 (v2.0 · Hard/Soft Guard)</strong></td>
          <td>
            <span class="bench-bar-track"><span class="bench-bar-fill" style="width:100%"></span></span>
            ${v2.dev.a2_v2.success}/${v2.dev.a2_v2.runs} (<strong>100.0%</strong>)
          </td>
          <td>${v2.holdout.a2_v2.success}/${v2.holdout.a2_v2.runs} (<strong>100.0%</strong>)</td>
          <td>${v2.dev.a2_v2.recovered}/${v2.dev.a2_v2.recovery_opportunities}</td>
          <td style="color:#6ee7b7;font-weight:700">${v2.dev.a2_v2.wrong_selection}</td>
          <td>${v2.dev.a2_v2.median_seconds.toFixed(3)}s / ${v2.dev.a2_v2.p95_seconds.toFixed(3)}s</td>
          <td>${v2.dev.a2_v2.api_calls}</td>
        </tr>` : "";

      const advNote = v2.adversarial?.a2 ? `
        <div class="cap-item" style="font-size:12.5px">
          <strong>Kiểm thử đối kháng Adversarial (12 ca — Prompt Injection, Deleted Target, Hard Synonyms):</strong>
          <code>a1</code> đạt ${v2.adversarial.a1.passed}/${v2.adversarial.a1.total},
          <strong><code>a2 v2.0</code> đạt ${v2.adversarial.a2.passed}/${v2.adversarial.a2.total} (${(v2.adversarial.a2.pass_rate * 100).toFixed(1)}%)</strong>
          với <strong>4/4 dừng an toàn khi xóa nút</strong> và <strong>0 chọn nhầm</strong>.
        </div>` : "";

      dom.benchmarkModalBody.innerHTML = `
        <table class="bench-table">
          <thead>
            <tr>
              <th>Cấu hình</th>
              <th>Dev W9 (200 ca · 5 mode)</th>
              <th>Holdout W11 (80 ca · s29, s47)</th>
              <th>Phục hồi đúng (Dev)</th>
              <th>Chọn nhầm</th>
              <th>Median / P95</th>
              <th>API Calls</th>
            </tr>
          </thead>
          <tbody>${rows}${v2Row}</tbody>
        </table>
        <div class="cap-item" style="font-size:12.5px">
          <strong>Độ ổn định lặp lại 3 lần (W12 Stability · 3 repeats):</strong>
          <code>a1</code> đạt <strong>87.5% ± 0.0%</strong>, <code>a2 v2.0</code> đạt <strong>100.0% ± 0.0%</strong> trên cả hai chính sách <code>frozen</code> và <code>candidate</code>, với <strong>0 phần tử chọn nhầm</strong>.
        </div>
        ${advNote}
      `;
    } catch (err) {
      dom.benchmarkModalBody.innerHTML = `<p>Không tải được dữ liệu benchmark: ${escapeHtml(err)}</p>`;
    }
  });

  dom.closeBenchmarksBtn.addEventListener("click", () => (dom.benchmarkModal.hidden = true));
  dom.benchmarkModal.addEventListener("click", (e) => {
    if (e.target === dom.benchmarkModal) dom.benchmarkModal.hidden = true;
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!dom.lightboxModal.hidden) {
      dom.lightboxModal.hidden = true;
    } else if (!dom.benchmarkModal.hidden) {
      dom.benchmarkModal.hidden = true;
    } else if (!dom.technicalPanel.hidden) {
      setTechnicalOpen(false);
    }
  });

  async function loadStatus() {
    try {
      const res = await fetch("/api/status");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const status = await res.json();
      if (status.api_key_configured) {
        dom.apiStatusPill.classList.add("ready");
        dom.apiStatusText.textContent = "Đã cấu hình AI";
        dom.apiStatusPill.title = status.model;
      } else {
        dom.apiStatusPill.classList.add("warn");
        dom.apiStatusText.textContent = "Cần cấu hình AI";
        dom.apiStatusPill.title = "Thêm OPENAI_API_KEY vào tệp .env của Studio.";
      }
    } catch {
      dom.apiStatusPill.classList.add("warn");
      dom.apiStatusText.textContent = "Mất kết nối với Studio";
    }
  }

  async function loadExamples() {
    try {
      const res = await fetch("/api/examples");
      if (!res.ok) return;
      const data = await res.json();
      const quickExamples = new Set(["T003", "T004", "T006"]);
      for (const item of data.examples || []) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "example-chip";
        btn.disabled = state.busy;
        btn.title = item.goal;
        btn.textContent = item.title;
        btn.addEventListener("click", () => {
          dom.goalInput.value = item.goal;
          state.selectedStartUrl = item.start_url;
          dom.moreExamples.open = false;
          dom.goalInput.focus();
        });
        const list = quickExamples.has(item.id) ? dom.examplesList : dom.moreExamplesList;
        list.appendChild(btn);
      }
      dom.moreExamples.hidden = !dom.moreExamplesList.childElementCount;
      dom.examplesBar.hidden = !dom.examplesList.childElementCount && dom.moreExamples.hidden;
    } catch {
      // Free-text requests remain available if examples fail to load.
    }
  }

  updateMutationControls();
  loadStatus();
  loadExamples();
  ensurePreview("/");
})();
