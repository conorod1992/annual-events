"""Test the UI in a real HA shell using Playwright's local-only browser context."""

import json
import logging
import time
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_READ_ONLY
from homeassistant.util.file import WriteError
from playwright.async_api import async_playwright, expect

from .interaction import contrast_and_dates, keyboard_and_conflicts, paging
from .timing import rollover, timing_checks

_LOGGER = logging.getLogger("annual_events.tests")


async def open_panel(page, base, expected):
    page.set_default_timeout(12000)
    panel = page.locator("annual-events-panel")
    await page.goto(base + "/annual-events", wait_until="domcontentloaded")
    await panel.locator(".event").first.wait_for(timeout=45000)
    prompt = page.get_by_role("button", name="Confirm", exact=True).last
    if await prompt.is_visible():
        await prompt.click()
        await expect(prompt).not_to_be_visible()
        await expect(
            page.get_by_text("Confirm new HTTP server configuration", exact=True)
        ).not_to_be_visible()
    await expect(panel.locator(".event")).to_have_count(expected)
    await page.evaluate("document.fonts.ready")
    return panel


async def check_search_and_focus(page, panel):
    search = panel.locator("#search")
    await search.focus()
    for part in ["R", "i", "v", "e", "r", " "]:
        await search.press_sequentially(part)
        # Cross the search debounce after every character.
        await page.wait_for_timeout(300)
        await expect(search).to_be_focused()
        assert await search.evaluate("e=>e.selectionStart===e.value.length")
    await expect(search).to_have_value("River ")
    await expect(panel.locator(".event")).to_have_count(1)
    await search.fill("absent match")
    await panel.locator("#empty-clear").click()
    await expect(panel.locator(".event")).to_have_count(5)
    await expect(search).to_be_focused()
    await panel.locator("#add").click()
    await expect(panel.locator("[name=name]")).to_be_focused()
    await panel.locator("#close").focus()
    await page.keyboard.press("Shift+Tab")
    await expect(panel.locator("#save")).to_be_focused()
    await page.keyboard.press("Tab")
    await expect(panel.locator("#close")).to_be_focused()
    await page.keyboard.press("Escape")
    await expect(panel.locator("#modal")).to_have_count(0)
    await expect(panel.locator("#add")).to_be_focused()


async def edit_conflict(context, panel, entry, base):
    second = await context.new_page()
    other = await open_panel(second, base, 5)
    river = panel.locator(".event").filter(has_text="River")
    await river.locator(".edit").click()
    await expect(panel.locator("[name=aliases]").first).to_have_value("River, the dog")
    await expect(panel.locator("[name=notes]")).to_have_value("Line one\nLine two")
    await panel.locator("[name=important]").check()
    await other.locator(".event").filter(has_text="River").locator(".edit").click()
    await other.locator("[name=name]").fill("River in another tab")
    await other.locator("#save").click()
    await expect(other.locator("#modal")).to_have_count(0)
    await expect(river).to_contain_text("River in another tab")
    await expect(panel.locator("[name=name]")).to_have_value("River\u2019s adoption")
    await panel.locator("#save").click()
    await expect(panel.locator(".conflicts")).to_contain_text("River in another tab")
    await expect(panel.locator("[name=important]")).to_be_checked()
    await panel.locator("#resolve").click()
    await expect(panel.locator("#modal")).to_have_count(0)
    await expect(other.locator(".event").filter(has_text="River").locator(".star")).to_be_visible()
    updated = next(
        item for item in entry.runtime_data.async_list_events() if item.name.startswith("River")
    )
    assert updated.name == "River in another tab" and updated.important
    assert updated.aliases == ("River, the dog", "Rí Rua") and updated.notes == "Line one\nLine two"
    await second.close()


