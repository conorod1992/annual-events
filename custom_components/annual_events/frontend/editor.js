import { checked, html, icon, isSame, option, categories } from "./display.js";

// A dialog owns its draft and lifecycle. Refreshing a result page never remounts it.
export class PanelDialog {
  constructor(panel, title, body, buttons = "", eventId = null) {
    this.panel = panel;
    this.display = panel.display;
    this.t = this.display.t;
    const t = this.t;
    this.focus = panel.openRequest?.focus || panel.focusTarget(eventId);
    this.element = document.createElement("dialog");
    this.element.id = "modal";
    this.element.className = "modal";
    this.element.setAttribute("aria-labelledby", "dialog-title");
    this.element.innerHTML = `
      <form novalidate id="event-form">
        <div class="dialog-head">
          <h2 id="dialog-title">${html(title)}</h2>
          <button type="button" class="icon-button" id="close" aria-label="${t("close")}">${icon("mdi:close")}</button>
        </div>
        <div class="dialog-body">
          <fieldset id="dialog-fields">${body}</fieldset>
        </div>
        <div class="dialog-foot">
          <div id="form-error" role="alert"></div>
          <div class="dialog-buttons">
            <button type="button" id="cancel">${buttons ? t("cancel") : t("close")}</button>
            ${buttons}
          </div>
        </div>
      </form>`;
    this.form = this.element.querySelector("form");
    this.$ = (selector) => this.element.querySelector(selector);
    this.field = (name) => this.form.elements.namedItem(name);
    this.element.addEventListener("cancel", (e) => {
      e.preventDefault();
      this.dismiss();
    });
    this.element.addEventListener("click", (e) => {
      if (e.target === this.element && this.outside) this.dismiss();
    });
    this.element.addEventListener("pointerdown", (e) => {
      this.outside = e.target === this.element;
    });
    this.element.addEventListener("keydown", (e) => this.trapTab(e));
    this.$("#cancel").onclick = this.$("#close").onclick = () => this.dismiss();
    this.form.onsubmit = (e) => {
      e.preventDefault();
      if (!this.busy) this.submit?.();
    };
    this.warnBeforeUnload = (e) => {
      if (this.dirty || this.busy) {
        e.preventDefault();
        e.returnValue = true;
      }
    };
  }

  open() {
    this.panel.dialog = this;
    this.panel.shadowRoot.append(this.element);
    this.element.showModal();
    window.addEventListener("beforeunload", this.warnBeforeUnload);
    (this.$("[autofocus]") || this.$("#close")).focus();
  }

  trapTab(e) {
    if (e.key !== "Tab") return;
    const controls = [
      ...this.element.querySelectorAll("button,input,textarea,select,summary,a[href],ha-icon-picker"),
    ].filter((el) => !el.matches(":disabled") && el.getClientRects().length);
    const active = this.panel.shadowRoot.activeElement;
    const first = controls[0],
      last = controls.at(-1);
    if (!first || (e.shiftKey && active === first) || (!e.shiftKey && active === last)) {
      e.preventDefault();
      (e.shiftKey ? last : first)?.focus();
    }
  }

  dismiss() {
    if (this.busy || (this.dirty && !window.confirm(this.t("discard")))) return;
    this.close();
  }

  close() {
    window.removeEventListener("beforeunload", this.warnBeforeUnload);
    this.element.close();
    this.element.remove();
    if (this.panel.dialog !== this) return;
    this.panel.dialog = null;
    if (this.panel.pendingLocale && this.panel.isConnected) {
      this.panel.mount();
      this.panel.updateShell();
      this.panel.refresh();
    }
    this.panel.restoreFocus(this.focus);
  }

  setBusy(busy) {
    this.busy = busy;
    this.form.setAttribute("aria-busy", String(busy));
    this.$("#dialog-fields").disabled = busy;
    this.$(".dialog-body").inert = busy;
    for (const element of this.form.querySelectorAll(".dialog-head button,.dialog-foot button")) {
      element.disabled = busy;
    }
    const save = this.$("#save");
    if (save) save.textContent = this.t(busy ? "working" : "save");
    if (busy) this.error("");
  }

