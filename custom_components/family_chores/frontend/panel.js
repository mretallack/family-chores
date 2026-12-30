/* Family Chores panels: child page and parent dashboard. */
const STYLES = `
  :host { display: block; min-height: 100vh; background: var(--primary-background-color, #f5f7fa); color: var(--primary-text-color, #1d2733); font-family: var(--paper-font-body1_-_font-family, Roboto, Arial, sans-serif); }
  .wrap { max-width: 900px; margin: 0 auto; padding: 16px; }
  .card { background: var(--card-background-color, #fff); border-radius: 18px; padding: 16px; margin: 12px 0; box-shadow: 0 2px 8px rgba(0,0,0,.08); }
  h1 { margin: 4px 0 12px; font-size: 1.5rem; }
  h2 { margin: 0 0 10px; font-size: 1.15rem; }
  .muted { opacity: .7; font-size: .9rem; }
  .row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  .stat { flex: 1 1 120px; background: var(--secondary-background-color, #eef2f7); border-radius: 14px; padding: 12px; text-align: center; }
  .stat .big { font-size: 1.7rem; font-weight: 700; }
  .chore { display: flex; gap: 12px; align-items: center; padding: 12px 0; border-top: 1px solid var(--divider-color, #e3e7ec); }
  .chore:first-child { border-top: 0; }
  .chore .grow { flex: 1; }
  .chore .title { font-size: 1.2rem; font-weight: 600; }
  button { border: 0; border-radius: 14px; padding: 12px 18px; font-size: 1rem; font-weight: 600; cursor: pointer; background: var(--primary-color, #3b82f6); color: #fff; }
  button.done { font-size: 1.25rem; padding: 18px 28px; min-width: 110px; background: #2f9e44; }
  button.secondary { background: #64748b; }
  button.danger { background: #d9480f; }
  button:disabled { opacity: .45; cursor: not-allowed; }
  input, select, textarea { font: inherit; padding: 8px 10px; border-radius: 10px; border: 1px solid var(--divider-color, #cbd5e1); background: var(--card-background-color, #fff); color: inherit; }
  label { display: inline-flex; gap: 6px; align-items: center; margin: 4px 10px 4px 0; }
  .banner { padding: 12px 16px; border-radius: 12px; background: #fff3bf; margin: 12px 0; font-weight: 600; }
  .banner.up { background: #ffe3e3; }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
  .tabs button { background: var(--secondary-background-color, #e2e8f0); color: var(--primary-text-color, #1d2733); padding: 10px 14px; }
  .tabs button.active { background: var(--primary-color, #3b82f6); color: #fff; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; }
  .field { display: flex; flex-direction: column; gap: 4px; margin: 6px 0; }
  .item { border-top: 1px solid var(--divider-color, #e3e7ec); padding: 10px 0; }
  .item:first-child { border-top: 0; }
  .pill { display: inline-block; padding: 2px 9px; border-radius: 99px; background: var(--secondary-background-color, #e2e8f0); font-size: .8rem; margin-left: 6px; }
  .ok { color: #2f9e44; }
  .late { color: #d9480f; }
  .waiting { color: #b45309; }
  table { width: 100%; border-collapse: collapse; font-size: .9rem; }
  th, td { text-align: left; padding: 6px 4px; border-bottom: 1px solid var(--divider-color, #e3e7ec); }
  .error { color: #c92a2a; margin: 8px 0; }
  .topbar { display: flex; align-items: center; gap: 10px; margin: 4px 0 12px; }
  .topbar h1 { flex: 1; margin: 0; font-size: 1.25rem; }
  .topbar button { padding: 10px 14px; }
  .help { opacity: .7; font-size: .85rem; margin-top: 2px; max-width: 680px; }
  .screen-picker { max-height: 220px; overflow-y: auto; border: 1px solid var(--divider-color, #cbd5e1); border-radius: 10px; padding: 6px 8px; margin-top: 4px; }
  .screen-option { display: flex; gap: 8px; align-items: center; width: 100%; margin: 2px 0; }
  .screen-option input { flex: none; }
  .hidden { display: none !important; }
`;

const SCREEN_DOMAINS = ["binary_sensor", "switch", "input_boolean"];

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function moneyDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString();
  } catch (_) {
    return iso;
  }
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