async def add_and_validate(page, panel, entry):
    await panel.locator("#add").click()
    name = panel.locator("[name=name]")
    await name.fill("LongWord" * 15)
    await panel.locator("[name=month]").select_option("2")
    await panel.locator("[name=day]").select_option("29")
    year = panel.locator("[name=year]")
    await year.fill("2025")
    await panel.locator("#save").click()
    await expect(panel.locator("[name=day]")).to_be_focused()
    await expect(panel.locator("#form-error")).to_be_in_viewport()
    await expect(panel.locator("#error-day")).to_be_in_viewport()
    await year.fill("2024")
    await panel.locator("[name=proactive_mode]").select_option("custom")
    offsets = panel.locator("[name=proactive_advance_days]")
    await offsets.fill("999")
    await panel.locator("#save").click()
    await expect(offsets).to_be_focused()
    await expect(panel.locator("#form-error")).to_contain_text("366")
    await panel.locator("[name=proactive_mode]").select_option("off")
    await panel.locator("[name=day]").select_option("28")
    await year.fill("70")
    await panel.locator("#alias-add").click()
    await panel.locator("[name=aliases]").first.fill("Time, together")
    await panel.locator("[name=notes]").fill("A note\nAnother line")

    async def fail_write(*args, **kwargs):
        raise WriteError("simulated failure from the editor")

    # The real Store logs this error and normally returns successfully.
    with patch.object(entry.runtime_data._storage._store, "_async_write_data", fail_write):
        await panel.locator("#save").click()
        await expect(panel.locator("#form-error")).to_contain_text("could not verify")
        await expect(name).to_have_value("LongWord" * 15)
        await expect(panel.locator("[name=notes]")).to_have_value("A note\nAnother line")
        assert len(entry.runtime_data.async_list_events()) == 5
    await expect(panel.locator("#save")).to_be_enabled()
    await panel.locator("#save").click()
    await expect(panel.locator("#modal")).to_have_count(0)
    await expect(panel.locator(".event")).to_have_count(6)
    created = next(
        e for e in entry.runtime_data.async_list_events() if e.name.startswith("LongWord")
    )
    assert (
        created.year == 70
        and created.proactive_mode == "off"
        and not created.proactive_advance_days
    )
    assert created.aliases == ("Time, together",) and created.notes == "A note\nAnother line"
    return created


async def layout(page, panel):
    await panel.locator("#filters").click()
    for width in (320, 375, 390, 640, 768, 920, 1280):
        # 640 x 480 CSS pixels also covers a 1280 x 960 viewport at double zoom.
        await page.set_viewport_size({"width": width, "height": 480 if width == 640 else 812})
        await page.evaluate(
            "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
        )
        dimensions = await panel.evaluate("""p=>[p,...p.shadowRoot.querySelectorAll('header,main,.event,.filters,.overview,.overview-card,.list-box')]
            .map(el=>[el.className || el.localName,el.clientWidth,el.scrollWidth])
            .filter(([,w,s])=>s>w+1)""")
        assert not dimensions, (width, dimensions)
    await panel.locator("#filters").click()