  error(message) {
    this.$("#form-error").textContent = message;
  }

  async failed(err) {
    this.error(err.code === "conflict" ? this.t("changed") : err.message || this.t("failed"));
  }

  bindCopy() {
    const button = this.$("#copy");
    if (!button) return;
    button.onclick = async () => {
      const field = this.$("#event-id");
      try {
        await navigator.clipboard.writeText(field.value);
        button.textContent = this.t("copied");
      } catch {
        field.focus();
        field.select();
        this.$("#copy-message").textContent = this.t("manualCopy");
      }
    };
  }
}

function idBox(t, id) {
  return `<div class="id-box group">
    <label>${t("id")}<input id="event-id" readonly value="${html(id)}"></label>
    <div><button id="copy" type="button">${icon("mdi:content-copy")} ${t("copy")}</button>
    <span id="copy-message" role="status"></span></div>
  </div>`;
}

export function showDetails(panel, event) {
  const { t, format, category, number, countdown } = panel.display;
  const dialog = new PanelDialog(
    panel,
    event.name,
    `
    <dl><dt>${t("category")}</dt><dd>${html(category(event.category))}</dd>
      <dt>${t("nextDate")}</dt><dd>${html([format(event.next_occurrence), countdown(event.days_until), number(event)].filter(Boolean).join(" · "))}</dd>
      <dt>${t("important")}</dt><dd>${t(event.important ? "yes" : "no")}</dd>
    </dl>${idBox(t, event.id)}`,
    "",
    event.id
  );
  dialog.bindCopy();
  dialog.open();
}

const check = (name, value, label) =>
  `<label class="check"><input type="checkbox" name="${name}" ${checked(value)}>${label}</label>`;
const errorFor = (field) => `<span class="field-error" id="error-${field}"></span>`;

function editorFields(panel, event) {
  const { t, months, category } = panel.display;
  const categoriesList = panel.settings.categories
    .map((value) => option(category(value), category(value)))
    .join("");
  return `
    <section class="group">
      <label>${t("name")} *<input name="name" required autofocus autocomplete="off" value="${html(event.name)}">${errorFor("name")}</label>
      <div class="date-fields">
        <label>${t("month")} *<select name="month" required>${option("", "—")}${months.map((label, i) => option(i + 1, label, event.month)).join("")}</select>${errorFor("month")}</label>
        <label>${t("day")} *<select name="day" required>${option("", "—")}${Array.from({ length: 31 }, (_, i) => option(i + 1, i + 1, event.day)).join("")}</select>${errorFor("day")}</label>
        <label>${t("year")}<input name="year" type="text" inputmode="numeric" placeholder="${t("optional")}" value="${html(event.year)}">${errorFor("year")}</label>
      </div>
      <label>${t("category")}<input name="category" list="event-categories" autocomplete="off" placeholder="${t("categoryHint")}" value="${event.category ? html(category(event.category)) : ""}">
      ${errorFor("category")}</label>
      <datalist id="event-categories">${categoriesList}</datalist>
      <div class="flex spread">${check("important", event.important, t("important"))}${check("enabled", event.enabled !== false, t("enabled"))}</div>
    </section>
    <section class="group">
      <h3>${t("proactive_mode")}</h3>
      <label><span class="sr-only">${t("proactive_mode")}</span><select name="proactive_mode">
        ${["default", "custom", "off"].map((value) => option(value, t(value === "custom" ? "customTime" : value), event.proactive_mode)).join("")}
      </select></label>
      <div class="group" id="proactive-custom" hidden>
        <label>${t("proactive_advance_days")}<input name="proactive_advance_days" placeholder="30, 7, 1" value="${html(event.proactive_advance_days?.join(", "))}">
        ${errorFor("proactive_advance_days")}<span class="hint">${t("dayHint")}</span></label>
        ${check("proactive_day_of", event.proactive_day_of !== false, t("proactive_day_of"))}
      </div>
      <div class="reminder-info">
        <strong id="reminder-summary"></strong>
        <p id="reminder-help"></p>
        <a href="/config/automation/dashboard" target="_blank" rel="noopener">${t("automation")}</a>
      </div>
    </section>
    <section class="group">
      <h3>${t("sharing")}</h3><span class="hint">${t("shared")}</span>
      <div>${check("expose_entity", event.expose_entity, t("expose_entity"))}
        <div id="year-option">${check("expose_year", event.expose_year, t("expose_year"))}</div>
      </div>
      <div>${check("share_with_assist", event.share_with_assist, t("share_with_assist"))}
        <p class="hint">${t("assistHint")} ${panel.settings.capabilities.llm_read ? "" : t("assistOff")}</p>
      </div>
    </section>
    <section class="group">
      <h3>${t("details")}</h3>
      <div><div id="icon-picker-host"><label>${t("icon")}<input name="icon" placeholder="mdi:calendar-heart" value="${html(event.icon)}"></label></div>${errorFor("icon")}</div>
      <div><b>${t("aliases")}</b><div id="alias-list"></div>
      <button id="alias-add" class="link" type="button">${icon("mdi:plus")} ${t("addAlias")}</button></div>
      <label>${t("notes")}<textarea name="notes" rows="3">${html(event.notes)}</textarea><span class="hint">${t("notesHint")}</span></label>
    </section>
    ${event.id ? idBox(t, event.id) : ""}`;
}

