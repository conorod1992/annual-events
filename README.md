# Annual Events

Keep birthdays, anniversaries, memorials, holidays and other yearly dates together in Home Assistant. Add an event once and use its next date in a calendar, dashboard or automation. An original year is optional.

Annual Events runs locally. It needs no separate account, cloud service or API key. An automation or a connected assistant can send information to other providers. See [Privacy and storage](#privacy-and-storage).

**Requirements**

Home Assistant 2026.7 or later. Optional Assist tools need 2026.8 or later and a compatible assistant.

![Annual Events in Home Assistant, showing today's birthday, upcoming dates and the event list](docs/images/annual-events.png)

## Upgrading from 1.2.1

- Back up Home Assistant before upgrading. Existing IDs and the current entry’s reminder history carry forward. Restart Home Assistant and refresh open browser tabs to load the new panel.
- **Assist sharing is now opt-in.** To restore access, choose **Select events**, select the records, then **Share with Assist → Apply**. Disabled events stay out of Assist. Update any tool allowlists to use the [new names](#voice-and-llm-access).
- Read-only users see summaries of enabled records. Administrator notes, aliases, original years and timestamps are absent from general query responses. The individual sensor no longer includes notes. To restore its `original_year` attribute, select **Include original year on this sensor**. Shared ages and anniversary numbers can still reveal a year.
- For late reminders, `days_until` still means the original notice period. Use `days_remaining` for the countdown on the day of delivery. The default replays missed reminders as before. [Choose a different catch-up policy](#reminder-automations) to avoid expired notices.

## Installation

### HACS

1. Open **HACS → Custom repositories**.
2. Enter `https://github.com/conorod1992/annual-events` and choose **Integration**.
3. Add the repository, find **Annual Events** and install it.
4. Restart Home Assistant.

### Manual installation

1. Download or clone this repository.
2. Copy the entire `custom_components/annual_events` folder, including `frontend` and `translations`, to `config/custom_components/annual_events`.
3. Restart Home Assistant.

### Set up Annual Events

Go to **Settings → Devices & services → Add integration**, select **Annual Events** and complete setup. One integration entry manages the whole collection. Open **Annual Events** from the sidebar. The panel loads automatically.

## Adding and managing events

1. Choose **Add event**. Enter a name, month and day. Names can have up to 120 characters. Enter an optional year from 1 through 9999 to calculate age or years elapsed. The calendar needs a following day, so 31 December 9999 is excluded.
2. Choose a category or type a new one. Built-ins include Birthday, Anniversary, Pet, Memorial, Holiday, Work, Name day and Custom. A custom label can use up to 64 letters, digits, spaces, underscores or hyphens and must start with a letter, digit or underscore.
3. Choose a reminder schedule and visibility. Select **Save**. To get a phone notification, [set up an automation](#reminder-automations).
4. Select a name to open its details. To distinguish two people with the same name, check the date and category before selecting **Copy event ID**.

The overview shows **all enabled events**, independent of your filters. Today and the next period each show up to eight entries and their full count. Search matches names and categories, plus aliases and notes for administrators. Search ranks exact names and aliases first. Category filters ignore case and treat spaces and underscores alike. Add each alias in a separate field so a comma inside an alias stays intact.

Only administrators can change records. **Select events** supports bulk changes to enabled status, importance, individual sensors and Assist sharing. The page checkbox selects the current page. Changing filters clears the selection. If another tab changes an event you’re editing, review its current values and either load them or explicitly apply your edits. Applying your edits preserves other fields.

The panel follows the Home Assistant language and date settings. It includes English and German text and falls back to English for other languages.

<details>
<summary>Phone layout and event editor</summary>

<img src="docs/images/phone.png" width="270" alt="Annual Events on a narrow phone screen"> <img src="docs/images/editor.png" width="500" alt="Editing a date and choosing reminders in the Annual Events panel">

</details>

## Settings

Open **Settings → Devices & services → Annual Events → Configure**.

| Setting | Default | Effect |
| --- | --- | --- |
| Leap-day handling | 28 February | Observe 29 February on 28 February, 1 March or only in leap years. |
| Upcoming count period | 30 days | Count today through the next 1–3,660 days. The panel shows today separately. |
| Show Annual Events in the sidebar | On | Hiding the panel leaves stored dates, entities, actions and reminders active. |
| Advance notice days | 7 | Enter whole days from 1 to 366, such as `30, 7, 1`. Leave blank for no advance notices. |
| Daily occurrence check time | 09:00 | Use the Home Assistant local time zone. |
| Also emit on the event day | On | Fire a separate day-of event. |
| Expired reminders after downtime | Replay individually | Replay, skip or summarize past occurrences and advance notices that reached the event date. |

Each event can inherit the advance and day-of settings, use custom values or turn reminders off. Turning off reminders keeps the event in the calendar. Disabling an event excludes it from active results, the calendar, Assist, reminders and individual sensors.

## Home Assistant entities

| Entity | What it shows |
| --- | --- |
| `sensor.next_annual_event` | Next enabled date |
| `sensor.next_important_annual_event` | Next enabled date marked important |
| `sensor.next_annual_event_name` | Name of the next enabled event |
| `sensor.next_important_annual_event_name` | Name of the next enabled important event |
| `sensor.upcoming_annual_events` | Exact number of occurrences in the inclusive horizon |
| `calendar.annual_events` | Enabled events as all-day entries |

The date and name sensors include the event ID, date or name, category, days remaining, importance and occurrence number. You can use these values in a template.

```jinja
{{ states('sensor.next_annual_event_name') }}
{{ state_attr('sensor.next_annual_event_name', 'occurrence_date') }}
```

**Create individual sensor** adds a date sensor with a stable unique ID. Renaming the event preserves its identity. Turning off the sensor or disabling the record retains its registry entry. Deleting the record removes the individual sensor.

Dates follow Home Assistant’s configured time zone and leap-day policy. Without a starting year, the age is unknown. A date with a known year first appears in that year as occurrence zero. A birthday on 7 August 2000 is occurrence 26 on 7 August 2026. For same-day ties, the next event and the first upcoming event use the same normalized name and ID ordering.

## Reminder automations

Annual Events fires `annual_events_occurrence` on the Home Assistant event bus. Choose an automation to send a notification. **Manage** in the panel shows the last completed local date, pending items, retry state and whether catch-up reached its limit.

**Using a blueprint**

[Download the notification blueprint](blueprints/automation/annual_event_reminder.yaml) and save it under `config/blueprints/automation/annual_events/annual_event_reminder.yaml`. Reload automations and create an automation from **Annual Events reminder**. Choose a notification entity and whether to include advance notices, day-of notices or only important events. If your device provides a notification action without an entity, use the example below.

### Notify in advance

Replace `notify.notify` with your notification action. The queued automation handles multiple events arriving together. It recomputes calendar days when handling the event and drops expired advance notices.

```yaml
alias: Annual event advance reminder
mode: queued
max: 25
triggers:
  - trigger: event
    event_type: annual_events_occurrence
    event_data:
      trigger: advance
variables:
  remaining: >-
    {{ (as_datetime(trigger.event.data.occurrence_date).date() - now().date()).days }}
conditions:
  - condition: template
    value_template: "{{ remaining | int > 0 }}"
actions:
  - action: notify.notify
    data:
      title: Annual event reminder
      message: >-
        {{ trigger.event.data.name }} is in {{ remaining }}
        {{ 'day' if remaining | int == 1 else 'days' }}.
```

### Delivery details

In this example, the check for 7 September ran on 9 September after two days offline. The original seven-day notice now has five days left.

```yaml
event_id: 4df57b76-1f7b-4b6c-80cb-04abb8b8a719
name: Example birthday
category: birthday
occurrence_date: "2026-09-14"
occurrence_number: 30
important: true
trigger: advance
days_until: 7
advance_days: 7
scheduled_for: "2026-09-07"
days_remaining: 5
is_catch_up: true
delivery_id: "4df57b76-1f7b-4b6c-80cb-04abb8b8a719|2026-09-14|advance|7"
```

- **Timing** follows local calendar days. For a day-of reminder, `trigger` is `today`, `days_until` is zero and `advance_days` is absent. A negative `days_remaining` means the occurrence has passed. `is_catch_up` indicates a later local delivery date.
- **Startup and clock changes** use the most recent 31 due dates. Delivery waits for Home Assistant to finish starting. A skipped local trigger runs at the first valid minute after the gap. A repeated hour uses the same delivery key. A newly eligible event edited after the trigger can fire immediately.
- **Expired notices** include past occurrences and advance notices arriving on the event date. Replay emits the original events with the extra timing fields. Skip suppresses expired notices. Summary sends `annual_events_catch_up` with `scheduled_for`, `expired_count` and `delivery_id` for each missed check with expired notices. Future occurrences and current day-of notices still fire normally.
- **Retries** resume from the last successful check. If a record is disabled, deleted, moved or no longer due before dispatch, the old reminder is dropped. An interrupted write raises a repair issue and retries after a minute.
- **Duplicates** are possible if Home Assistant stops between dispatch and the final storage acknowledgement. Use `delivery_id` as a deduplication key when repeats matter. Dispatch records an event sent to the bus. An automation or provider can still fail independently.

## Actions

Call these actions from a script or automation. Use `response_variable` to keep a result for the following steps. User-initiated writes require an administrator. Local automation calls without a user context are supported.

| Action | Result |
| --- | --- |
| `annual_events.create_event` | A new event with a stable `id` |
| `annual_events.update_event` | The event with only the supplied fields changed |
| `annual_events.delete_event` | `deleted` and `event_id` |
| `annual_events.search` | Ranked summaries in `events`, up to 100 |
| `annual_events.get_upcoming` | Occurrences from today through `days`, up to 100 |
| `annual_events.get_between` | Inclusive local dates, up to 3,660 days apart and 5,000 results |
| `annual_events.get_next` | A single `event`, or `null` if none matches |
| `annual_events.get_for_date` | Occurrences on one local date, up to 5,000 |

List responses include `count` for rows returned and `has_more` when additional rows exist. Narrow the date range or category to retrieve smaller sets. Counts on sensors, calendar expansion and scheduled deliveries are independent of these limits.

### Create an event

```yaml
action: annual_events.create_event
data:
  name: John's birthday
  month: 8
  day: 7
  category: birthday
  aliases:
    - John
  important: true
  enabled: true
  expose_entity: true
  expose_year: false
  share_with_assist: false
response_variable: created_event
```

### Find an ID and update a record

Use **Copy event ID** in the panel, `created_event.event.id` from the previous action, the `id` on a search result or `event_id` on a dated occurrence. Check the date and category before choosing a match.

```yaml
action: annual_events.search
data:
  query: John
  category: birthday
response_variable: matches
```

```yaml
action: annual_events.update_event
data:
  event_id: "{{ created_event.event.id }}"
  expected_updated_at: "{{ created_event.event.updated_at }}"
  proactive_mode: custom
  proactive_advance_days: [14, 7, 1]
  proactive_day_of: true
response_variable: updated_event
```

Both `update_event` and `delete_event` accept an optional `expected_updated_at` timestamp to prevent a stale edit. A conflict requires a fresh review. Omit the timestamp only for unconditional changes. Use `null` to clear an optional year, icon or note, and `[]` to clear aliases. Use `"off"` to disable reminders on one event.

### Get upcoming events

```yaml
action: annual_events.get_upcoming
data:
  days: 30
  limit: 10
response_variable: upcoming_events
```

### Get events between two dates

```yaml
action: annual_events.get_between
data:
  start: "2026-12-01"
  end: "2027-01-10"
  important_only: true
  limit: 100
response_variable: annual_events_result
```

For a single matching event queried on 2 November 2026, the full response would be as follows.

```yaml
count: 1
has_more: false
occurrences:
  - event_id: 4df57b76-1f7b-4b6c-80cb-04abb8b8a719
    name: Example birthday
    category: birthday
    occurrence_date: "2026-12-14"
    occurrence_number: 30
    important: true
    days_until: 42
```

### Get the next event

```yaml
action: annual_events.get_next
data:
  category: birthday
  important_only: true
response_variable: next_event
```

### Get events for one date

```yaml
action: annual_events.get_for_date
data:
  date: "2026-09-14"
  important_only: false
response_variable: events_on_date
```

## More automation examples

### Notify when the next important event is seven days away

```yaml
alias: Important annual event in seven days
triggers:
  - trigger: time
    at: "09:00:00"

conditions:
  - condition: template
    value_template: >-
      {{ state_attr('sensor.next_important_annual_event', 'days_until') == 7 }}

actions:
  - action: notify.notify
    data:
      title: Annual event reminder
      message: >-
        {{ state_attr('sensor.next_important_annual_event', 'name') }}
        is in seven days.
```

Use the event-triggered automation above for multiple reminders on the same day.

### Notify on the day of an individually exposed event

Use the entity ID of your own individual event sensor.

```yaml
alias: Birthday this morning
triggers:
  - trigger: time
    at: "08:00:00"

conditions:
  - condition: template
    value_template: >-
      {{ states('sensor.mums_birthday') == now().date().isoformat() }}

actions:
  - action: notify.notify
    data:
      message: "Mum's birthday is today."
```


### Announce the next event

Replace the TTS and media player entities with your own. This script ends quietly when there is no match and can find a leap-day event more than a year away.

```yaml
sequence:
  - action: annual_events.get_next
    response_variable: result
  - condition: template
    value_template: "{{ result.event is not none }}"
  - action: tts.speak
    target:
      entity_id: tts.home_assistant_cloud
    data:
      media_player_entity_id: media_player.kitchen
      message: >-
        The next annual event is {{ result.event.name }}
        on {{ result.event.occurrence_date }}.
```

## Voice and LLM access

On Home Assistant 2026.8 and later, turn on **Share with Assist** for each event you want a compatible assistant to find. Both existing and new records default to unshared. These read-only tools are contributed to the Assist API while the integration is loaded.

| Tool | Example question |
| --- | --- |
| `annual_events__search_annual_events` | “How old will Alex be on their next birthday?” |
| `annual_events__get_upcoming_annual_events` | “Which important dates are coming up?” |
| `annual_events__get_annual_events_between` | “What happens between 1 December and 10 January?” |

The tools match aliases for shared records but never return the alias list or notes. They can provide event names, categories, IDs, dates, days remaining and occurrence numbers. Your configured assistant may send the result to an external model. Home Assistant entity exposure is separate. Review calendar and sensor exposure in your assistant settings too.

## Privacy and storage

Annual Events writes to Home Assistant’s local storage and sends no analytics. Treat event names, dates, categories and ages as household information. You can infer an original year from the date and age.

| Audience | Information available |
| --- | --- |
| Administrators | Full editor, notes, alias search, disabled records, settings and exports |
| Signed-in readers | Summaries and IDs for enabled events, category and name search, dates, ages and important status |
| Actions | Queries return summaries. Administrators and system calls can also search aliases and disabled records. Mutation responses may contain the full record. |
| Entities and event bus | Event details and occurrence numbers. Individual sensors include the raw year only when selected. Notes and aliases are omitted. |
| Diagnostics | Options, last check date, delivery health and aggregate counts. Custom categories are combined under `other`. |

Backups, downloaded JSON, action inputs, automation traces and historical Home Assistant records can contain personal details. Removing a field now does not erase older copies. Protect these files and avoid storing sensitive information in notes.

### Backup, import and removal

- Choose **Manage → Download JSON backup** for a portable file with IDs, notes, aliases, reminder overrides and sharing choices. Use a Home Assistant backup for integration settings, entity customizations and delivery history.
- Exports preserve older names over 120 characters and dates of 31 December 9999. A warning identifies these records by their position in the file, starting at 1 (`review_before_import`). Shorten the names or correct the dates before importing them into a new collection. Keep the original file safe.
- Choose a JSON export, select how to handle matching IDs and click **Preview import**. Check the add, update, skip, Assist and sensor counts before importing. The default keeps existing IDs unchanged. Replacement updates matching records, preserves creation time and records a fresh edit timestamp. Names can repeat. Duplicate IDs within the file and malformed records reject the entire import. Records absent from the file are always retained.
- Imported enabled records can trigger reminders. A fresh home without their delivery history may send a reminder already sent elsewhere.
- Removing the integration retains the local collection and reminder history for re-addition. To clear them intentionally, first download a backup, then choose **Manage → Erase local events and history**, enter `ERASE` and confirm. This clears event and reminder contents, retaining only the empty storage structure and collection identity. It does not erase Home Assistant history, exports or older backups.

### Recovering damaged storage

1. Stop editing and check **Settings → System → Repairs**. If a save could not be verified, reload the integration and check for the change before trying again. If only some rows are valid, the collection is read-only and reminders are paused. An unreadable or missing established collection blocks setup.
2. Preserve the current files, any `.corrupt.*` copies and your most recent Home Assistant backup. Check disk space and permissions before restoring.
3. Restore a known good Home Assistant backup. For a selective file restore, stop Home Assistant first. Keep `.storage/annual_events.events`, `.storage/annual_events.collection` and `.storage/annual_events.deliveries.<owner>` from the same snapshot. The owner is the collection’s retained original entry ID. Backups from 1.2.1 predate the collection identity file.
4. Start Home Assistant and check the event count, custom sensor labels and reminder status. Compare newer records with the preserved copies before merging them. Restoring old reminder history can repeat later deliveries.

Never edit live `.storage` files. Annual Events verifies atomic writes before acknowledging saves. If a browser loses its connection mid-save, refresh and check whether the event was saved before creating another copy.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Sidebar entry missing | Enable **Show Annual Events in the sidebar**, reload the integration and refresh the browser. |
| Individual sensor unavailable | Confirm both **Enabled** and **Create individual sensor** are selected. |
| No notification | Check **Manage**, the integration time zone, the event’s schedule and your automation trace. A dispatched event needs a listening automation. |
| Age missing or leap date unexpected | Check the original year and leap-day policy. |
| Unknown event ID | Open the event and choose **Copy event ID**. Use `id` for a record and `event_id` on an occurrence. |
| Saved but unable to refresh | **Retry** only reads the list. It does not resend the change. |

## Development

The build-free panel communicates with authenticated Home Assistant WebSocket commands under `annual_events/`. Reads include `settings`, `overview`, `list`, `get`, `search`, `upcoming` and `between`. The `subscribe` command sends invalidation signals without personal data. Only administrators can call `create`, `update`, `delete`, `bulk`, `export`, `import` or `erase`. Use the same `revision` for all pages in a snapshot and compare `local_date` across list and overview.

Use Python 3.14 on Linux and Node.js 24. The development extra pins the reference Core and its matching test dependencies.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install ".[dev]"
python -m pip check
ruff format --check .
ruff check .
for module in custom_components/annual_events/frontend/*.js; do node --check "$module" || exit 1; done
mypy custom_components/annual_events
python -m pytest --cov=custom_components.annual_events --cov-report=term-missing
```

[CI](.github/workflows/ci.yml) also runs minimum and newer Core tests, hassfest, HACS validation and [live browser checks](tests_live/README.md). Live checks use a separate environment because the test plugin may lag Core releases.

## Current limitations

JSON transfers cover Annual Events records only. CSV, ICS, vCard and external holiday providers are outside this integration. The panel, configuration forms and action descriptions include English and German. Other languages fall back to English.

## License

MIT. See [LICENSE](LICENSE).