async def backup_and_bulk(page, panel, entry):
    await panel.locator("#select").click()
    await panel.locator(".event").filter(has_text="River").locator("[data-select]").check()
    await panel.locator("#bulk-choice").select_option("share_with_assist")
    page.once("dialog", lambda dialog: dialog.accept())
    await panel.locator("#bulk-apply").click()
    await expect(panel.locator("#bulk-bar")).not_to_be_visible()
    assert next(
        e for e in entry.runtime_data.async_list_events() if e.name.startswith("River")
    ).share_with_assist
    await panel.locator("#manage").click()
    async with page.expect_download() as downloading:
        await panel.locator("#download").click()
    export = await downloading.value
    file = await export.path()
    data = json.loads(file.read_text(encoding="utf-8"))
    assert len(data["events"]) == 5
    await panel.locator("#file").set_input_files(
        {"name": "backup.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()}
    )
    await panel.locator("#preview").click()
    await expect(panel.locator("#preview-body")).to_contain_text("Skip 5")
    await expect(panel.locator("#import")).to_be_disabled()
    await panel.locator("#cancel").click()


async def check_reader(hass, browser, base, data, route, output, engine, errors):
    user = await hass.auth.async_create_user(
        "Local viewer", group_ids=[GROUP_ID_READ_ONLY], local_only=True
    )
    refresh = await hass.auth.async_create_refresh_token(user, client_id=base + "/")
    viewer = {
        **data,
        "access_token": hass.auth.async_create_access_token(refresh),
        "refresh_token": refresh.token,
    }
    context = await browser.new_context(
        viewport={"width": 390, "height": 812},
        locale="en-IE",
        timezone_id="America/New_York",
        color_scheme="dark",
        service_workers="block",
    )
    await context.route("**/*", route)
    await context.add_init_script(
        "if(location.origin === "
        + json.dumps(base)
        + "){localStorage.setItem('hassTokens', JSON.stringify("
        + json.dumps(viewer)
        + "));localStorage.setItem('selectedLanguage', JSON.stringify('de'));}"
    )
    page = await context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        panel = await open_panel(page, base, 4)
        await contrast_and_dates(panel, "dark")
        await expect(panel.locator("#readonly")).to_be_visible()
        await expect(panel.locator("#add")).not_to_be_visible()
        await expect(panel.locator("#manage")).not_to_be_visible()
        await expect(panel.locator("[data-toggle]")).to_have_count(0)
        await expect(panel.locator("h1")).to_have_text("Jahrestage")
        await expect(panel.locator(".event").filter(has_text="Dormant date")).to_have_count(0)
        await panel.locator(".event").filter(has_text="Alex").locator(".edit").click()
        await expect(panel.locator("#copy")).to_be_visible()
        await expect(panel.locator("#modal")).not_to_contain_text("Example note")
        await expect(panel.locator("#save")).to_have_count(0)
        await panel.locator("#cancel").click()
        await panel.locator("#search").fill("Example note")
        await expect(panel.locator("#empty-clear")).to_be_visible()
        await panel.locator("#empty-clear").click()
        await expect(panel.locator(".event")).to_have_count(4)
        await page.screenshot(path=output / f"{engine}-reader.png")
        await layout(page, panel)
    finally:
        await context.close()


async def erase_and_restore(page, panel, entry):
    # This runner has seeded only synthetic rows in a disposable local home.
    assert page.url.startswith("http://127.0.0.1:")
    original = {e.id for e in entry.runtime_data.async_list_events()}
    assert len(original) == 5
    await panel.locator("#manage").click()
    async with page.expect_download() as downloading:
        await panel.locator("#download").click()
    download = await downloading.value
    file = await download.path()
    await panel.locator(".danger-zone summary").click()
    await expect(panel.locator("#erase")).to_be_disabled()
    await panel.locator("#confirm").fill("ERASE")
    await panel.locator("#erase").click()
    await expect(panel.locator("#first")).to_be_visible()
    assert not entry.runtime_data.async_list_events()
    await panel.locator("#manage").click()
    await panel.locator("#file").set_input_files(
        {"name": "backup.json", "mimeType": "application/json", "buffer": file.read_bytes()}
    )
    await panel.locator("#preview").click()
    await expect(panel.locator("#preview-body")).to_contain_text("Add 5")
    assert not entry.runtime_data.async_list_events()
    await panel.locator("#import").click()
    await expect(panel.locator(".event")).to_have_count(5)
    assert {e.id for e in entry.runtime_data.async_list_events()} == original


async def browser_tests(hass, entry, base, access, refresh, output, engine):
    assert base.startswith("http://127.0.0.1:")
    async with async_playwright() as pw:
        browser = await getattr(pw, engine).launch(headless=True)
        _LOGGER.warning("Browser %s %s", engine, browser.version)
        context = await browser.new_context(
            viewport={"width": 1320, "height": 960},
            locale="en-IE",
            timezone_id="Europe/Dublin",
            service_workers="block",
        )

        async def route(req):
            if req.request.url.startswith(base + "/"):
                await req.continue_()
            else:
                await req.abort()

        await context.route("**/*", route)
        data = {
            "hassUrl": base,
            "clientId": base + "/",
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in": 1800,
            "expires": int(time.time() * 1000) + 1800000,
        }
        await context.add_init_script(
            "if(location.origin === "
            + json.dumps(base)
            + "){localStorage.setItem('hassTokens', JSON.stringify("
            + json.dumps(data)
            + "));localStorage.setItem('selectedLanguage', JSON.stringify('en'));}"
        )
        page = await context.new_page()
        page.set_default_timeout(12000)

        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        async def shot(name):
            await page.screenshot(path=output / f"{engine}-{name}.png")

        try:
            panel = await open_panel(page, base, 5)
            await panel.locator("#search").focus()
            await panel.locator("#search").blur()
            await page.wait_for_timeout(500)
            await shot("desktop")
            await contrast_and_dates(panel, "light")
            await check_search_and_focus(page, panel)
            await panel.locator("#add").click()
            await expect(panel.locator("[name=name]")).to_be_focused()
            await panel.locator("#modal").screenshot(path=output / f"{engine}-editor.png")
            await panel.locator("#cancel").click()
            await page.set_viewport_size({"width": 375, "height": 812})
            await page.wait_for_timeout(400)
            await shot("phone")
            await panel.locator("#menu").click()
            await expect(page.get_by_text("Home Assistant", exact=True).first).to_be_visible()
            await page.keyboard.press("Escape")
            await page.set_viewport_size({"width": 1320, "height": 960})
            await edit_conflict(context, panel, entry, base)
            await page.set_viewport_size({"width": 375, "height": 560})
            created = await add_and_validate(page, panel, entry)
            await layout(page, panel)
            row = panel.locator(".event").filter(has_text="LongWord")
            await row.locator(".edit").click()
            await expect(panel.locator("#event-id")).to_have_value(created.id)
            prompt_text = []

            async def accept_delete(dialog):
                prompt_text.append(dialog.message)
                await dialog.accept()

            page.once("dialog", accept_delete)
            await panel.locator("#delete").click()
            await expect(row).to_have_count(0)
            assert "LongWord" in prompt_text[0] and "28" in prompt_text[0]
            await keyboard_and_conflicts(page, panel, entry)
            await backup_and_bulk(page, panel, entry)
            await timing_checks(page, panel, entry)
            await rollover(hass, panel)
            await check_reader(hass, browser, base, data, route, output, engine, errors)
            await erase_and_restore(page, panel, entry)
            await paging(page, panel, entry)
            assert not errors, errors
        except BaseException:
            _LOGGER.error("Browser errors %s", errors)
            await shot("failure")
            raise
        finally:
            await context.close()
            await browser.close()
