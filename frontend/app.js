(() => {
  "use strict";

  const STORAGE_KEY = "hydro-advisor-chat-v1";
  const TDS_THRESHOLD = 650;
  const GAUGE_MAX = 2000;

  const $ = (id) => document.getElementById(id);
  const els = {
    messages: $("messages"), welcome: $("welcome"), composer: $("composer"), input: $("input"),
    send: $("sendBtn"), reset: $("resetBtn"), panel: $("profilePanel"), toggle: $("profileToggle"),
    close: $("panelClose"), scrim: $("scrim"), dot: $("profileDot"),
    tdsValue: $("tdsValue"), tdsSource: $("tdsSource"), marker: $("gaugeMarker"),
    fLocation: $("fLocation"), fUseCase: $("fUseCase"), fPipe: $("fPipe"), fDaily: $("fDaily"),
    fHours: $("fHours"), fFlow: $("fFlow"), recCard: $("recCard"), recBody: $("recBody"),
  };
  els.welcomeTemplate = els.welcome.cloneNode(true);

  /** @type {{role:'user'|'assistant', content:string, backend?:object, profile?:object}[]} */
  let messages = [];
  let pending = false;

  // ------------------------------------------------------------------ utils
  const escapeHtml = (s) =>
    String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const inline = (s) =>
    escapeHtml(s)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*(?!\s)(.+?)\*(?!\*)/g, "$1<em>$2</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");

  /** Tiny, safe markdown renderer: paragraphs, bullet/numbered lists, bold, italic, headings. */
  function renderMarkdown(text) {
    const lines = String(text).replace(/\r/g, "").split("\n");
    let html = "", list = null, para = [];
    const flushPara = () => { if (para.length) { html += `<p>${para.map(inline).join("<br>")}</p>`; para = []; } };
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    for (const raw of lines) {
      let line = raw.trim();
      // Fallback for markdown tables: skip separator rows, render other rows as bullets.
      if (/^\|.*\|$/.test(line)) {
        if (/^\|[\s:|-]+\|$/.test(line)) continue;
        line = "- " + line.slice(1, -1).split("|").map((c) => c.trim()).filter(Boolean).join(" · ");
      }
      const bullet = line.match(/^[-*•]\s+(.*)$/);
      const numbered = line.match(/^\d+[.)]\s+(.*)$/);
      const heading = line.match(/^#{1,6}\s+(.*)$/);
      if (bullet || numbered) {
        flushPara();
        const type = bullet ? "ul" : "ol";
        if (list !== type) { closeList(); html += `<${type}>`; list = type; }
        html += `<li>${inline((bullet || numbered)[1])}</li>`;
      } else if (heading) {
        flushPara(); closeList();
        html += `<p><strong>${inline(heading[1])}</strong></p>`;
      } else if (!line) {
        flushPara(); closeList();
      } else {
        closeList(); para.push(line);
      }
    }
    flushPara(); closeList();
    return html;
  }

  const num = (n) => Number(n).toLocaleString("en-IN");
  const FRACTIONS = { 0.5: "½", 0.75: "¾", 1.25: "1¼", 1.5: "1½", 2.5: "2½" };
  const pipeLabel = (s) => `${FRACTIONS[s] || s}" (${s} inch)`;
  const titleCase = (s) => String(s).toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase());

  const DROP_SVG = '<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 3C16 3 6 14.5 6 20.5a10 10 0 0 0 20 0C26 14.5 16 3 16 3z"/></svg>';

  // ---------------------------------------------------------------- storage
  function save() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(messages)); } catch { /* quota / private mode */ }
  }
  function load() {
    try {
      const data = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
      return Array.isArray(data) ? data.filter((m) => m && typeof m.content === "string") : [];
    } catch { return []; }
  }

  // -------------------------------------------------------------- rendering
  function renderAll() {
    els.messages.innerHTML = "";
    if (!messages.length) {
      const w = els.welcomeTemplate.cloneNode(true);
      els.messages.appendChild(w);
      bindWelcome(w);
    } else {
      const lastAssistant = messages.map((m) => m.role).lastIndexOf("assistant");
      messages.forEach((m, i) => appendMessage(m, i === lastAssistant && i === messages.length - 1));
    }
    updateProfile();
    scrollToBottom();
  }

  function appendMessage(msg, interactive) {
    const row = document.createElement("div");
    row.className = `msg ${msg.role}`;
    row.innerHTML = `<div class="avatar">${DROP_SVG}</div><div class="bubble"></div>`;
    const bubble = row.querySelector(".bubble");
    if (msg.role === "user") bubble.textContent = msg.content;
    else bubble.innerHTML = renderMarkdown(msg.content);
    els.messages.appendChild(row);

    if (msg.role === "assistant" && msg.backend) {
      const attach = renderAttachments(msg.backend, interactive);
      if (attach) els.messages.appendChild(attach);
    }
    return row;
  }

  function renderAttachments(b, interactive) {
    const wrap = document.createElement("div");
    wrap.className = "attach";

    if (b.status === "complete" && b.quote) {
      wrap.appendChild(renderQuote(b));
    } else if (Array.isArray(b.options) && b.options.length) {
      const grid = document.createElement("div");
      grid.className = "options";
      for (const o of b.options) {
        const btn = document.createElement("button");
        btn.className = "option";
        btn.disabled = !interactive;
        btn.innerHTML = `
          <span class="option-model">${escapeHtml(o.model)}</span>
          <span class="option-desc">${escapeHtml(o.application_desc || "")}</span>
          ${o.flow_rate_lpm ? `<span class="spec">${escapeHtml(o.flow_rate_lpm)} L/min</span>` : ""}
          <span class="option-price">${escapeHtml(o.price_display || "₹" + num(o.price))}</span>`;
        btn.addEventListener("click", () => send(`I'll go with the ${o.model}.`));
        grid.appendChild(btn);
      }
      wrap.appendChild(grid);
    } else if (Array.isArray(b.suggestions) && b.suggestions.length && interactive) {
      const chips = document.createElement("div");
      chips.className = "chips";
      for (const s of b.suggestions) {
        const c = document.createElement("button");
        c.className = "chip";
        c.textContent = s.label;
        c.addEventListener("click", () => send(s.message));
        chips.appendChild(c);
      }
      wrap.appendChild(chips);
    } else {
      return null;
    }
    return wrap;
  }

  function renderQuote(b) {
    const q = b.quote, p = q.primary_system;
    const el = document.createElement("div");
    el.className = "quote";
    const specs = [];
    if (p.pipe_size) specs.push(`${pipeLabel(p.pipe_size)} pipe`);
    if (p.flow_rate_lpm) specs.push(`${p.flow_rate_lpm} L/min`);
    if (p.max_lph) specs.push(`Up to ${num(p.max_lph)} LPH`);
    if (p.power_watts) specs.push(`${p.power_watts} W`);
    if (b.required_flow_lph) specs.push(`Your need: ${num(b.required_flow_lph)} LPH`);

    const line = (item, sub, price) => `
      <div class="quote-line">
        <div class="quote-item"><b>${escapeHtml(item)}</b>${sub ? `<small>${escapeHtml(titleCase(sub))}</small>` : ""}</div>
        <div class="quote-price">${escapeHtml(price)}</div>
      </div>`;

    el.innerHTML = `
      <div class="quote-head">
        <span class="quote-type">${escapeHtml(b.system_type || "Your system")} quote</span>
        ${b.tds ? `<span class="quote-why">for ${num(b.tds)} ppm TDS</span>` : ""}
      </div>
      ${line(p.model, p.application_desc, p.price_display)}
      ${(q.accessories || []).map((a) => line(a.model, a.application_desc, a.price_display)).join("")}
      <div class="quote-total"><span>Total MRP</span><span>${escapeHtml(q.total_mrp_display)}</span></div>
      ${specs.length ? `<div class="quote-specs">${specs.map((s) => `<span class="spec">${escapeHtml(s)}</span>`).join("")}</div>` : ""}`;
    return el;
  }

  function showTyping() {
    const row = document.createElement("div");
    row.className = "msg assistant";
    row.id = "typing";
    row.innerHTML = `<div class="avatar">${DROP_SVG}</div>
      <div class="bubble"><span class="typing"><span></span><span></span><span></span></span><span class="typing-label">Reading your message…</span></div>`;
    els.messages.appendChild(row);
    scrollToBottom();
    const steps = ["Checking groundwater data for your area…", "Matching systems from our catalogue…", "Preparing your quote…"];
    let i = 0;
    const timer = setInterval(() => {
      const label = row.querySelector(".typing-label");
      if (!label || i >= steps.length) return clearInterval(timer);
      label.textContent = steps[i++];
    }, 1800);
    return () => { clearInterval(timer); row.remove(); };
  }

  function showError(text) {
    const row = document.createElement("div");
    row.className = "msg assistant";
    row.innerHTML = `<div class="avatar">${DROP_SVG}</div><div class="bubble error"><div></div><button class="retry">Try again</button></div>`;
    row.querySelector(".bubble div").textContent = text;
    row.querySelector(".retry").addEventListener("click", () => { row.remove(); request(); });
    els.messages.appendChild(row);
    scrollToBottom();
  }

  const scrollToBottom = () => requestAnimationFrame(() => { els.messages.scrollTop = els.messages.scrollHeight; });

  // ---------------------------------------------------------------- profile
  function latest(key) {
    for (let i = messages.length - 1; i >= 0; i--) if (messages[i][key]) return messages[i][key];
    return null;
  }

  function setField(el, value) {
    const text = value ?? "—";
    const changed = el.textContent !== text;
    el.textContent = text;
    el.classList.toggle("empty", value == null);
    if (changed && value != null) {
      const f = el.closest(".field");
      if (f) { f.classList.remove("flash"); void f.offsetWidth; f.classList.add("flash"); }
    }
  }

  function updateProfile() {
    const p = latest("profile") || {};
    const lastMsg = messages[messages.length - 1];
    const backend = (lastMsg && lastMsg.role === "assistant" && lastMsg.backend) || {};
    const missing = new Set(backend.missing || []);

    document.querySelectorAll(".tag[data-missing]").forEach((t) => t.classList.toggle("show", missing.has(t.dataset.missing)));

    const place = [p.location_or_village, p.district_or_city, p.state].filter(Boolean);
    setField(els.fLocation, place.length ? [...new Set(place)].join(", ") : null);
    setField(els.fUseCase, p.use_case || null);
    setField(els.fPipe, p.pipe_size ? pipeLabel(p.pipe_size) : null);
    setField(els.fDaily, p.daily_consumption ? `${num(p.daily_consumption)} L/day` : null);
    setField(els.fHours, p.pumping_hours ? `${p.pumping_hours} h/day` : null);
    setField(els.fFlow, p.flow_rate ? `${num(p.flow_rate)} LPH` : null);

    if (p.tds) {
      els.tdsValue.textContent = num(p.tds);
      const hard = p.tds > TDS_THRESHOLD;
      els.tdsSource.textContent =
        (p.tds_source === "user" ? "From your water test" : "Estimated from the nearest CGWB groundwater sample") +
        (hard ? " · Hard water → Hydro-soft" : " · Hydroenergiser range");
      els.marker.hidden = false;
      els.marker.style.left = `${Math.min(p.tds / GAUGE_MAX, 1) * 100}%`;
    } else {
      els.tdsValue.textContent = "—";
      els.tdsSource.textContent = "Share your location or a TDS reading";
      els.marker.hidden = true;
    }

    // Recommendation: the most recent completed quote.
    let rec = null;
    for (let i = messages.length - 1; i >= 0; i--) {
      const b = messages[i].backend;
      if (b && b.status === "complete" && b.quote) { rec = b; break; }
    }
    if (rec) {
      const q = rec.quote;
      els.recBody.innerHTML = `
        <div class="rec-model">${escapeHtml(q.primary_system.model)}</div>
        <div class="rec-type">${escapeHtml(rec.system_type)}${q.accessories && q.accessories.length ? ` + ${q.accessories.map((a) => escapeHtml(a.model)).join(", ")}` : ""}</div>
        <div class="rec-total">Total MRP <b>${escapeHtml(q.total_mrp_display)}</b></div>`;
    }
    els.recCard.hidden = !rec;

    const anyData = p.tds || place.length || p.pipe_size || p.use_case;
    els.dot.className = `dot ${rec ? "done" : anyData ? "partial" : ""}`;
  }

  // ----------------------------------------------------------------- network
  async function request() {
    pending = true;
    setBusy(true);
    const hideTyping = showTyping();
    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: messages.slice(-24).map(({ role, content }) => ({ role, content })) }),
      });
      let data = {};
      try { data = await res.json(); } catch { /* non-JSON error page */ }
      hideTyping();
      if (!res.ok) {
        const detail = typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.";
        showError(detail);
        return;
      }
      messages.push({
        role: "assistant",
        content: data.agent_message || "Sorry, I didn't get that. Could you rephrase?",
        backend: data.backend_data || {},
        profile: data.profile || null,
      });
      save();
      renderAll();
    } catch {
      hideTyping();
      showError("Can't reach the server. Check your connection and try again.");
    } finally {
      pending = false;
      setBusy(false);
      els.input.focus();
    }
  }

  function send(text) {
    const content = String(text || "").trim();
    if (!content || pending) return;
    messages.push({ role: "user", content: content.slice(0, 2000) });
    save();
    renderAll();
    request();
  }

  function setBusy(busy) {
    els.send.disabled = busy || !els.input.value.trim();
    document.querySelectorAll(".option, .chip").forEach((b) => { if (busy) b.disabled = true; });
  }

  // ------------------------------------------------------------------ events
  function bindWelcome(root) {
    root.querySelectorAll(".usecase").forEach((b) =>
      b.addEventListener("click", () => {
        els.input.value = b.dataset.prompt + "I'm in ";
        autosize();
        els.input.focus();
        els.input.setSelectionRange(els.input.value.length, els.input.value.length);
        els.send.disabled = false;
      })
    );
    root.querySelectorAll("[data-send]").forEach((b) => b.addEventListener("click", () => send(b.dataset.send)));
  }

  function autosize() {
    els.input.style.height = "auto";
    els.input.style.height = `${Math.min(els.input.scrollHeight, 160)}px`;
  }

  els.composer.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = els.input.value;
    els.input.value = "";
    autosize();
    send(text);
  });
  els.input.addEventListener("input", () => { autosize(); els.send.disabled = pending || !els.input.value.trim(); });
  els.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); els.composer.requestSubmit(); }
  });

  els.reset.addEventListener("click", () => {
    if (pending) return;
    if (messages.length && !confirm("Start a new consultation? Your current chat will be cleared.")) return;
    messages = [];
    save();
    renderAll();
    els.input.focus();
  });

  const setPanel = (open) => {
    els.panel.classList.toggle("open", open);
    els.scrim.hidden = !open;
    els.toggle.setAttribute("aria-expanded", String(open));
  };
  els.toggle.addEventListener("click", () => setPanel(!els.panel.classList.contains("open")));
  els.close.addEventListener("click", () => setPanel(false));
  els.scrim.addEventListener("click", () => setPanel(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setPanel(false); });

  // -------------------------------------------------------------------- init
  messages = load();
  // A stored chat ending on a user message means the last request never finished.
  if (messages.length && messages[messages.length - 1].role === "user") messages.pop();
  els.send.disabled = true;
  renderAll();
})();
