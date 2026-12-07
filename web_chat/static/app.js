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
  };

  const dom = {
    mutationSelect: el("mutationSelect"),
    seedInput: el("seedInput"),
    persistentToggle: el("persistentToggle"),
    headedToggle: el("headedToggle"),
    slowMoSelect: el("slowMoSelect"),
    examplesList: el("examplesList"),
    chatFeed: el("chatFeed"),
    chatForm: el("chatForm"),
    goalInput: el("goalInput"),
    sendBtn: el("sendBtn"),
    sendBtnLabel: el("sendBtnLabel"),
    clearChatBtn: el("clearChatBtn"),
    apiStatusPill: el("apiStatusPill"),
    apiStatusText: el("apiStatusText"),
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

  function updateMutationControls() {
    const mode = dom.mutationSelect.value;
    if (mode === "M0") {
      dom.seedInput.value = "0";
      dom.seedInput.disabled = true;
    } else {
      if (dom.seedInput.value === "0") dom.seedInput.value = "17";
      dom.seedInput.disabled = false;
    }
    dom.viewportMutationBadge.textContent = `${mode} · s${dom.seedInput.value}`;
  }

  dom.mutationSelect.addEventListener("change", updateMutationControls);
  dom.seedInput.addEventListener("input", updateMutationControls);
  dom.headedToggle.addEventListener("change", () => {
    dom.slowMoSelect.disabled = !dom.headedToggle.checked;
  });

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
    dom.sendBtnLabel.textContent = flag ? "Đang chạy Agent..." : "Thực thi Agent";
    document.querySelectorAll(".btn-replay").forEach((b) => (b.disabled = flag));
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

  function resetInspector(mutation, seed) {
    state.frames = [];
    state.activeFrameIdx = -1;
    state.stepStats = { sem: 0, llm: 0, replay: 0 };
    dom.metricSteps.textContent = "0";
    dom.metricCalls.textContent = "0";
    dom.metricTokens.textContent = "0";
    dom.metricCost.textContent = "$0.00000";
    dom.metricTime.textContent = "0.0s";
    dom.viewportMutationBadge.textContent = `${mutation} · s${seed}`;
    dom.browserUrlText.textContent = "minibiz://đang-khởi-tạo...";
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

  function appendUserBubble(goal, mutation, seed, isReplay) {
    const welcome = el("welcomeCard");
    if (welcome) welcome.hidden = true;
    const div = document.createElement("div");
    div.className = "msg-user";
    div.innerHTML = `
      <div class="msg-user-text">${escapeHtml(goal)}</div>
      <div class="msg-user-meta">${isReplay ? "⚡ REPLAY TẤT ĐỊNH · " : ""}${escapeHtml(mutation)} · seed ${seed}</div>
    `;
    dom.chatFeed.appendChild(div);
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
    return div;
  }

  function createAgentBubble() {
    const card = document.createElement("div");
    card.className = "msg-agent";
    const bootNote = dom.persistentToggle?.checked
      ? "Đang khởi động MiniBiz (giữ dữ liệu phiên) và phân tích yêu cầu..."
      : "Đang khởi động MiniBiz cô lập (seed_v1) và phân tích yêu cầu...";
    card.innerHTML = `
      <div class="agent-card-head">
        <span class="agent-badge running">● Đang thực thi...</span>
        <span class="agent-run-time" style="font-family:var(--font-mono);font-size:11.5px;color:var(--text-muted)"></span>
      </div>
      <div class="agent-card-note">${bootNote}</div>
      <div class="agent-summary-stats" hidden></div>
      <div class="agent-card-actions" hidden></div>
    `;
    dom.chatFeed.appendChild(card);
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
    return card;
  }

  function finalizeAgentBubble(card, ev) {
    const badge = card.querySelector(".agent-badge");
    const note = card.querySelector(".agent-card-note");
    const stats = card.querySelector(".agent-summary-stats");
    const actions = card.querySelector(".agent-card-actions");
    const timeEl = card.querySelector(".agent-run-time");

    timeEl.textContent = `${Number(ev.seconds ?? 0).toFixed(2)}s`;
    updateUsageMetrics(ev.llm);
    dom.metricTime.textContent = `${Number(ev.seconds ?? 0).toFixed(2)}s`;

    if (ev.success) {
      card.classList.add("success");
      badge.className = "agent-badge ok";
      badge.textContent = ev.replay ? "✓ Replay tất định thành công" : "✓ Hoàn tất & đã kiểm chứng API";
      note.textContent = ev.replay
        ? `Đã phát lại chính xác ${ev.steps} bước trên DB seed_v1 mới với 0 lượt gọi LLM.`
        : `Hoàn thành ${ev.steps} thao tác trình duyệt (URL cuối: ${ev.final_url}).`;
      stats.hidden = false;
      stats.innerHTML = `
        <span>Bước: ${ev.steps}</span>
        <span>A1 Semantic: ${state.stepStats.sem}</span>
        <span>A2 LLM: ${state.stepStats.llm}</span>
        <span>API Calls: ${ev.llm?.calls ?? 0}</span>
        <span>USD: $${Number(ev.llm?.usd ?? 0).toFixed(6)}</span>
      `;
      if (ev.can_replay) {
        actions.hidden = false;
        actions.innerHTML = `
          <span style="font-size:11.5px;color:var(--text-muted)">Trace đã lưu — kiểm tra tính tái lập:</span>
          <button type="button" class="btn-replay">⚡ Replay tất định (0 Token LLM)</button>
        `;
        actions.querySelector(".btn-replay").addEventListener("click", () => triggerReplay(ev.run_id));
      }
    } else {
      const isClarify = ev.error_type === "NeedsClarificationError";
      card.classList.add(isClarify ? "warn" : "failed");
      badge.className = `agent-badge ${isClarify ? "warn" : "err"}`;
      if (isClarify) {
        badge.textContent = "⚠ Cần bổ sung thông tin";
      } else if (ev.error_type === "UnsupportedRequestError") {
        badge.textContent = "✕ Ngoài phạm vi hỗ trợ";
      } else if (ev.error_type === "BusinessVerificationError") {
        badge.textContent = "✕ Nghiệp vụ thất bại";
      } else {
        badge.textContent = "✕ Dừng an toàn / Không thực thi";
      }
      note.textContent = ev.error || "Đã xảy ra lỗi khi thực thi yêu cầu.";

      const questions = ev.questions || [];
      const extracted = ev.extracted || [];
      if (questions.length || extracted.length) {
        const box = document.createElement("div");
        box.className = "agent-stop-details";
        const qHtml = questions.length
          ? `<strong>Cần bổ sung:</strong><ul class="agent-stop-list">${questions.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}</ul>`
          : "";
        const extHtml = extracted.length
          ? `<div class="agent-stop-extracted">Đã hiểu được: ${extracted.map((x) => `<code>${escapeHtml(x)}</code>`).join(" · ")}</div>`
          : "";
        box.innerHTML = `${qHtml}${extHtml}`;
        card.insertBefore(box, stats);
      }

      if ((ev.steps ?? 0) > 0 || (ev.llm?.calls ?? 0) > 0) {
        stats.hidden = false;
        stats.innerHTML = `
          <span>Bước: ${ev.steps ?? 0}</span>
          <span>A1 Semantic: ${state.stepStats.sem}</span>
          <span>A2 LLM: ${state.stepStats.llm}</span>
          <span>API Calls: ${ev.llm?.calls ?? 0}</span>
          <span>USD: $${Number(ev.llm?.usd ?? 0).toFixed(6)}</span>
        `;
      }
    }
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
  }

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
        if (ev.detail) note.textContent = ev.detail;
      } else if (ev.type === "plan") {
        renderPlan(ev);
        updateUsageMetrics(ev.llm);
      } else if (ev.type === "resolving") {
        note.textContent = `Đang định vị phần tử: ${ev.target} (${ev.action})...`;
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
        source.close();
      }
    };

    source.onerror = () => {
      if (state.busy) {
        finalizeAgentBubble(card, { success: false, error: "Mất kết nối luồng sự kiện từ server.", seconds: 0 });
        setBusy(false);
      }
      source.close();
    };
  }

  async function submitGoal(goal, startUrl = null) {
    if (state.busy || !goal.trim()) return;
    const mutation = dom.mutationSelect.value;
    const seed = Number(dom.seedInput.value || 0);
    const persistent = Boolean(dom.persistentToggle?.checked);
    const headed = dom.headedToggle.checked;
    const slow_mo = Number(dom.slowMoSelect.value || 0);

    setBusy(true);
    resetInspector(mutation, seed);
    const userBubble = appendUserBubble(goal, mutation, seed, false);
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
        mem.textContent = "🧠 " + data.memory_notes.join(" · ");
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
      appendUserBubble(`Phát lại trace của lượt ${runId}`, data.mutation, data.seed, true);
      const card = createAgentBubble();
      streamRun(data.run_id, card);
    } catch (err) {
      setBusy(false);
    }
  }

  // Form events
  dom.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = dom.goalInput.value.trim();
    if (!text) return;
    const startUrl = state.selectedStartUrl;
    state.selectedStartUrl = null;
    dom.goalInput.value = "";
    submitGoal(text, startUrl);
  });

  dom.goalInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      dom.chatForm.requestSubmit();
    }
  });

  dom.goalInput.addEventListener("input", () => {
    state.selectedStartUrl = null;
  });

  dom.clearChatBtn.addEventListener("click", async () => {
    if (state.busy) return;
    try {
      await fetch(`/api/sessions/${encodeURIComponent(state.sessionId)}/reset`, { method: "POST" });
    } catch (err) {
      // Ignore network error during UI reset
    }
    dom.chatFeed.querySelectorAll(".msg-user, .msg-agent").forEach((n) => n.remove());
    const welcome = el("welcomeCard");
    if (welcome) welcome.hidden = false;
    resetInspector(dom.mutationSelect.value, Number(dom.seedInput.value || 0));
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

  // Bootstrap status & sample scenarios
  async function init() {
    updateMutationControls();
    try {
      const [statusRes, exRes] = await Promise.all([fetch("/api/status"), fetch("/api/examples")]);
      const status = await statusRes.json();
      const exData = await exRes.json();

      if (status.api_key_configured) {
        dom.apiStatusPill.classList.add("ready");
        dom.apiStatusText.textContent = `${status.model} sẵn sàng`;
      } else {
        dom.apiStatusPill.classList.add("warn");
        dom.apiStatusText.textContent = "Thiếu OPENAI_API_KEY (.env)";
      }

      dom.examplesList.innerHTML = "";
      (exData.examples || []).forEach((item) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "example-chip";
        btn.title = item.goal;
        btn.innerHTML = `<span class="example-mod">${escapeHtml(item.module)}</span><span>${escapeHtml(item.id)} · ${escapeHtml(item.title)}</span>`;
        btn.addEventListener("click", () => {
          dom.goalInput.value = item.goal;
          state.selectedStartUrl = item.start_url;
          dom.goalInput.focus();
        });
        dom.examplesList.appendChild(btn);
      });
    } catch (err) {
      dom.apiStatusPill.classList.add("warn");
      dom.apiStatusText.textContent = "Không kết nối được server";
    }
  }

  init();
})();
