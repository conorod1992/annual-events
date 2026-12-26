"""Run the published YAML in Home Assistant with local-only action receivers."""

import asyncio
import re
import shutil
from pathlib import Path

import pytest
import yaml
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events.const import DOMAIN, EVENT_OCCURRENCE

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def example(heading):
    section = README.split("### " + heading + "\n", 1)[1]
    content = section.split("```yaml", 1)[1].split("```", 1)[0]
    return yaml.safe_load(content)


def test_all_documented_yaml_parses():
    samples = re.findall(r"```yaml\n(.*?)\n```", README, re.DOTALL)
    assert len(samples) >= 10
    for sample in samples:
        assert yaml.safe_load(sample)


async def test_two_due_together(hass, freezer, caplog):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    conf = example("Notify in advance")
    pending = asyncio.Event()
    release = asyncio.Event()
    received = []

    async def record(call):
        received.append(call.data["message"])
        pending.set()
        await release.wait()

    assert not hass.services.has_service("notify", "notify")
    hass.services.async_register("notify", "notify", record)
    assert await async_setup_component(hass, "automation", {"automation": [conf]})
    await hass.async_block_till_done()

    def fire(name, date):
        hass.bus.async_fire(
            EVENT_OCCURRENCE,
            {
                "trigger": "advance",
                "name": name,
                "occurrence_date": date,
                "days_until": 7,
                "advance_days": 7,
            },
        )

    try:
        fire("Alpha", "2026-08-15")
        await asyncio.wait_for(pending.wait(), 4)
        fire("Bravo", "2026-08-11")
        fire("Expired", "2026-08-09")
        fire("Too late for an advance notice", "2026-08-10")
        # Give the automation time to start or queue with the first call still pending.
        for _ in range(10):
            await asyncio.sleep(0)
    finally:
        release.set()
    await hass.async_block_till_done()
    assert "Already running" not in caplog.text
    assert received == ["Alpha is in 5 days.", "Bravo is in 1 day."]


async def test_empty_and_far_future_announcement(hass, freezer, caplog):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    steps = example("Announce the next event")["sequence"]
    conf = {
        "alias": "Speech test",
        "triggers": [{"trigger": "event", "event_type": "ae_speech_example"}],
        "actions": steps,
    }
    received = []

    async def record(call):
        received.append(call.data["message"])

    assert not hass.services.has_service("tts", "speak")
    hass.services.async_register("tts", "speak", record)
    assert await async_setup_component(hass, "automation", {"automation": [conf]})
    await hass.async_block_till_done()
    for name, year in (("Empty", None), ("Distant", 2031), ("Near", 2026)):
        if year:
            await entry.runtime_data.async_create_event(
                {"name": name, "month": 8, "day": 16, "year": year, "proactive_mode": "off"}
            )
            await hass.async_block_till_done()
        caplog.clear()
        hass.bus.async_fire("ae_speech_example")
        await hass.async_block_till_done()
        issues = [rec.message[:230] for rec in caplog.records if rec.levelno >= 30]
        assert not issues
        if name == "Empty":
            assert not received
        else:
            assert received[-1] == f"The next annual event is {name} on {year}-08-16."
    assert len(received) == 2


@pytest.mark.parametrize("important_only", [False, True])
async def test_blueprint_through_automation(hass, tmp_path, monkeypatch, important_only, freezer):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    monkeypatch.setattr(hass.config, "config_dir", str(tmp_path))
    path = "annual_events/annual_event_reminder.yaml"
    file = tmp_path / "blueprints" / "automation" / path

    def install():
        file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "blueprints" / "automation" / file.name, file)

    await hass.async_add_executor_job(install)
    config = {
        "alias": "Test reminder",
        "use_blueprint": {
            "path": path,
            "input": {"recipient": "notify.test", "important_only": important_only},
        },
    }
    messages = []

    async def record(call):
        messages.append(call.data["message"])

    hass.services.async_register("notify", "send_message", record)
    assert await async_setup_component(hass, "automation", {"automation": [config]})
    await hass.async_block_till_done()
    for name, trigger, date, important in [
        ("Old", "today", "2026-08-08", True),
        ("Expired", "advance", "2026-08-10", True),
        ("Morning", "today", "2026-08-10", True),
        ("Soon", "advance", "2026-08-11", False),
    ]:
        hass.bus.async_fire(
            EVENT_OCCURRENCE,
            {"name": name, "trigger": trigger, "important": important, "occurrence_date": date},
        )
    await hass.async_block_till_done()
    assert messages == (
        ["Morning is today."] if important_only else ["Morning is today.", "Soon is in 1 day."]
    )