const offsets = (raw) => {
  if (!raw.trim()) return [];
  const tokens = raw.split(",").map((value) => value.trim());
  if (tokens.some((item) => !/^\d+$/.test(item) || Number(item) < 1 || Number(item) > 366)) return null;
  return [...new Set(tokens.map(Number))].sort((a, b) => b - a);
};
const clean = (value) => value.trim().replace(/\s+/gu, " ");
const equalDates = (a, b) => ["day", "month", "year"].every((key) => a[key] === b[key]);

export class EventEditor extends PanelDialog {
  constructor(panel, event = {}) {
    const { t } = panel.display;
    super(
      panel,
      t(event.id ? "edit" : "add"),
      editorFields(panel, event),
      `<button type="submit" class="primary" id="save">${t("save")}</button>`,
      event.id
    );
    this.event = event;
    if (event.id) {
      this.$(".dialog-buttons").insertAdjacentHTML(
        "afterbegin",
        `<button type="button" class="flat danger-link" id="delete">${t("delete")}</button>`
      );
      this.$("#delete").onclick = () => this.remove();
      this.bindCopy();
    }
    for (const alias of event.aliases || []) this.addAlias(alias);
    this.$("#alias-add").onclick = () => {
      this.dirty = true;
      this.addAlias("").focus();
    };
    this.form.addEventListener("input", (e) => {
      this.dirty = true;
      this.clearError(e.target);
      if (["year", "month", "day"].includes(e.target.name)) this.clearError(this.field("day"));
      this.updateOptions();
    });
    this.form.addEventListener("change", () => {
      this.dirty = true;
      this.updateOptions();
    });
    this.updateOptions();
    this.open();
    this.installPicker();
  }

  addAlias(value) {
    const row = document.createElement("div");
    const n = this.$("#alias-list").children.length + 1;
    row.className = "alias-row";
    row.innerHTML = `<input name="aliases" aria-label="${this.t("alias", { n })}" value="${html(value)}">
      <button type="button" class="icon-button" aria-label="${this.t("removeAlias", { n })}">${icon("mdi:minus-circle-outline")}</button>`;
    row.querySelector("button").onclick = () => {
      row.remove();
      this.dirty = true;
      this.$("#alias-add").focus();
    };
    this.$("#alias-list").append(row);
    return row.querySelector("input");
  }

