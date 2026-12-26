"""Exercise late and failed reads around real writes in our disposable HA instance."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from homeassistant.helpers.dispatcher import async_dispatcher_send
from playwright.async_api import expect

from custom_components.annual_events import websocket_api
from custom_components.annual_events.const import SIGNAL_STATUS

# Pause responses after Core handled a real request. Never delay other integrations.
DELAY = """
panel => {
  const conn = panel.connection, send = conn.sendMessagePromise.bind(conn);
  const lab = window.lab = {
    requests: [],
    arm(kind) {
      this.next = "annual_events/" + kind;
      this.held = false;
      this.wait = new Promise(resolve => this.release = resolve);
    },
  };
  conn.sendMessagePromise = async msg => {
    if (!msg.type.startsWith("annual_events/")) return send(msg);
    lab.requests.push(msg.type);
    if (lab.fail && msg.type === "annual_events/list") throw new Error("Test read failure");
    const hold = msg.type === lab.next;
    if (hold) lab.next = null;
    const response = await send(msg);
    if (hold) {
      lab.held = true;
      await lab.wait;
    }
    return response;
  };
  lab.restore = () => {conn.sendMessagePromise = send;};
}
"""


async def timing_checks(page, panel, entry):
    await panel.evaluate(DELAY)
    try:
        # A late success and a late failure must not unmount the active draft.
        await page.evaluate("lab.arm('list')")
        await panel.locator("#refresh").click()
        await page.wait_for_function("lab.held")
        await panel.locator("#add").click()
        draft = panel.locator("[name=name]")
        await draft.fill("Still typing")
        await page.evaluate("lab.release()")
        await expect(panel.locator("#results")).not_to_have_attribute("aria-busy", "true")
        await expect(draft).to_be_focused()
        await panel.evaluate("el=>{lab.fail=true;return el.refresh()}")
        await expect(draft).to_have_value("Still typing")
        await panel.evaluate("el=>{lab.fail=false;return el.refresh()}")
        await expect(draft).to_be_focused()
        page.once("dialog", lambda d: d.dismiss())
        await page.keyboard.press("Escape")
        await expect(draft).to_have_value("Still typing")
        page.once("dialog", lambda d: d.accept())
        await panel.locator("#cancel").click()
        await expect(panel.locator("#modal")).to_have_count(0)

        # A newer pair of responses must supersede a previous global summary.
        await page.evaluate("lab.arm('overview')")
        await panel.locator("#refresh").click()
        await page.wait_for_function("lab.held")
        today = panel.locator(".event").filter(has_text="Alex")
        river = panel.locator(".event").filter(has_text="River")
        await today.locator("[data-toggle=enabled]").uncheck()
        await river.locator("[data-toggle=enabled]").uncheck()
        await expect(panel.locator("#overview")).not_to_contain_text("Alex")
        await expect(panel.locator("#overview")).not_to_contain_text("River")
        await page.evaluate("lab.release()")
        await page.wait_for_timeout(120)
        await expect(panel.locator("#overview")).not_to_contain_text("Alex")
        await expect(today.locator("[data-toggle=enabled]")).not_to_be_checked()
        await today.locator("[data-toggle=enabled]").check()
        await river.locator("[data-toggle=enabled]").check()
        await expect(panel.locator("#overview")).to_contain_text("Alex")
        await expect(panel.locator("#overview")).to_contain_text("River")

        # Mutation acknowledged but list reload unavailable. Retry may only read.
        for operation, verb in (("create", "Saved."), ("delete", "Deleted.")):
            if operation == "create":
                await panel.locator("#add").click()
                await draft.fill("Temporary date")
                await panel.locator("[name=month]").select_option("5")
                await panel.locator("[name=day]").select_option("6")
                await panel.locator("[name=proactive_mode]").select_option("off")
            else:
                await (
                    panel.locator(".event")
                    .filter(has_text="Temporary date")
                    .locator(".edit")
                    .click()
                )
                page.once("dialog", lambda dialog: dialog.accept())
            await page.evaluate("op=>{lab.requests=[];lab.arm(op)}", operation)
            await panel.locator("#save" if operation == "create" else "#delete").click()
            await page.wait_for_function("lab.held")
            assert any(
                row.name == "Temporary date" for row in entry.runtime_data.async_list_events()
            ) == (operation == "create")
            await page.keyboard.press("Escape")
            await page.mouse.click(3, 3)
            await expect(panel.locator("#cancel")).to_be_disabled()
            await expect(panel.locator("#save")).to_be_disabled()
            await expect(panel.locator("#modal")).to_be_visible()
            await page.evaluate("lab.fail=true;lab.release()")
            await expect(panel.locator("#modal")).to_have_count(0)
            await expect(panel.locator("#status")).to_contain_text(
                verb + " Couldn\u2019t refresh the list."
            )
            await page.evaluate("lab.fail=false")
            await panel.locator("#retry").click()
            await expect(panel.locator("#retry")).to_have_count(0)
            assert (
                await page.evaluate(
                    "op=>lab.requests.filter(x=>x==='annual_events/'+op).length", operation
                )
                == 1
            )
            await expect(panel.locator(".event").filter(has_text="Temporary date")).to_have_count(
                1 if operation == "create" else 0
            )

        await panel.evaluate("el=>el.disconnected()")
        await expect(panel.locator("#status")).to_contain_text("Connection lost")
        await expect(panel.locator("#add")).to_be_disabled()
        await panel.evaluate("el=>el.ready()")
        await expect(panel.locator("#add")).to_be_enabled()
    finally:
        await page.evaluate("lab.restore()")


async def rollover(hass, panel):
    """Shift the read API's local date without changing the host or browser clock."""
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    today = panel.locator(".overview-card").first
    alex = panel.locator(".event").filter(has_text="Alex")
    river = panel.locator(".event").filter(has_text="River")
    await expect(today).to_contain_text("Alex")
    await expect(alex).to_contain_text("Today")
    await panel.locator("#add").click()
    draft = panel.locator("[name=name]")
    await draft.fill("A draft across midnight")
    with patch.object(websocket_api, "local_today", return_value=tomorrow):
        async_dispatcher_send(hass, SIGNAL_STATUS)
        await expect(today).to_contain_text("River")
        await expect(river).to_contain_text("Today")
        await expect(alex).not_to_contain_text("Today")
        await expect(draft).to_be_focused()
        await expect(draft).to_have_value("A draft across midnight")
    async_dispatcher_send(hass, SIGNAL_STATUS)
    await expect(today).to_contain_text("Alex")
    await expect(alex).to_contain_text("Today")
    panel.page.once("dialog", lambda d: d.accept())
    await panel.locator("#cancel").click()
    await expect(panel.locator("#modal")).to_have_count(0)
