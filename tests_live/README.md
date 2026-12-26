# Live integration tests

These checks run a **temporary Home Assistant home** with its real frontend, Recorder, automation engine and Assist API. They create synthetic annual events, sign in as local test users, exercise the panel and discard the home. No existing Home Assistant URL, token or personal database is required. The server binds to an ephemeral IPv4 loopback port. Playwright blocks external page requests and service workers.

## Run locally

Use Linux with Python 3.14. Run from the repository root in an environment separate from the development extra. The live version of Core is newer than the one required by the pytest plugin.

```bash
python -m venv .venv-live
source .venv-live/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements/live.txt
python -m pip check
python -m playwright install --with-deps chromium firefox webkit

python -m tests_live.run --storage
python -m tests_live.run --corrupt
python -m tests_live.run --engine chromium
python -m tests_live.run --engine firefox
python -m tests_live.run --engine webkit
```

Pick a single browser for a faster development cycle. System dependency installation may require elevated privileges. Use `--output PATH` to choose a screenshot directory. The default is `test-results/`. The test runner never uses credentials from the environment. The test home is configured for UTC. Avoid running across midnight UTC because the sample data is relative to the start date.

## What the checks verify

| Command | Coverage |
| --- | --- |
| `python -m tests_live.run` | Start after the daily trigger. A real automation hears the event once. Open and submit Configure over HTTP, verify calendar and sensor state, call all three Assist tools with minimal input, reload and unload. |
| `--storage` | Use real files and inject two failed write paths. Overlap a paused write and a config-entry reload. Check the atomic replacement, private permissions and missing or restored delivery ledger. |
| `--corrupt` | Start twice with a deliberately broken collection. Verify quarantine and refuse to create a writable empty replacement. |
| `--engine` | Run the standard Core checks and open the actual sidebar panel. Check search, keyboard navigation, error focus, failed saves, two clients, sharing, stale edits and deletes, backup preview, typed erase and restore, paging, mobile layouts, date formats and light and dark themes. |
| `tests_live/timing.py` | Delay selected responses or simulate a failed list refresh in the test page. Exercise reconnect and a simulated local-date rollover with an open draft. Verify that Retry never resubmits a successful write. |

Errors from the simulated editor write, storage failures and quarantine are intentional. A passing run exits with status zero and logs `Passed live checks`. A failing browser run also attempts to save a screenshot. Logs and screenshots are local. CI runs all three engines independently on pull requests.

The browser checks use headless desktop engines at multiple widths. These tests do not exercise physical phones, screen readers, external notification delivery or a cloud model.

## Other test environments

Use the [development setup](../README.md#development) for the reference pytest suite. To check a different Core version, create another fresh virtual environment, install `requirements/core-7.txt`, `requirements/core-9.txt` or `requirements/core-10.txt`, then run `python -m pip check` and `python -m pytest -rs`. The optional Assist module is skipped when the host does not provide it. Change the Core, frontend, pytest plugin and related constraints together when updating the matrix.

Run `python -m pytest tests/benchmark_panel.py --log-cli-level=INFO` in the reference environment for local latency samples. It uses 100, 500, 2,000 and 5,000 synthetic records, a mock WebSocket sink and memory storage. Each row reports the first sample and the median and 95th percentile of the following 20 calls. The combined panel measurement follows list and search. Treat these numbers as comparative measurements on the same machine. They exclude transport, disk and rendering time.