  installPicker() {
    // Don't replace a text field while the user is typing into it.
    const host = this.$("#icon-picker-host");
    if (!customElements.get("ha-icon-picker")) return;
    const picker = document.createElement("ha-icon-picker");
    picker.hass = this.panel.hass;
    picker.label = this.t("icon");
    picker.value = this.event.icon || "";
    picker.addEventListener("value-changed", () => {
      if ((picker.value || null) !== (this.event.icon || null)) this.dirty = true;
      this.clearError(picker, "icon");
    });
    host.replaceChildren(picker);
    this.picker = picker;
  }

  updateOptions() {
    const f = this.field,
      t = this.t;
    const opts = this.panel.settings.options;
    const mode = f("proactive_mode").value;
    const custom = mode === "custom";
    this.$("#proactive-custom").hidden = !custom;
    if (!custom) this.clearError(f("proactive_advance_days"));
    this.$("#year-option").hidden = !f("expose_entity").checked;
    const days = custom ? offsets(f("proactive_advance_days").value) : opts.advance_notice_days;
    const onDay = custom ? f("proactive_day_of").checked : opts.emit_day_of;
    const enabled = f("enabled").checked && mode !== "off" && (days?.length || onDay);
    this.$("#reminder-summary").textContent = enabled
      ? [days?.length ? t("before", { days: days.join(", ") }) : "", onDay ? t("proactive_day_of") : ""]
          .filter(Boolean)
          .join(" · ")
      : t("noReminders");
    this.$("#reminder-help").textContent = enabled
      ? t("starts", { time: this.panel.triggerTime() })
      : "";
    this.$(".reminder-info a").hidden = !enabled;
  }

  clearError(field, name = field?.name) {
    if (!field || !name || !field.hasAttribute("aria-invalid")) return;
    field.removeAttribute("aria-invalid");
    field.removeAttribute("aria-describedby");
    const error = this.$("#error-" + name);
    if (error) error.textContent = "";
    this.error("");
  }

  invalid(name, message) {
    const control = name === "icon" && this.picker ? this.picker : this.field(name);
    const error = this.$("#error-" + name);
    error.textContent = this.t(message);
    control.setAttribute("aria-invalid", "true");
    control.setAttribute("aria-describedby", error.id);
    this.error(this.t(message));
    control.focus({ preventScroll: true });
    control.scrollIntoView({ block: "center" });
    return null;
  }

  values() {
    const f = this.field;
    const name = clean(f("name").value);
    if (!name || (name !== this.event.name && [...name].length > 120))
      return this.invalid("name", "invalidName");
    const month = Number(f("month").value),
      day = Number(f("day").value);
    if (!month) return this.invalid("month", "invalidMonth");
    const yearText = f("year").value.trim();
    const year = yearText ? Number(yearText) : null;
    if (yearText && (!/^\d+$/.test(yearText) || year < 1 || year > 9999))
      return this.invalid("year", "invalidYear");
    // The Date constructor maps years 0–99 to 1900–1999. setUTCFullYear is literal.
    const date = new Date(0);
    date.setUTCFullYear(year ?? 2000, month - 1, day);
    if (!day || date.getUTCMonth() !== month - 1) return this.invalid("day", "invalidDay");
    if (year === 9999 && month === 12 && day === 31 && !equalDates(this.event, { year, month, day }))
      return this.invalid("day", "invalidEnd");
    const rawCategory = clean(f("category").value);
    if (rawCategory && !/^[\p{L}\p{N}_][\p{L}\p{N}_ -]{0,63}$/u.test(rawCategory))
      return this.invalid("category", "invalidCategory");
    const category =
      this.event.category && this.display.category(this.event.category) === rawCategory
        ? this.event.category
        : categories.find((key) => this.display.category(key) === rawCategory) || rawCategory || null;
    const icon = (this.picker || f("icon")).value?.trim() || null;
    if (icon && !/^[a-z0-9][a-z0-9_-]*:[a-z0-9][a-z0-9_-]*$/.test(icon))
      return this.invalid("icon", "invalidIcon");
    const aliases = [...this.form.querySelectorAll("[name=aliases]")]
      .map((el) => clean(el.value))
      .filter(Boolean);
    const values = {
      name,
      month,
      day,
      year,
      category,
      aliases,
      icon,
      notes: f("notes").value.trim() || null,
      proactive_mode: f("proactive_mode").value,
    };
    for (const key of ["enabled", "important", "expose_entity", "share_with_assist"])
      values[key] = f(key).checked;
    if (values.expose_entity) values.expose_year = f("expose_year").checked;
    if (values.proactive_mode === "custom") {
      const days = offsets(f("proactive_advance_days").value);
      if (!days) return this.invalid("proactive_advance_days", "invalidOffsets");
      values.proactive_advance_days = days;
      values.proactive_day_of = f("proactive_day_of").checked;
    }
    return values;
  }

