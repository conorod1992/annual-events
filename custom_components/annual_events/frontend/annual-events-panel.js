import { displayFor, checked, html, icon, option, categoriesToIcons } from "./display.js";
import { EventEditor, showDetails } from "./editor.js";
import { ManageDialog, batchOptions } from "./manage.js";
import { styles } from "./styles.js";

const PAGE_SIZE = 50;
const filterDefaults = () => ({
  search: "",
  category: "",
  enabled: "",
  important: false,
  sort: "next_occurrence",
  direction: "asc",
});

class AnnualEventsPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.$ = (id) => this.shadowRoot.getElementById(id);
    this.filters = filterDefaults();
    this.offset = 0;
    this.generation = 0;
    this.subscription = 0;
    this.toggles = new Set();
    this.selection = new Set();
    this.expanded = new Set();
    this.rows = [];
    this.settings = { options: {}, categories: [] };
    this.visibility = () => {
      if (!document.hidden) this.refresh();
    };
    this.ready = () => {
      this.offline = false;
      if (this.subscriptionFailed) this.connect();
      else this.refresh();
    };
    this.disconnected = () => {
      this.offline = true;
      this.generation++;
      this.$("results").removeAttribute("aria-busy");
      this.showStatus();
    };
  }

  set hass(value) {
    const changed = this._hass?.connection !== value.connection;
    const localeChanged =
      this._hass?.language !== value.language ||
      this._hass?.locale?.date_format !== value.locale?.date_format ||
      this._hass?.locale?.language !== value.locale?.language;
    const userChanged =
      this._hass?.user &&
      (this._hass.user.id !== value.user?.id || this._hass.user.is_admin !== value.user?.is_admin);
    this._hass = value;
    if (userChanged) {
      this.dialog?.close();
      this.disconnect();
      this.mounted = false;
      this.filters = filterDefaults();
      this.selection.clear();
      this.settings = { options: {}, categories: [] };
      this.summary = null;
      this.selecting = false;
      this.notice = this.issue = "";
      this.rows = [];
      this.offset = 0;
    }
    if (!this.isConnected) return;
    if (localeChanged && this.dialog) this.pendingLocale = true;
    if (!this.mounted || (localeChanged && !this.dialog)) this.mount();
    this.updateShell();
    if (changed || !this.connection) this.connect();
    else if (localeChanged && !this.dialog) this.refresh();
  }
  get hass() {
    return this._hass;
  }
  set narrow(value) {
    this._narrow = value;
    this.updateShell();
  }
  get narrow() {
    return this._narrow;
  }
  get writable() {
    return this.settings.is_admin && !this.settings.incomplete;
  }
  get writing() {
    return this.saving || this.toggles.size > 0;
  }

  connectedCallback() {
    if (!this.hass) return;
    if (!this.mounted) this.mount();
    this.updateShell();
    this.connect();
  }

  updateShell() {
    if (!this.mounted || !this.hass) return;
    const menu = this.$("menu");
    menu.hass = this.hass;
    menu.narrow = this.narrow;
    this.style.setProperty("--scheme", this.hass.themes?.darkMode ? "dark" : "light");
    this.style.setProperty("--danger-ink", this.hass.themes?.darkMode ? "#ffaaa4" : "#b12017");
  }

  disconnect() {
    this.subscription++;
    this.generation++;
    this.openRequest = null;
    clearTimeout(this.timer);
    clearTimeout(this.changeTimer);
    this.unsubscribe?.();
    this.unsubscribe = null;
    this.connection?.removeEventListener?.("ready", this.ready);
    this.connection?.removeEventListener?.("disconnected", this.disconnected);
    document.removeEventListener("visibilitychange", this.visibility);
    this.connection = null;
    this.resizeObserver?.disconnect();
  }

  disconnectedCallback() {
    this.disconnect();
    this.dialog?.close();
  }

  connect() {
    this.disconnect();
    this.subscriptionFailed = false;
    this.resizeObserver ??= new ResizeObserver(([entry]) => {
      const compact = entry.contentRect.width < 520;
      if (compact === this.compact) return;
      this.compact = compact;
      if (this.summary && this.isConnected) this.renderOverview();
    });
    this.resizeObserver.observe(this);
    const id = this.subscription;
    const connection = (this.connection = this.hass.connection);
    this.offline = connection.connected === false;
    connection.addEventListener?.("ready", this.ready);
    connection.addEventListener?.("disconnected", this.disconnected);
    document.addEventListener("visibilitychange", this.visibility);
    if (connection.subscribeMessage) {
      connection
        .subscribeMessage(
          () => {
            if (id !== this.subscription || this.writing) return;
            clearTimeout(this.changeTimer);
            this.changeTimer = setTimeout(() => this.refresh(), 75);
          },
          { type: "annual_events/subscribe" }
        )
        .then((stop) => {
          if (id !== this.subscription) stop();
          else this.unsubscribe = stop;
        })
        .catch(() => {
          if (id === this.subscription) {
            this.subscriptionFailed = true;
            this.showStatus();
          }
        });
    }
    this.refresh();
  }

  async call(message) {
    if (!this.connection || this.offline) throw new Error(this.display.t("offline"));
    const request = this.connection.sendMessagePromise(message);
    let timer;
    try {
      return await Promise.race([
        request,
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error(this.display.t("timed"))), 15000);
        }),
      ]);
    } finally {
      clearTimeout(timer);
    }
  }

  triggerTime() {
    return (this.settings.options.trigger_time || "09:00:00").replace(/^(\d\d:\d\d):00$/, "$1");
  }

  listRequest() {
    const f = this.filters;
    const request = {
      type: "annual_events/list",
      limit: PAGE_SIZE,
      offset: this.offset,
      sort: f.sort,
      direction: f.direction,
    };
    if (f.search.trim()) request.search = f.search.trim();
    if (f.category) request.category = f.category;
    if (f.enabled) request.enabled = f.enabled === "true";
    if (f.important) request.important = true;
    return request;
  }

  async refresh(attempt = 0) {
    if (this.writing || !this.isConnected) return;
    if (this.offline) {
      this.showStatus();
      return;
    }
    clearTimeout(this.timer);
    clearTimeout(this.changeTimer);
    const generation = ++this.generation;
    this.$("results").setAttribute("aria-busy", "true");
    try {
      const [settings, summary, list] = await Promise.all([
        this.call({ type: "annual_events/settings" }),
        this.call({ type: "annual_events/overview" }),
        this.call(this.listRequest()),
      ]);
      if (generation !== this.generation) return;
      if (
        settings.revision !== list.revision ||
        summary.revision !== list.revision ||
        summary.local_date !== list.local_date
      ) {
        if (attempt < 2) return this.refresh(attempt + 1);
        throw new Error(this.display.t("changed"));
      }
      if (this.offset && this.offset >= list.pagination.total) {
        this.offset = Math.max(0, Math.floor((list.pagination.total - 1) / PAGE_SIZE) * PAGE_SIZE);
        return this.refresh();
      }
      if (this.selection.size && settings.revision !== this.settings.revision) {
        this.selection.clear();
        this.issue = this.display.t("changed");
      }
      this.settings = settings;
      this.summary = summary;
      this.rows = list.events;
      this.pagination = list.pagination;
      this.stale = false;
      this.renderResults();
      this.showStatus();
    } catch (error) {
      if (generation !== this.generation) return;
      this.stale = true;
      this.showStatus(error.message);
    } finally {
      if (generation === this.generation) this.$("results").removeAttribute("aria-busy");
    }
  }

  showStatus(reason = "") {
    const t = this.display.t;
    const problem = this.offline
      ? t("offline")
      : this.stale
        ? t("stale")
        : this.subscriptionFailed
          ? t("updatesFailed")
          : "";
    const text = [this.notice, problem, reason === problem ? "" : reason, this.issue]
      .filter(Boolean)
      .join(" ");
    const status = this.$("status");
    status.classList.toggle("warning", Boolean(problem || this.issue));
    status.setAttribute("role", problem || this.issue ? "alert" : "status");
    status.innerHTML = text
      ? `<span class="grow">${html(text)}</span>
      ${
        problem
          ? `<button id="retry">${t("retry")}</button>`
          : `<button class="icon-button" id="dismiss" aria-label="${t("dismiss")}">${icon("mdi:close")}</button>`
      }`
      : "";
    if (this.$("retry"))
      this.$("retry").onclick = () => {
        if (this.connection?.connected !== false) this.ready();
        else this.showStatus();
      };
    if (this.$("dismiss"))
      this.$("dismiss").onclick = () => {
        this.notice = this.issue = "";
        this.showStatus();
      };
    this.updateLocks();
  }

  updateLocks() {
    const blocked = this.offline || this.stale || this.saving;
    for (const button of this.shadowRoot.querySelectorAll(
      "main [data-open], #add,#manage,#bulk-apply,#select"
    )) {
      button.disabled = Boolean(
        blocked ||
        this.toggles.size ||
        this.openRequest ||
        (button.id === "bulk-apply" && !this.selection.size)
      );
    }
    for (const input of this.shadowRoot.querySelectorAll("main [data-toggle]")) {
      input.disabled = Boolean(blocked || this.toggles.has(input.closest(".event").dataset.id));
    }
  }

  async showEvent(id, source) {
    if (this.dialog || this.openRequest || this.writing || this.offline || this.stale) return;
    if (!id) {
      if (this.writable) new EventEditor(this);
      return;
    }
    const token = (this.openRequest = { focus: this.focusTarget(id, source) });
    this.updateLocks();
    try {
      const event = await this.call({ type: "annual_events/get", event_id: id });
      if (this.openRequest !== token) return;
      if (this.writable) new EventEditor(this, event);
      else showDetails(this, event);
    } catch (error) {
      if (this.openRequest === token) {
        this.issue = error.message || this.display.t("failed");
        this.showStatus();
        this.refresh();
      }
    } finally {
      if (this.openRequest === token) {
        this.openRequest = null;
        this.updateLocks();
      }
    }
  }

  async mutate(message, successKey, dialog = null) {
    if (!this.writable || this.writing || this.offline || (this.stale && !dialog)) {
      dialog?.error(this.display.t(this.offline ? "offline" : "stale"));
      return;
    }
    const t = this.display.t;
    this.generation++;
    this.saving = true;
    this.notice = this.issue = "";
    this.updateLocks();
    dialog?.setBusy(true);
    let result;
    try {
      // A timeout on a read is safe to retry. Wait for a definitive mutation response.
      result = await this.connection.sendMessagePromise(message);
    } catch (error) {
      if (dialog && this.dialog === dialog) {
        await dialog.failed(error);
        dialog.setBusy(false);
        dialog.focusConflict?.();
      } else {
        this.issue = error.code === "conflict" ? t("changed") : error.message || t("failed");
      }
      this.saving = false;
      this.updateLocks();
      this.showStatus();
      this.refresh();
      return;
    }
    this.notice = t(successKey);
    if (result?.history_cleared === false) this.issue = t("erasePartial");
    this.selection.clear();
    this.selecting = false;
    this.saving = false;
    if (dialog && this.dialog === dialog) {
      this.updateLocks();
      this.returnAfterRefresh = dialog.focus;
      dialog.close();
    }
    if (!this.isConnected) return;
    this.showStatus();
    await this.refresh();
  }

  async toggle(input) {
    const id = input.closest(".event").dataset.id;
    const event = this.rows.find((row) => row.id === id);
    if (!event || !this.writable || this.toggles.has(id) || this.saving) return;
    if (!this.toggles.size) this.issue = this.notice = "";
    this.returnAfterRefresh = { eventId: id, selector: `[data-toggle="${input.dataset.toggle}"]` };
    this.toggles.add(id);
    this.generation++;
    this.updateLocks();
    try {
      await this.connection.sendMessagePromise({
        type: "annual_events/update",
        event_id: id,
        expected_updated_at: event.updated_at,
        [input.dataset.toggle]: input.checked,
      });
      this.notice = this.display.t("saved");
    } catch (error) {
      input.checked = event[input.dataset.toggle];
      this.issue =
        error.code === "conflict"
          ? this.display.t("changed")
          : error.message || this.display.t("failed");
    } finally {
      this.toggles.delete(id);
      if (!this.toggles.size && this.isConnected) {
        this.showStatus();
        this.refresh();
      }
    }
  }

  focusTarget(eventId, active = this.shadowRoot.activeElement) {
    const row = active?.closest(".event");
    if (eventId || row)
      return {
        eventId: eventId || row.dataset.id,
        index: this.rows.findIndex((event) => event.id === (eventId || row.dataset.id)),
        overview: active?.classList.contains("overview-row"),
        selector: active?.dataset.select
          ? "[data-select]"
          : active?.dataset.toggle
            ? `[data-toggle="${active.dataset.toggle}"]`
            : active?.classList.contains("name-button")
              ? ".name-button"
              : ".edit",
      };
    return { element: active };
  }

  restoreFocus(target) {
    if (!target || !this.isConnected || this.dialog) return;
    let element = target.element;
    if (target.eventId) {
      const row =
        [...this.shadowRoot.querySelectorAll(".event")].find(
          (node) => node.dataset.id === target.eventId
        ) || this.shadowRoot.querySelectorAll(".event")[Math.min(target.index, this.rows.length - 1)];
      const overview =
        target.overview &&
        [...this.shadowRoot.querySelectorAll(".overview-row")].find(
          (node) => node.dataset.open === target.eventId
        );
      element = overview || row?.querySelector(target.selector) || row?.querySelector(".name-button");
    }
    const fallback = this.writable ? this.$("add") : this.$("search");
    (element?.isConnected && !element.disabled ? element : fallback)?.focus({ preventScroll: true });
  }

  mount() {
    this.pendingLocale = false;
    this.display = displayFor(this.hass);
    const { t } = this.display;
    this.lang = this.display.language;
    this.categoryOptions = null;
    this.shadowRoot.innerHTML = `
      <style>${styles}</style>
      <header class="toolbar">
        <ha-menu-button id="menu"></ha-menu-button><h1 class="grow">${t("title")}</h1>
        <button id="refresh" class="icon-button" title="${t("refresh")}" aria-label="${t("refresh")}">${icon("mdi:refresh")}</button>
        <button id="manage" hidden aria-label="${t("tools")}" title="${t("tools")}">${icon("mdi:tune-variant")}<span class="caption">${t("tools")}</span></button>
        <button id="add" class="primary" hidden aria-label="${t("add")}" title="${t("add")}">${icon("mdi:plus")}<span class="caption">${t("add")}</span></button>
      </header>
      <main>
        <div id="status" class="notice" role="status"></div>
        <div id="integrity" class="notice warning" role="alert"></div>
        <section id="global" hidden aria-labelledby="overview-title">
          <div class="section-heading">
            <h2 id="overview-title">${t("overview")}</h2><span id="local-date" class="muted"></span>
          </div>
          <div class="overview" id="overview"></div>
        </section>
        <div class="section-heading" style="margin-bottom:10px">
          <h2>${t("collection")}</h2>
          <span id="readonly" class="badge" hidden>${t("readonly")}</span>
          <button type="button" class="link" id="select" hidden>${t("select")}</button>
        </div>
        <section class="list-box">
          <div class="search-line">
            <div class="search-field">${icon("mdi:magnify")}<input type="search" id="search" autocomplete="off" placeholder="${t("shortSearch")}" aria-label="${t("searchShared")}" value="${html(this.filters.search)}"></div>
            <button type="button" id="filters" aria-expanded="false" aria-controls="filter-fields" aria-label="${t("filters")}">${icon("mdi:filter-variant")}<span class="caption">${t("filters")}</span></button>
          </div>
          <div id="filter-fields" class="filters filter-grid" hidden>
            <label>${t("category")}<select id="category">${option("", t("any"))}</select></label>
            <label id="enabled-filter">${t("status")}<select id="enabled">${option("", t("any"))}${option("true", t("enabled"))}${option("false", t("disabled"))}</select></label>
            <label>${t("sort")}<select id="sort">${option("next_occurrence", t("nextDate"))}${option("name", t("name"))}${option("relevance", t("relevance"))}</select></label>
            <label>${t("order")}<select id="direction">${option("asc", t("ascending"))}${option("desc", t("descending"))}</select></label>
            <label class="check"><input type="checkbox" id="important">${t("importantOnly")}</label>
          </div>
          <div class="counts"><span role="status" class="grow" id="count">${t("loading")}</span><button hidden id="clear" class="flat">${t("clear")}</button></div>
          <div class="bulk-bar flex" id="bulk-bar" hidden>
            <label class="check"><input id="select-page" type="checkbox">${t("selectPage")}</label>
            <b id="selected"></b>
            <select id="bulk-choice" aria-label="${t("edit")}">${Object.keys(batchOptions)
              .map((key) => option(key, t(key)))
              .join("")}</select>
            <button class="primary" id="bulk-apply">${t("update")}</button>
            <p class="hint" id="bulk-hint" hidden>${t("assistHint")}</p>
          </div>
          <div id="results"></div>
          <nav class="pager" id="pager" hidden>
            <button id="previous">${t("previous")}</button><span id="page" class="meta"></span><button id="next">${t("nextPage")}</button>
          </nav>
        </section>
      </main>`;

    this.mounted = true;
    this.$("refresh").onclick = () => this.refresh();
    this.$("add").onclick = () => this.showEvent();
    this.$("manage").onclick = () => {
      if (!this.dialog && this.writable) new ManageDialog(this);
    };
    this.$("filters").onclick = () => {
      const fields = this.$("filter-fields");
      fields.hidden = !fields.hidden;
      this.$("filters").setAttribute("aria-expanded", String(!fields.hidden));
    };
    this.$("search").oninput = (e) => {
      const active = Boolean(this.filters.search.trim());
      this.filters.search = e.target.value;
      if (active !== Boolean(this.filters.search.trim()) && !this.customSort) {
        this.filters.sort = active ? "next_occurrence" : "relevance";
        this.$("sort").value = this.filters.sort;
      }
      this.filtersChanged(225);
    };
    for (const key of ["enabled", "direction", "category", "important", "sort"]) {
      const el = this.$(key);
      if (key === "important") el.checked = this.filters.important;
      else el.value = this.filters[key];
      el.onchange = () => {
        if (key === "sort") this.customSort = true;
        this.filters[key] = el.type === "checkbox" ? el.checked : el.value;
        this.filtersChanged();
      };
    }
    this.$("clear").onclick = () => this.clearFilters();
    this.$("previous").onclick = () => this.goToPage(-1);
    this.$("next").onclick = () => this.goToPage(1);
    this.$("select").onclick = () => {
      this.selecting = !this.selecting;
      this.selection.clear();
      this.renderResults();
    };
    this.$("select-page").onchange = (e) => {
      for (const row of this.rows) {
        if (e.target.checked) this.selection.add(row.id);
        else this.selection.delete(row.id);
      }
      this.renderResults();
    };
    this.$("bulk-choice").onchange = (e) => {
      this.$("bulk-hint").hidden = e.target.value !== "share_with_assist";
    };
    this.$("bulk-apply").onclick = () => {
      const key = this.$("bulk-choice").value;
      if (
        this.selection.size &&
        window.confirm(t("bulkConfirm", { change: t(key), n: this.selection.size }))
      ) {
        this.mutate(
          {
            type: "annual_events/bulk",
            event_ids: [...this.selection],
            changes: batchOptions[key],
            revision: this.settings.revision,
          },
          "saved"
        );
      }
    };
    this.$("results").onchange = (e) => {
      const input = e.target;
      if (input.dataset.toggle) this.toggle(input);
      if (input.dataset.select) {
        if (input.checked) this.selection.add(input.dataset.select);
        else this.selection.delete(input.dataset.select);
        this.renderSelection();
      }
    };
    this.shadowRoot.querySelector("main").onclick = (e) => {
      const button = e.target.closest("button");
      if (!button) return;
      if (button.dataset.open) this.showEvent(button.dataset.open, button);
      if (button.id === "first") this.showEvent();
      if (button.id === "empty-clear") this.clearFilters();
      const group = button.dataset.more;
      if (group) {
        if (this.expanded.has(group)) this.expanded.delete(group);
        else this.expanded.add(group);
        this.renderOverview();
        this.shadowRoot.querySelector(`[data-more="${group}"]`)?.focus();
      }
    };
  }

  filtersChanged(delay = 0) {
    this.generation++;
    this.offset = 0;
    this.selection.clear();
    clearTimeout(this.timer);
    if (delay) this.timer = setTimeout(() => this.refresh(), delay);
    else this.refresh();
  }

  clearFilters() {
    this.filters = filterDefaults();
    this.customSort = false;
    for (const [key, val] of Object.entries(this.filters)) {
      if (key === "important") this.$(key).checked = false;
      else this.$(key).value = val;
    }
    this.filtersChanged();
    this.$("search").focus();
  }

  async goToPage(delta) {
    this.offset = Math.max(0, this.offset + delta * PAGE_SIZE);
    await this.refresh();
    if (this.dialog || this.stale) return;
    const first = this.shadowRoot.querySelector(".event .name-button");
    first?.focus({ preventScroll: true });
    first?.scrollIntoView({ block: "center" });
  }

  renderSelection() {
    this.$("select").textContent = this.display.t(this.selecting ? "cancel" : "select");
    this.$("bulk-bar").hidden = !this.writable || !this.selecting;
    this.$("selected").textContent = this.display.t("selected", { n: this.selection.size });
    const selected = this.rows.filter((row) => this.selection.has(row.id)).length;
    this.$("select-page").indeterminate = selected > 0 && selected < this.rows.length;
    this.$("select-page").checked = selected > 0 && selected === this.rows.length;
    this.updateLocks();
  }

  renderOverview() {
    const { t, format, number, count } = this.display;
    const year = this.summary.local_date.slice(0, 4);
    const initial = this.compact ? 1 : 2;
    this.$("global").hidden = !this.settings.event_count;
    this.$("local-date").textContent = format(this.summary.local_date);
    this.$("overview").innerHTML = ["today", "upcoming"]
      .map((key) => {
        const group = this.summary[key];
        const expanded = this.expanded.has(key);
        const heading =
          key === "today" ? t("today") : t("next", { n: this.settings.options.upcoming_days });
        const items = group.occurrences.slice(0, expanded ? 8 : initial).map((item) => {
          const date = format(item.occurrence_date, !item.occurrence_date.startsWith(year));
          return `<button class="overview-row" data-open="${html(item.event_id)}">
          <span>${html(item.name)}</span><span class="meta">${html(key === "today" ? number(item) : date)}</span>
        </button>`;
        });
        return `<article class="overview-card">
        <h3>${heading} <span class="badge">${count(group.total)}</span></h3>
        ${items.join("") || `<p class="nothing">${t("nothing")}</p>`}
        ${group.count > initial ? `<button data-more="${key}" class="link more" aria-expanded="${expanded}">${expanded ? t("fewer") : t("more", { n: group.count - initial })}</button>` : ""}
        ${group.has_more && expanded ? `<p class="meta">${t("range", { start: 1, end: 8, total: count(group.total) })}</p>` : ""}
      </article>`;
      })
      .join("");
  }

  row(event) {
    const { t, format, category, countdown, number } = this.display;
    const name = html(event.name),
      id = html(event.id);
    const date = format(
      event.next_occurrence,
      event.next_occurrence.slice(0, 4) !== this.summary.local_date.slice(0, 4)
    );
    const sub = [
      category(event.category),
      !event.enabled ? t("disabled") : "",
      event.proactive_mode === "off"
        ? t("noReminders")
        : event.proactive_mode === "custom"
          ? t("customTime")
          : "",
    ].filter(Boolean);
    const eventIcon =
      event.icon ||
      (Object.hasOwn(categoriesToIcons, event.category)
        ? categoriesToIcons[event.category]
        : "mdi:calendar-outline");
    const toggle = (key, label) =>
      `<label class="check"><input type="checkbox" data-toggle="${key}" aria-label="${label} · ${name}" ${checked(event[key])}>${label}</label>`;
    return `<article class="event ${event.enabled ? "" : "is-disabled"} ${this.writable ? "" : "summary-only"}" data-id="${id}">
      <div class="event-main">
        ${this.selecting && this.writable ? `<label class="check"><input type="checkbox" aria-label="${html(t("selectEvent", { name: event.name }))}" data-select="${id}" ${checked(this.selection.has(event.id))}></label>` : ""}
        <button class="name-button" data-open="${id}">
          <span class="event-icon ${event.category === "birthday" ? "birthday" : event.category === "anniversary" ? "anniversary" : ""}">${icon(eventIcon)}</span>
          <span><span class="name">${event.important ? `<span class="star" role="img" aria-label="${t("important")}">★</span>` : ""}${name}</span>
          <span class="meta">${html(sub.join(" · "))}</span></span>
        </button>
      </div>
      <div class="datebox"><span class="date">${html(date)}</span>
        <span class="meta">${html([countdown(event.days_until), number(event)].filter(Boolean).join(" · "))}</span>
      </div>
      <div class="row-actions">
        ${this.writable ? `<div class="switches">${toggle("enabled", t("enabled"))}${toggle("expose_entity", t("entity"))}</div>` : ""}
        <button data-open="${id}" class="edit icon-button" title="${t(this.writable ? "edit" : "detail")}" aria-label="${t(this.writable ? "edit" : "detail")} · ${name}">${icon(this.writable ? "mdi:pencil-outline" : "mdi:information-outline")}</button>
      </div>
    </article>`;
  }

  renderResults() {
    const { t, category, count } = this.display;
    const { settings, pagination } = this;
    const active = this.shadowRoot.activeElement;
    const focus = active?.closest(".event,.overview-row")
      ? this.focusTarget(active.dataset.open)
      : active
        ? null
        : this.returnAfterRefresh;
    this.returnAfterRefresh = null;
    this.$("add").hidden = this.$("manage").hidden = !this.writable;
    this.$("select").hidden = !this.writable || !settings.event_count;
    this.$("readonly").hidden = this.writable;
    this.$("enabled-filter").hidden = !settings.is_admin;
    this.$("integrity").textContent = settings.incomplete
      ? t("corrupt")
      : settings.reminders?.retry_pending
        ? t("retryPending")
        : "";
    const searchLabel = t(settings.is_admin ? "search" : "searchShared");
    this.$("search").title = searchLabel;
    this.$("search").setAttribute("aria-label", searchLabel);
    const labels = new Set(settings.categories);
    if (this.filters.category) labels.add(this.filters.category);
    const options =
      option("", t("any")) +
      [...labels].map((value) => option(value, category(value), this.filters.category)).join("");
    if (options !== this.categoryOptions || !this.$("category").options.length) {
      this.$("category").innerHTML = options;
      this.categoryOptions = options;
    }
    const { search, category: filter, important, enabled } = this.filters;
    const filtered = Boolean(search.trim() || filter || important || enabled);
    this.$("clear").hidden = !filtered || !pagination.total;
    this.$("count").textContent = pagination.total
      ? t("range", {
          start: count(pagination.offset + 1),
          end: count(pagination.offset + this.rows.length),
          total: count(pagination.total),
        })
      : "";
    this.renderOverview();
    const first = !settings.event_count && this.writable;
    const emptyMessage = first ? t("welcome") : filtered ? t("noResults") : t("empty");
    this.$("results").innerHTML = this.rows.length
      ? this.rows.map((item) => this.row(item)).join("")
      : `
      <div class="empty">${icon("mdi:calendar-heart")}
        <h3>${emptyMessage}</h3>
        ${first ? `<p>${t("intro")}</p><button class="primary" id="first">${t("add")}</button>` : filtered ? `<button class="link" id="empty-clear">${t("clear")}</button>` : ""}
      </div>`;
    this.$("pager").hidden = pagination.total <= PAGE_SIZE;
    this.$("page").textContent = this.$("count").textContent;
    this.$("next").disabled = !pagination.has_more;
    this.$("previous").disabled = !pagination.offset;
    this.renderSelection();
    this.restoreFocus(focus);
  }
}

if (!customElements.get("annual-events-panel"))
  customElements.define("annual-events-panel", AnnualEventsPanel);
