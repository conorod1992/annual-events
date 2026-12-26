import { html, icon, option } from "./display.js";
import { PanelDialog } from "./editor.js";

export const batchOptions = {
  enable: { enabled: true },
  disable: { enabled: false },
  mark: { important: true },
  unmark: { important: false },
  share_with_assist: { share_with_assist: true },
  unshare: { share_with_assist: false },
  expose_entity: { expose_entity: true },
  sensorsOff: { expose_entity: false },
};

export function scheduleInfo(panel) {
  const { t, format } = panel.display;
  const { reminders } = panel.settings;
  return `<section class="group">
    <h3>${t("reminders")}</h3>
    <p>${t("starts", { time: panel.triggerTime() })}</p>
    ${
      reminders
        ? `<dl>
      <dt>${t("last")}</dt><dd>${html(format(reminders.last_reconciled_date))}</dd>
      <dt>${t("pending")}</dt><dd>${reminders.pending_count}</dd>
    </dl>
    ${reminders.retry_pending ? `<p class="warning">${t("retryPending")}</p>` : ""}
    ${reminders.catch_up_truncated ? `<p class="warning">${t("truncated")}</p>` : ""}`
        : ""
    }
    <div class="flex">
      <a href="/config/automation/dashboard" target="_blank" rel="noopener">${t("automation")}</a>
      <a href="/config/integrations/integration/annual_events" target="_blank" rel="noopener">${t("settings")}</a>
    </div>
  </section>`;
}

export class ManageDialog extends PanelDialog {
  constructor(panel) {
    const { t } = panel.display;
    super(
      panel,
      t("tools"),
      `${scheduleInfo(panel)}
      <section class="group">
        <h3>${t("transfer")}</h3>
        <span class="hint">${t("downloadHint")}</span>
        <button type="button" id="download">${icon("mdi:download")} ${t("download")}</button>
        <label>${t("file")}<input type="file" id="file" accept=".json,application/json"></label>
        <label>${t("duplicates")}<select id="duplicates">${option("skip", t("skip"))}${option("replace", t("replace"))}</select></label>
        <button type="button" id="preview">${t("preview")}</button>
        <div id="preview-body" class="preview group" hidden></div>
      </section>
      <details class="danger-zone">
        <summary>${t("erase")}</summary>
        <div class="group">
          <label>${t("eraseHint", { n: panel.settings.event_count })}<input id="confirm" autocomplete="off"></label>
          <button type="button" id="erase" class="danger" disabled>${t("erase")}</button>
        </div>
      </details>`
    );
    const revision = panel.settings.revision;
    this.$("#download").onclick = () => this.download();
    this.$("#preview").onclick = () => this.preview();
    this.$("#duplicates").onchange = this.$("#file").onchange = () => {
      this.$("#preview-body").hidden = true;
      this.$("#preview-body").replaceChildren();
      this.error("");
    };
    this.$("#confirm").oninput = (e) => {
      this.$("#erase").disabled = e.target.value !== "ERASE";
    };
    this.$("#erase").onclick = () => {
      if (this.$("#confirm").value !== "ERASE") return;
      panel.mutate({ type: "annual_events/erase", confirm: "ERASE", revision }, "removed", this);
    };
    this.open();
  }

  async download() {
    this.setBusy(true);
    try {
      const data = await this.panel.call({ type: "annual_events/export" });
      const review = data.review_before_import || [];
      if (review.length) {
        this.error(
          this.t("legacyBackup", {
            rows: review.slice(0, 8).join(", ") + (review.length > 8 ? "…" : ""),
          })
        );
      }
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })
      );
      const link = document.createElement("a");
      link.download = `annual-events-${this.panel.summary.local_date}.json`;
      link.href = url;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (error) {
      await this.failed(error);
    } finally {
      this.setBusy(false);
    }
  }

  async preview() {
    const t = this.t;
    const file = this.$("#file").files[0];
    const preview = this.$("#preview-body");
    preview.hidden = true;
    if (!file) {
      this.error(t("invalidFile"));
      this.$("#file").focus();
      return;
    }
    this.setBusy(true);
    try {
      const data = JSON.parse(await file.text());
      const message = { type: "annual_events/import", data, duplicates: this.$("#duplicates").value };
      const review = await this.panel.call({ ...message, preview: true });
      const examples = review.examples
        .map((item) => `<p>${html(item.name)} · ${html(item.id)}</p>`)
        .join("");
      preview.innerHTML = `<b>${t("previewCounts", review)}</b>
        <div class="hint">${examples}</div><p>${t("previewImpact", review)}</p>
        <button type="button" class="primary" id="import" ${review.added + review.updated ? "" : "disabled"}>${t("import")}</button>`;
      preview.hidden = false;
      this.$("#import").onclick = () =>
        this.panel.mutate({ ...message, preview: false, revision: review.revision }, "saved", this);
      preview.scrollIntoView({ block: "nearest" });
    } catch (error) {
      this.error(error instanceof SyntaxError ? t("invalidFile") : error.message || t("failed"));
    } finally {
      this.setBusy(false);
    }
  }
}