  submit(resolve = false) {
    if (this.busy) return;
    if (this.changed && !resolve) {
      this.$(".conflicts").scrollIntoView({ block: "center" });
      this.$(".conflicts").focus();
      return;
    }
    const values = this.values();
    if (!values) return;
    const id = this.event.id;
    if (!id || (resolve && !this.latest)) {
      this.panel.mutate({ type: "annual_events/create", ...values }, "saved", this);
      return;
    }
    const changes = Object.fromEntries(
      Object.entries(values).filter(([key, val]) => !isSame(val, this.event[key]))
    );
    if (!Object.keys(changes).length) {
      this.close();
      return;
    }
    this.panel.mutate(
      {
        type: "annual_events/update",
        event_id: id,
        ...changes,
        expected_updated_at: resolve ? this.latest.updated_at : this.event.updated_at,
      },
      "saved",
      this
    );
  }

  remove() {
    if (this.busy || this.changed) return;
    const { t, format, category } = this.display;
    const e = this.event;
    if (
      !window.confirm(
        t("deleteConfirm", {
          name: e.name,
          category: category(e.category),
          date: format(e.next_occurrence),
        })
      )
    )
      return;
    this.panel.mutate(
      { type: "annual_events/delete", event_id: e.id, expected_updated_at: e.updated_at },
      "removed",
      this
    );
  }

  async failed(err) {
    if (!["conflict", "not_found"].includes(err.code)) return super.failed(err);
    try {
      this.latest = await this.panel.call({ type: "annual_events/get", event_id: this.event.id });
    } catch (readError) {
      if (readError.code !== "not_found") return super.failed(readError);
      this.latest = null;
    }
    if (this.panel.dialog !== this) return;
    this.changed = true;
    const t = this.t;
    const banner = document.createElement("section");
    banner.className = "conflicts";
    banner.tabIndex = -1;
    const values = this.values() || {};
    const describe = (value) =>
      Array.isArray(value)
        ? JSON.stringify(value)
        : typeof value === "boolean"
          ? t(value ? "yes" : "no")
          : (value ?? "—");
    const diff = this.latest
      ? Object.keys(values).filter((k) => !isSame(this.event[k], this.latest[k]))
      : [];
    banner.innerHTML = `<b>${t(this.latest ? "conflict" : "missing")}</b>
      ${diff
        .map(
          (key) => `<p><b>${html(t(key))}</b><br>${t("current")} · ${html(describe(this.latest[key]))}
      <br>${t("draft")} · ${html(describe(values[key]))}</p>`
        )
        .join("")}
      <div class="flex">
        ${this.latest ? `<button type="button" id="reload">${t("reload")}</button>` : ""}
        <button type="button" class="primary" id="resolve">${t(this.latest ? "applyMine" : "createCopy")}</button>
      </div>`;
    this.$(".conflicts")?.remove();
    this.$("#dialog-fields").prepend(banner);
    this.$("#delete").hidden = true;
    this.$("#save").hidden = true;
    this.$("#resolve").onclick = () => this.submit(true);
    if (this.latest)
      this.$("#reload").onclick = () => {
        if (this.dirty && !window.confirm(t("discard"))) return;
        this.close();
        new EventEditor(this.panel, this.latest);
      };
  }

  focusConflict() {
    const banner = this.$(".conflicts");
    if (banner && this.panel.dialog === this) {
      banner.scrollIntoView({ block: "start" });
      banner.focus();
    }
  }
}