class FamilyChoresBase extends HTMLElement {
  constructor(mode) {
    super();
    this.mode = mode;
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${STYLES}</style><div class="wrap"><div class="card">Loading…</div></div>`;
    this._hass = null;
    this._loaded = false;
    this._unsub = null;
    this._error = "";
    this._tab = "waiting";
    this._report = null;
    this._choreEditor = null;
    this._screenSearch = {};
    this._childPage = null;
    this._parentPage = null;
    this._parentOnly = false;
    this._editorPushed = false;
    this._onPopState = () => {
      if (this._choreEditor) {
        this._choreEditor = null;
        this._editorPushed = false;
        this._render();
      }
    };
    this._onFocus = () => {
      if (this._hass) this._load();
    };
    this._onVisibility = () => {
      if (document.visibilityState === "visible" && this._hass) this._load();
    };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loaded && hass && hass.connection) {
      this._loaded = true;
      window.addEventListener("focus", this._onFocus);
      window.addEventListener("popstate", this._onPopState);
      document.addEventListener("visibilitychange", this._onVisibility);
      this._start();
    }
  }

  get hass() {
    return this._hass;
  }

  disconnectedCallback() {
    window.removeEventListener("focus", this._onFocus);
    window.removeEventListener("popstate", this._onPopState);
    document.removeEventListener("visibilitychange", this._onVisibility);
    if (this._unsub) {
      this._unsub.then((fn) => fn && fn()).catch(() => {});
      this._unsub = null;
    }
  }

  async _start() {
    try {
      this._unsub = this._hass.connection.subscribeMessage(
        () => this._load(),
        { type: "family_chores/subscribe_updates" }
      );
    } catch (_) {
      this._unsub = null;
    }
    await this._load();
  }

  async _load() {
    try {
      if (this.mode === "child") {
        this._childPage = await this._hass.callWS({ type: "family_chores/get_child_page" });
      } else {
        this._parentPage = await this._hass.callWS({ type: "family_chores/get_parent_data" });
      }
      this._error = "";
      this._parentOnly = false;
      this._render();
    } catch (err) {
      if (this.mode === "parent" && err?.code === "unauthorized") {
        this._parentOnly = true;
        this._parentPage = null;
        this._error = "";
        this._render();
        return;
      }
      this._error = err?.message || String(err);
      this._render();
    }
  }

  async _call(payload) {
    this._error = "";
    try {
      const result = await this._hass.callWS(payload);
      await this._load();
      return result;
    } catch (err) {
      this._error = err?.message || err?.code || String(err);
      this._render();
      return null;
    }
  }

  _render() {
    if (this.mode === "child") this._renderChild();
    else this._renderParent();
    this.shadowRoot.querySelectorAll("[data-action]").forEach((el) => {
      el.addEventListener("click", (ev) => this._onClick(ev));
    });
    this.shadowRoot.querySelectorAll("form[data-form]").forEach((form) => {
      form.addEventListener("submit", (ev) => this._onSubmit(ev));
    });
    this.shadowRoot.querySelectorAll("[data-change]").forEach((el) => {
      el.addEventListener("change", (ev) => this._onChange(ev));
    });
    this.shadowRoot.querySelectorAll("[data-screen-search]").forEach((el) => {
      el.addEventListener("input", (ev) => this._onScreenSearch(ev));
    });
  }

  _openChoreEditor(chore) {
    this._choreEditor = { chore: chore || null };
    this._tab = "chores";
    this._error = "";
    this._editorPushed = false;
    try {
      window.history.pushState({ familyChoresEditor: true }, "");
      this._editorPushed = true;
    } catch (_) {
      // history not available; editor still opens
    }
    this._render();
    window.scrollTo(0, 0);
  }

  _stepBackFromEditor() {
    if (!this._editorPushed) return;
    this._editorPushed = false;
    try {
      window.history.back();
    } catch (_) {
      // no history to step back to
    }
  }

  _closeChoreEditor(goBack = true) {
    this._choreEditor = null;
    if (goBack) this._stepBackFromEditor();
    this._render();
  }

  _onScreenSearch(ev) {
    const input = ev.currentTarget;
    const childId = input.dataset.screenSearch;
    const query = input.value.trim().toLowerCase();
    this._screenSearch[childId] = input.value;
    const picker = input.closest("form")?.querySelector("[data-screen-picker]");
    if (!picker) return;
    picker.querySelectorAll(".screen-option").forEach((row) => {
      row.classList.toggle("hidden", Boolean(query) && !row.dataset.text.includes(query));
    });
  }

  async _onClick(ev) {
    const target = ev.currentTarget;
    const action = target.dataset.action;
    const id = target.dataset.id;
    if (action === "home") {
      window.location.href = "/";
      return;
    } else if (action === "back") {
      if (this._choreEditor) {
        this._closeChoreEditor(true);
        return;
      }
      if (window.history.length > 1) window.history.back();
      else window.location.href = "/";
      return;
    } else if (action === "done") {
      await this._call({ type: "family_chores/submit_done", chore_id: id });
    } else if (action === "buy") {
      await this._call({ type: "family_chores/buy_minutes", minutes: Number(target.dataset.minutes) });
    } else if (action === "tab") {
      this._tab = target.dataset.tab;
      this._render();
    } else if (action === "approve") {
      const bonus = target.dataset.bonus;
      const payload = { type: "family_chores/approve", submission_id: id };
      if (bonus !== undefined && bonus !== "") payload.bonus_points = Number(bonus);
      await this._call(payload);
    } else if (action === "approve-custom") {
      const input = target.closest(".item")?.querySelector(".bonus-input");
      const bonus = Number(input?.value || 0);
      if (!Number.isFinite(bonus) || bonus < 0) {
        this._error = "Bonus must be 0 or more";
        this._render();
        return;
      }
      await this._call({ type: "family_chores/approve", submission_id: id, bonus_points: bonus });
    } else if (action === "reject") {
      const reason = prompt("Reason (optional):") || "";
      await this._call({ type: "family_chores/reject", submission_id: id, reason });
    } else if (action === "archive-child") {
      await this._call({ type: "family_chores/archive_child", child_id: id, active: target.dataset.active !== "1" });
    } else if (action === "add-chore") {
      this._openChoreEditor(null);
    } else if (action === "edit-chore") {
      this._openChoreEditor(this._parentPage.chores.find((c) => c.id === id) || null);
    } else if (action === "cancel-edit-chore") {
      this._closeChoreEditor(true);
    } else if (action === "toggle-chore") {
      await this._call({ type: "family_chores/update_chore", chore_id: id, active: target.dataset.active !== "1" });
    } else if (action === "archive-chore") {
      if (confirm("Archive this chore? History stays.")) {
        await this._call({ type: "family_chores/archive_chore", chore_id: id });
      }
    }
  }

  async _onChange(ev) {
    const el = ev.currentTarget;
    const action = el.dataset.change;
    if (action === "child") {
      this._selectedChild = el.value;
      this._render();
    } else if (action === "repeat") {
      const template = el.value === "template";
      const form = el.closest("form");
      if (form) {
        form.querySelectorAll("[data-scheduled-only]").forEach((node) => {
          node.classList.toggle("hidden", template);
        });
      }
    }
  }

  async _onSubmit(ev) {
    ev.preventDefault();
    const form = ev.currentTarget;
    const kind = form.dataset.form;
    const fd = new FormData(form);
    const data = Object.fromEntries(fd.entries());
    if (kind === "add-child") {
      const payload = { type: "family_chores/add_child", ha_user_id: data.ha_user_id, name: data.name, colour: data.colour, icon: data.icon };
      await this._call(payload);
    } else if (kind === "update-child") {
      const entities = [...form.querySelectorAll("input[name=screen_entities]:checked")].map(
        (c) => c.value
      );
      await this._call({
        type: "family_chores/update_child",
        child_id: data.child_id,
        name: data.name,
        colour: data.colour,
        icon: data.icon,
        screen_entities: entities,
      });
    } else if (kind === "chore") {
      const editing = this._choreEditor?.chore || null;
      const childIds = [...form.querySelectorAll("input[name=child_ids]:checked")].map(
        (c) => c.value
      );
      if (!editing && !childIds.length) {
        this._error = "Pick at least one child.";
        this._render();
        return;
      }
      const payload = {
        type: editing ? "family_chores/update_chore" : "family_chores/add_chore",
        title: data.title,
        points: Number(data.points || 0),
        early_bonus: Number(data.early_bonus || 0),
        repeat: data.repeat,
        weekdays: [...form.querySelectorAll("input[name=weekdays]:checked")].map((c) => Number(c.value)),
        due_date: data.due_date || null,
        due_time: data.due_time || null,
        hide_after_due: form.querySelector("input[name=hide_after_due]")?.checked || false,
        note: data.note || "",
        icon: data.icon || "",
        active: form.querySelector("input[name=active]")?.checked ?? true,
      };
      if (editing) {
        payload.chore_id = editing.id;
      } else {
        payload.child_ids = childIds;
      }
      const res = await this._call(payload);
      if (res) {
        this._choreEditor = null;
        this._stepBackFromEditor();
        this._render();
      }
    } else if (kind === "adjust") {
      const childId = data.child_id;
      const pointsDelta = Number(data.points_delta || 0);
      const minutesDelta = Number(data.minutes_delta || 0);
      if (pointsDelta) await this._call({ type: "family_chores/adjust_points", child_id: childId, delta: pointsDelta, reason: data.reason || "" });
      if (minutesDelta) await this._call({ type: "family_chores/adjust_minutes", child_id: childId, delta: minutesDelta, reason: data.reason || "" });
    } else if (kind === "report") {
      try {
        this._report = await this._hass.callWS({
          type: "family_chores/get_report",
          child_id: data.child_id,
          range: data.range,
          start: data.start || undefined,
          end: data.end || undefined,
        });
        this._error = "";
      } catch (err) {
        this._error = err?.message || String(err);
      }
      this._render();
    } else if (kind === "settings") {
      const parents = [...form.querySelectorAll("input[name=parents]:checked")].map((c) => c.value);
      const devices = [...form.querySelectorAll("input[name=devices]:checked")].map((c) => c.value);
      await this._call({
        type: "family_chores/update_settings",
        parents,
        notify_devices: devices,
        minutes_per_point: Number(data.minutes_per_point || 5),
        approve_bonus: Number(data.approve_bonus || 0),
      });
    }
  }

  _errorHtml() {
    return this._error ? `<div class="banner up">${esc(this._error)}</div>` : "";
  }

  _topbar(title) {
    return `<div class="topbar"><button class="secondary" data-action="back">Back</button><h1>${esc(title)}</h1><button class="secondary" data-action="home">Home</button></div>`;
  }

  // ------------------------------------------------------------------ child

  _renderChild() {
    const page = this._childPage;
    if (!page) {
      this.shadowRoot.querySelector(".wrap").innerHTML = `${this._topbar("Family Chores")}<div class="card">Loading…${this._errorHtml()}</div>`;
      return;
    }
    if (!page.linked) {
      this.shadowRoot.querySelector(".wrap").innerHTML = `${this._topbar("Family Chores")}<div class="card">No chores linked to this account.</div>`;
      return;
    }
    const buyButtons = (page.buy_packs || [])
      .map((pack) => `<button data-action="buy" data-minutes="${pack.minutes}" ${page.points < pack.price ? "disabled" : ""}>${pack.minutes} min · ${pack.price} pts</button>`)
      .join(" ");
    const chores = page.chores || [];
    const choreHtml = chores.length
      ? chores.map((c) => {
          const isTemplate = c.repeat === "template";
          const donePill = c.status === "waiting"
            ? '<span class="pill waiting">waiting</span>'
            : c.status === "late"
              ? '<span class="pill late">late</span>'
              : "";
          const todayPill = isTemplate && c.approved_today > 0
            ? `<span class="pill ok">Done ${esc(c.approved_today)} today</span>`
            : "";
          const button = c.status === "waiting"
            ? '<button class="secondary" disabled>Waiting</button>'
            : `<button class="done" data-action="done" data-id="${c.id}">${isTemplate ? "I have done this" : "Done"}</button>`;
          return `
        <div class="chore">
          <div class="grow">
            <div class="title">${esc(c.icon ? c.icon + " " : "")}${esc(c.title)} <span class="pill">${esc(c.points)} pts</span>${donePill}${todayPill}</div>
            ${c.note ? `<div class="muted">${esc(c.note)}</div>` : ""}
            <div class="muted">${c.early_text ? esc(c.early_text) : ""}${c.due_at ? ` · due ${esc(new Date(c.due_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }))}` : ""}</div>
          </div>
          ${button}
        </div>`;
        }).join("")
      : `<div class="muted">No chores yet.</div>`;
    const waiting = (page.waiting || []).map((s) => `<div class="item">${esc(s.title)} — waiting for a parent</div>`).join("");
    const history = (page.history || []).slice(0, 30).map((s) => `<div class="item">${esc(s.title)}: <span class="${s.status === "approved" ? "ok" : "late"}">${esc(s.status)}</span>${s.reject_reason ? ` — ${esc(s.reject_reason)}` : ""}${s.bonus_points ? ` (+${esc(s.bonus_points)} bonus)` : ""}</div>`).join("");
    const ledger = (page.ledger || []).slice(0, 30).map((r) => `<div class="item">${r.delta_points > 0 ? "+" : ""}${esc(r.delta_points)} pts <span class="muted">${esc(r.reason)}${r.note ? " — " + esc(r.note) : ""} · ${esc(moneyDate(r.at))}</span></div>`).join("");
    const usage = (page.screen_usage || []).slice(0, 20).map((u) => `<div class="item">${esc(u.minutes)} min used${u.over_minutes ? ` (<span class="late">${esc(u.over_minutes)} over</span>)` : ""} <span class="muted">${esc(u.day)} · ${esc(new Date(u.started_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }))}</span></div>`).join("");
    const credits = (page.screen_credits || []).slice(0, 20).map((c) => `<div class="item">+${esc(c.minutes)} min <span class="muted">${c.points_spent ? `for ${esc(c.points_spent)} pts` : "from a parent"}${c.note ? " — " + esc(c.note) : ""} · ${esc(moneyDate(c.at))}</span></div>`).join("");
    this.shadowRoot.querySelector(".wrap").innerHTML = `
      ${this._topbar(`${page.child.name}’s Chores`)}
      ${this._errorHtml()}
      <div class="card">
        <div class="row">
          <div class="stat"><div class="big">${esc(page.points)}</div><div>points</div></div>
          <div class="stat"><div class="big">${esc(page.minutes_left)}</div><div>minutes left</div></div>
          <div class="stat"><div class="big">${esc(page.used_today)}</div><div>used today</div></div>
          <div class="stat"><div class="big">${esc(page.over_minutes)}</div><div>over</div></div>
        </div>
      </div>
      ${page.time_is_up ? '<div class="banner up">Time is up. A parent can add more minutes.</div>' : ""}
      <div class="card"><h2>Chores</h2>${choreHtml}</div>
      <div class="card"><h2>Screen time</h2>
        <div class="row">${buyButtons}</div>
        <div class="muted">1 point = ${esc(page.minutes_per_point)} minutes</div>
      </div>
      ${waiting ? `<div class="card"><h2>Waiting for a parent</h2>${waiting}</div>` : ""}
      ${history ? `<div class="card"><h2>History</h2>${history}</div>` : ""}
      ${ledger ? `<div class="card"><h2>Point changes</h2>${ledger}</div>` : ""}
      ${usage ? `<div class="card"><h2>Screen used</h2>${usage}</div>` : ""}
      ${credits ? `<div class="card"><h2>Screen time added</h2>${credits}</div>` : ""}
    `;
  }

  // ------------------------------------------------------------------ parent

  _renderParent() {
    const page = this._parentPage;
    if (!page) {
      const body = this._parentOnly
        ? '<div class="card">Parents only.</div>'
        : `<div class="card">Loading…${this._errorHtml()}</div>`;
      this.shadowRoot.querySelector(".wrap").innerHTML = `${this._topbar("Family Chores (Parents)")}${body}`;
      return;
    }
    const tabs = ["waiting", "children", "today", "chores", "history", "adjust", "reports", "settings"];
    const tabLabels = { waiting: "Waiting", children: "Children", today: "Today", chores: "Chores", history: "History", adjust: "Adjust", reports: "Reports", settings: "Settings" };
    const tabsHtml = tabs.map((t) => `<button data-action="tab" data-tab="${t}" class="${this._tab === t ? "active" : ""}">${tabLabels[t]}</button>`).join("");
    let body = "";
    if (this._tab === "waiting") body = this._parentWaiting(page);
    else if (this._tab === "children") body = this._parentChildren(page);
    else if (this._tab === "today") body = this._parentToday(page);
    else if (this._tab === "chores") body = this._parentChores(page);
    else if (this._tab === "history") body = this._parentHistory(page);
    else if (this._tab === "adjust") body = this._parentAdjust(page);
    else if (this._tab === "reports") body = this._parentReports(page);
    else if (this._tab === "settings") body = this._parentSettings(page);
    const inEditor = this._tab === "chores" && Boolean(this._choreEditor);
    this.shadowRoot.querySelector(".wrap").innerHTML = `
      ${this._topbar("Family Chores (Parents)")}
      ${this._errorHtml()}
      ${inEditor ? "" : `<div class="tabs">${tabsHtml}</div>`}
      ${body}
    `;
  }

  _parentWaiting(page) {
    if (!page.waiting.length) return `<div class="card">Nothing waiting for approval.</div>`;
    const bonus = page.approve_bonus;
    const items = page.waiting.map((s) => `
      <div class="item">
        <div><strong>${esc(s.child_name)}</strong> — ${esc(s.title)} <span class="pill">${esc(s.points)} pts</span>${s.early_earned ? `<span class="pill ok">early +${esc(s.early_bonus)}</span>` : ""}</div>
        <div class="muted">${esc(moneyDate(s.created_at))}</div>
        <div class="row" style="margin-top:8px">
          <button data-action="approve" data-id="${s.id}">Approve</button>
          <button data-action="approve" data-id="${s.id}" data-bonus="${bonus}">Approve +${esc(bonus)}</button>
          <button class="danger" data-action="reject" data-id="${s.id}">Reject</button>
        </div>
        <div class="row" style="margin-top:8px">
          <input class="bonus-input" type="number" min="0" placeholder="Custom bonus" aria-label="Custom bonus points">
          <button class="secondary" data-action="approve-custom" data-id="${s.id}">Approve with custom bonus</button>
        </div>
      </div>`).join("");
    return `<div class="card"><h2>Waiting</h2>${items}</div>`;
  }

  _screenPicker(c) {
    const saved = c.screen_entities || [];
    const states = this._hass?.states || {};
    const entries = [];
    const seen = new Set();
    for (const id of saved) {
      seen.add(id);
      const st = states[id];
      entries.push({
        id,
        name: st?.attributes?.friendly_name || id,
        missing: !st,
      });
    }
    const found = Object.keys(states)
      .filter((id) => SCREEN_DOMAINS.some((d) => id.startsWith(d + ".")) && !seen.has(id))
      .map((id) => ({
        id,
        name: states[id]?.attributes?.friendly_name || id,
        missing: false,
      }))
      .sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
    const all = entries.concat(found);
    const search = this._screenSearch[c.id] || "";
    const query = search.trim().toLowerCase();
    const rows = all
      .map((o) => {
        const text = `${o.name} ${o.id}`.toLowerCase();
        const hidden = Boolean(query) && !text.includes(query);
        return `<label class="screen-option ${hidden ? "hidden" : ""}" data-text="${esc(text)}">
          <input type="checkbox" name="screen_entities" value="${esc(o.id)}" ${saved.includes(o.id) ? "checked" : ""}>
          <span>${esc(o.name)} <span class="muted">${esc(o.id)}${o.missing ? " (missing)" : ""}</span></span>
        </label>`;
      })
      .join("");
    return `<div class="field"><label>Screens</label>
      <input type="search" data-screen-search="${esc(c.id)}" placeholder="Search screens…" value="${esc(search)}" aria-label="Search screens for ${esc(c.name)}">
      <div class="screen-picker" data-screen-picker="${esc(c.id)}">${rows || '<span class="muted">No screen entities found.</span>'}</div>
    </div>`;
  }

  _parentChildren(page) {
    const items = page.children.map((c) => `
      <div class="item">
        <div class="row">
          <div class="grow" style="flex:1">
            <strong>${esc(c.name)}</strong>${c.active ? "" : '<span class="pill late">archived</span>'}
            <div class="muted">${esc(c.points)} pts · ${esc(c.minutes_left)} min left · ${esc(c.used_today)} used today · ${esc(c.over_minutes)} over · ${esc(c.pending_count)} waiting</div>
          </div>
          <button class="secondary" data-action="archive-child" data-id="${c.id}" data-active="${c.active ? "1" : "0"}">${c.active ? "Archive" : "Reactivate"}</button>
        </div>
        <form data-form="update-child" style="margin-top:8px">
          <input type="hidden" name="child_id" value="${c.id}">
          <div class="grid">
            <div class="field"><label>Name</label><input name="name" value="${esc(c.name)}"></div>
            <div class="field"><label>Colour</label><input name="colour" value="${esc(c.colour || "#4e79a7")}"></div>
            <div class="field"><label>Icon</label><input name="icon" value="${esc(c.icon || "mdi:account")}"></div>
          </div>
          ${this._screenPicker(c)}
          <button class="secondary" type="submit">Save child</button>
        </form>
      </div>`).join("");
    const userOptions = page.available_users.map((u) => `<option value="${u.id}">${esc(u.name)}</option>`).join("");
    const addForm = page.available_users.length ? `
      <form data-form="add-child" class="card">
        <h2>Add child</h2>
        <div class="grid">
          <div class="field"><label>HA user</label><select name="ha_user_id">${userOptions}</select></div>
          <div class="field"><label>Name</label><input name="name" placeholder="Child name"></div>
          <div class="field"><label>Colour</label><input name="colour" value="#4e79a7"></div>
          <div class="field"><label>Icon</label><input name="icon" value="mdi:account"></div>
        </div>
        <button type="submit">Add child</button>
      </form>` : `<div class="card muted">Every non-admin HA user is linked already.</div>`;
    return `<div class="card"><h2>Children</h2>${items || '<div class="muted">No children yet.</div>'}</div>${addForm}`;
  }

  _parentToday(page) {
    const blocks = page.today.map((child) => {
      const rows = child.chores.map((c) => {
        let text = c.status.replace("_", " ");
        let cls = c.status === "approved" ? "ok" : c.status === "missed" || c.status === "late" ? "late" : c.status === "waiting" ? "waiting" : "";
        if (c.repeat === "template") {
          if (c.status === "waiting") {
            text = "waiting";
            cls = "waiting";
          } else if (c.approved_today > 0) {
            text = `${c.approved_today} approved today`;
            cls = "ok";
          } else {
            text = "to do";
          }
        }
        return `<div class="item">${esc(c.title)} — <span class="${cls}">${esc(text)}</span></div>`;
      }).join("");
      const earlier = (child.earlier_waiting || []).map((s) => `<div class="item">${esc(s.title)} — <span class="waiting">waiting</span> <span class="pill">pressed ${esc(s.day)}</span></div>`).join("");
      return `<div class="card"><h2>${esc(child.name)}</h2>${earlier}${rows || '<div class="muted">Nothing scheduled today.</div>'}</div>`;
    }).join("");
    return blocks || `<div class="card">No children yet.</div>`;
  }

  _parentChores(page) {
    if (this._choreEditor) return this._parentChoreEditor(page);
    const names = Object.fromEntries(page.children.map((c) => [c.id, c.name]));
    const list = page.chores.map((c) => `
      <div class="item">
        <div class="row">
          <div style="flex:1"><strong>${esc(c.title)}</strong> <span class="pill">${esc(c.points)} pts</span> <span class="pill">${esc(names[c.child_id] || "?")}</span>${c.archived ? '<span class="pill late">archived</span>' : c.active ? "" : '<span class="pill late">off</span>'}
            <div class="muted">${esc(c.repeat)}${c.weekdays?.length ? ` (${c.weekdays.map((d) => WEEKDAYS[d]).join(", ")})` : ""}${c.due_time ? ` · due ${esc(c.due_time)}` : ""}${c.due_date ? ` · ${esc(c.due_date)}` : ""}${c.early_bonus ? ` · early +${esc(c.early_bonus)}` : ""}</div>
          </div>
          ${c.archived ? "" : `<button class="secondary" data-action="edit-chore" data-id="${c.id}">Edit</button>
          <button class="secondary" data-action="toggle-chore" data-id="${c.id}" data-active="${c.active ? "1" : "0"}">${c.active ? "Turn off" : "Turn on"}</button>
          <button class="danger" data-action="archive-chore" data-id="${c.id}">Archive</button>`}
        </div>
      </div>`).join("");
    const activeChildren = page.children.filter((c) => c.active);
    const addButton = activeChildren.length
      ? '<button data-action="add-chore">Add chore</button>'
      : '<div class="muted">Add an active child first, then you can add chores.</div>';
    return `<div class="card"><h2>All chores</h2>${list || '<div class="muted">No chores yet.</div>'}
      <div class="row" style="margin-top:12px">${addButton}</div>
    </div>`;
  }

  _parentChoreEditor(page) {
    const editing = this._choreEditor?.chore || null;
    const hideScheduled = editing?.repeat === "template" ? "hidden" : "";
    const activeChildren = page.children.filter((c) => c.active);
    const childChecks = activeChildren.map((c, i) => `<label><input type="checkbox" name="child_ids" value="${esc(c.id)}" ${i === 0 ? "checked" : ""}>${esc(c.name)}</label>`).join("");
    const editChild = editing ? page.children.find((c) => c.id === editing.child_id) : null;
    const weekdays = WEEKDAYS.map((d, i) => `<label><input type="checkbox" name="weekdays" value="${i}" ${editing && (editing.weekdays || []).includes(i) ? "checked" : ""}>${d}</label>`).join("");
    return `
      <form data-form="chore" class="card">
        <h2>${editing ? `Edit chore: ${esc(editing.title)}` : "Add chore"}</h2>
        ${editing
          ? `<div class="field"><label>Child</label><div>${esc(editChild?.name || "?")}</div></div>`
          : `<div class="field"><label>Children (tick one or more)</label><div class="row">${childChecks || '<span class="muted">No active children.</span>'}</div><div class="help">Each ticked child gets their own separate copy of this chore.</div></div>`}
        <div class="grid">
          <div class="field"><label>Name</label><input name="title" required value="${esc(editing?.title || "")}"></div>
          <div class="field"><label>Points</label><input name="points" type="number" min="0" required value="${esc(editing?.points ?? 1)}"></div>
          <div class="field"><label>Repeat</label><select name="repeat" data-change="repeat">
            <option value="one_off" ${(!editing || editing.repeat === "one_off") ? "selected" : ""}>One-off</option>
            <option value="daily" ${editing?.repeat === "daily" ? "selected" : ""}>Every day</option>
            <option value="weekdays" ${editing?.repeat === "weekdays" ? "selected" : ""}>Chosen weekdays</option>
            <option value="template" ${editing?.repeat === "template" ? "selected" : ""}>Template (any time)</option>
          </select></div>
          <div class="field ${hideScheduled}" data-scheduled-only><label>Early bonus</label><input name="early_bonus" type="number" min="0" value="${esc(editing?.early_bonus ?? 0)}"></div>
          <div class="field ${hideScheduled}" data-scheduled-only><label>Due date</label><input name="due_date" type="date" value="${esc(editing?.due_date || "")}"></div>
          <div class="field ${hideScheduled}" data-scheduled-only><label>Due time</label><input name="due_time" type="time" value="${esc(editing?.due_time || "")}"></div>
          <div class="field"><label>Icon</label><input name="icon" value="${esc(editing?.icon || "")}"></div>
          <div class="field"><label>Note</label><input name="note" value="${esc(editing?.note || "")}"></div>
        </div>
        <div class="field ${hideScheduled}" data-scheduled-only><label>Weekdays (for chosen weekdays)</label><div class="row">${weekdays}</div></div>
        <label class="${hideScheduled}" data-scheduled-only><input type="checkbox" name="hide_after_due" ${editing?.hide_after_due ? "checked" : ""}>Hide when late</label>
        <label><input type="checkbox" name="active" ${!editing || editing.active ? "checked" : ""}>Active</label>
        <div class="row" style="margin-top:10px">
          <button type="submit">${editing ? "Save changes" : "Add chore"}</button>
          <button type="button" class="secondary" data-action="cancel-edit-chore">Cancel</button>
        </div>
      </form>`;
  }

  _parentHistory(page) {
    const rows = page.history.map((r) => {
      if (r.type === "ledger") return `<div class="item"><strong>${esc(r.child_name)}</strong>: ${r.delta_points > 0 ? "+" : ""}${esc(r.delta_points)} pts <span class="muted">${esc(r.reason)}${r.note ? " — " + esc(r.note) : ""} · ${esc(moneyDate(r.at))}</span></div>`;
      if (r.type === "credit") return `<div class="item"><strong>${esc(r.child_name)}</strong>: +${esc(r.minutes)} screen min${r.points_spent ? ` for ${esc(r.points_spent)} pts` : " (manual)"} <span class="muted">${r.note ? esc(r.note) + " · " : ""}${esc(moneyDate(r.at))}</span></div>`;
      return `<div class="item"><strong>${esc(r.child_name)}</strong>: ${esc(r.minutes)} min screen${r.over_minutes ? ` (${esc(r.over_minutes)} over)` : ""} <span class="muted">${esc(r.day)} · ${esc(moneyDate(r.started_at))}</span></div>`;
    }).join("");
    return `<div class="card"><h2>History</h2>${rows || '<div class="muted">No history yet.</div>'}</div>`;
  }

  _parentAdjust(page) {
    const options = page.children.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
    return `<form data-form="adjust" class="card">
      <h2>Adjust</h2>
      <div class="grid">
        <div class="field"><label>Child</label><select name="child_id">${options}</select></div>
        <div class="field"><label>Points change (minus takes only what exists)</label><input name="points_delta" type="number" value="0"></div>
        <div class="field"><label>Minutes change</label><input name="minutes_delta" type="number" value="0"></div>
        <div class="field"><label>Reason</label><input name="reason" placeholder="e.g. helped with bins"></div>
      </div>
      <button type="submit">Apply</button>
    </form>`;
  }

  _parentReports(page) {
    const options = page.children.map((c) => `<option value="${c.id}" ${this._selectedChild === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("");
    let report = "";
    if (this._report) {
      const r = this._report;
      const s = r.summary;
      const summary = `<div class="row"><div class="stat"><div class="big">${esc(s.chores_approved)}</div><div>approved</div></div><div class="stat"><div class="big">${esc(s.chores_missed)}</div><div>missed</div></div><div class="stat"><div class="big">${esc(s.points_earned)}</div><div>points earned</div></div><div class="stat"><div class="big">${esc(s.points_spent)}</div><div>points spent</div></div><div class="stat"><div class="big">${esc(s.minutes_used)}</div><div>min used</div></div><div class="stat"><div class="big">${esc(s.over_minutes)}</div><div>over</div></div></div><div class="muted">Balance ${esc(s.points_balance)} · bought ${esc(s.minutes_bought)} min</div>`;
      const days = r.day_by_day.map((d) => `<tr><td>${esc(d.date)}</td><td>${esc(d.chores_approved)}</td><td>${esc(d.points)}</td><td>${esc(d.screen_minutes)}</td></tr>`).join("");
      const byChore = r.by_chore.map((c) => `<tr><td>${esc(c.title)}</td><td>${esc(c.approved)}</td><td>${esc(c.missed)}</td><td>${esc(c.points_paid)}</td></tr>`).join("");
      report = `<div class="card">${summary}</div>
        <div class="card"><h2>Day by day</h2><table><tr><th>Day</th><th>Approved</th><th>Points</th><th>Screen min</th></tr>${days}</table></div>
        <div class="card"><h2>By chore</h2><table><tr><th>Chore</th><th>Approved</th><th>Missed</th><th>Points</th></tr>${byChore}</table></div>`;
    }
    return `<form data-form="report" class="card">
      <h2>Reports</h2>
      <div class="grid">
        <div class="field"><label>Child</label><select name="child_id">${options}</select></div>
        <div class="field"><label>Range</label><select name="range"><option value="this_week">This week</option><option value="last_week">Last week</option><option value="this_month">This month</option><option value="custom">Two dates</option></select></div>
        <div class="field"><label>Start</label><input name="start" type="date"></div>
        <div class="field"><label>End</label><input name="end" type="date"></div>
      </div>
      <button type="submit">Show report</button>
    </form>${report}`;
  }

