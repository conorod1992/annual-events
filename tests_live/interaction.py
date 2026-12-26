"""Cross-browser interaction checks for keyboard users, concurrent edits and paging."""

from datetime import UTC, datetime

from playwright.async_api import expect

from custom_components.annual_events.models import AnnualEvent


async def contrast_and_dates(panel, scheme):
    """Use actual computed control colours in the light and dark HA themes."""
    await expect(panel).to_have_css("color-scheme", scheme)
    ratio = await panel.locator("#add").evaluate("""button => {
      const css = getComputedStyle(button);
      function luminance(rgb) {
        const [r,g,b] = rgb.match(/[0-9.]+/g).map(Number).map(c=>c/255)
          .map(c=>c<=0.04045 ? c/12.92 : ((c+0.055)/1.055)**2.4);
        return 0.2126*r + 0.7152*g + 0.0722*b;
      }
      const l1 = luminance(css.backgroundColor), l2 = luminance(css.color);
      return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);
    }""")
    assert ratio >= 4.5, (scheme, ratio)
    dates = await panel.evaluate("""async p => {
      const {displayFor} = await import('/annual_events_static/display.js');
      return ['DMY','MDY','YMD'].map(date_format => displayFor({
        locale: {...p.hass.locale, date_format}
      }).format('2031-02-13'));
    }""")
    assert dates == ["13/02/2031", "02/13/2031", "2031-02-13"]


async def keyboard_and_conflicts(page, panel, entry):
    manager = entry.runtime_data
    overview = panel.locator(".overview-row").filter(has_text="Alex")
    await overview.press("Enter")
    await expect(panel.locator("[name=name]")).to_be_focused()
    await page.keyboard.press("Escape")
    await expect(overview).to_be_focused()

    event = next(e for e in manager.async_list_events() if e.name.startswith("Family"))
    row = panel.locator(f'.event[data-id="{event.id}"]')
    edit = row.locator(".edit")
    await edit.press("Enter")
    await panel.locator("[name=name]").fill("Family draft")
    await manager.async_update_event(event.id, {"name": "Family concurrent", "important": False})
    await expect(row).to_contain_text("Family concurrent")
    await panel.locator("#save").click()
    await expect(panel.locator(".conflicts")).to_be_focused()
    await expect(panel.locator(".conflicts")).to_contain_text("Family concurrent")
    await expect(panel.locator(".conflicts")).to_contain_text("Family draft")
    await panel.locator("#resolve").click()
    await expect(row).to_contain_text("Family draft")
    assert not manager.async_get_event(event.id).important
    await expect(edit).to_be_focused()

    # A stale delete must not remove the other user's work.
    await edit.press("Enter")
    await expect(panel.locator("#delete")).to_be_visible()
    await manager.async_update_event(event.id, {"name": "Family updated"})
    page.once("dialog", lambda d: d.accept())
    await panel.locator("#delete").click()
    await expect(panel.locator(".conflicts")).to_contain_text("Family updated")
    await panel.locator("#reload").click()
    await expect(panel.locator("[name=name]")).to_have_value("Family updated")
    await page.keyboard.press("Escape")
    await expect(edit).to_be_focused()

    # A record removed in another client must never be recreated implicitly.
    await row.locator(".name-button").press("Enter")
    await panel.locator("[name=name]").fill("Family copy")
    await manager.async_delete_event(event.id)
    await expect(row).to_have_count(0)
    await panel.locator("#save").click()
    await expect(panel.locator("#resolve")).to_be_visible()
    assert len(manager.async_list_events()) == 4
    await panel.locator("#resolve").click()
    await expect(panel.locator(".event")).to_have_count(5)
    new = next(e for e in manager.async_list_events() if e.name == "Family copy")
    assert new.id != event.id and not new.important


async def paging(page, panel, entry):
    """Exercise busy-day previews, selections across pages and a real second page."""
    manager = entry.runtime_data
    today = datetime.now(UTC).date()
    batch = [
        AnnualEvent.create(
            {
                "name": f"Sample {i:03d}",
                "month": today.month,
                "day": today.day,
                "proactive_mode": "off",
            }
        ).to_dict()
        for i in range(55)
    ]
    await manager.async_import(
        {**manager.export(), "events": batch},
        replace=False,
        preview=False,
        revision=manager.revision,
    )
    await expect(panel.locator(".event")).to_have_count(50)
    await expect(panel.locator("#page")).to_have_text("1\u201350 of 60")
    await expect(panel.locator(".overview-card").first.locator(".badge")).to_have_text("56")
    await expect(panel.locator(".overview-card").last).to_contain_text("River")
    await panel.locator("[data-more=today]").click()
    await expect(panel.locator(".overview-card").first.locator(".overview-row")).to_have_count(8)
    await expect(panel.locator(".overview-card").first).to_contain_text("1\u20138 of 56")
    await panel.locator("#select").click()
    await panel.locator("#select-page").check()
    await panel.locator("#next").click()
    rows = panel.locator(".event")
    await expect(rows).to_have_count(10)
    await expect(panel.locator("#page")).to_have_text("51\u201360 of 60")
    await expect(rows.first.locator(".name-button")).to_be_focused()
    await expect(panel.locator("#next")).to_be_disabled()
    await expect(panel.locator("#select-page")).not_to_be_checked()
    await expect(panel.locator("#selected")).to_contain_text("50")
    await rows.first.locator("[data-select]").check()
    await expect(panel.locator("#selected")).to_contain_text("51")
    await panel.locator("#previous").click()
    await expect(panel.locator("#select-page")).to_be_checked()
    await panel.locator("#select").click()
    await panel.locator("#search").fill("Sample 054")
    await expect(rows).to_have_count(1)
    await expect(panel.locator("#pager")).not_to_be_visible()
    await expect(rows.first).to_contain_text("Sample 054")
    await panel.locator("#clear").click()
    await expect(panel.locator("#page")).to_have_text("1\u201350 of 60")