  _parentSettings(page) {
    const s = page.settings;
    const parentUsers = s.parent_users || s.admin_users || [];
    const parents = parentUsers.map((u) => `<label><input type="checkbox" name="parents" value="${u.id}" ${s.parents.includes(u.id) ? "checked" : ""}>${esc(u.name)}</label>`).join("");
    const devices = s.notify_devices_available.map((d) => `<label><input type="checkbox" name="devices" value="${esc(d)}" ${s.notify_devices.includes(d) ? "checked" : ""}>${esc(d)}</label>`).join("");
    return `<form data-form="settings" class="card">
      <h2>Settings</h2>
      <div class="field"><label>Parents</label><div class="row">${parents || '<span class="muted">No HA users found.</span>'}</div>
        <div class="help">Users who can approve chores and open this page.</div>
      </div>
      <div class="field"><label>Notify devices</label><div class="row">${devices || '<span class="muted">No mobile_app notify devices found.</span>'}</div>
        <div class="help">When a child presses Done, or a child runs out of screen time, Home Assistant sends a notification to each ticked phone or tablet through the Home Assistant app. Tick every device a parent uses. Each alert goes once to each ticked device.</div>
      </div>
      <div class="grid">
        <div class="field"><label>Minutes per point (default 5)</label><input name="minutes_per_point" type="number" min="1" value="${esc(s.minutes_per_point)}">
          <div class="help">How many screen minutes one point buys.</div>
        </div>
        <div class="field"><label>Approve bonus (default 2)</label><input name="approve_bonus" type="number" min="0" value="${esc(s.approve_bonus)}">
          <div class="help">Extra points on the quick-approve button.</div>
        </div>
      </div>
      <button type="submit">Save settings</button>
    </form>`;
  }
}

class FamilyChoresChildPanel extends FamilyChoresBase {
  constructor() { super("child"); }
}
class FamilyChoresParentPanel extends FamilyChoresBase {
  constructor() { super("parent"); }
}

customElements.define("family-chores-child-panel", FamilyChoresChildPanel);
customElements.define("family-chores-parent-panel", FamilyChoresParentPanel);
