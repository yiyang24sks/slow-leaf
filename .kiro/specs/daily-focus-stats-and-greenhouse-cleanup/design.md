# Design Document: Daily Focus Stats and Greenhouse Cleanup

## Overview

This design covers two changes to the Slow Leaf desktop app. Both are described in `requirements.md`, which is approved and not changed by this document.

1. **Remove the Rare_Rate_Statistic.** The "Rare rate" tile in `#ghStats` is deleted from `web/app.js` (`renderGreenhouse`, around line 347). The Plants_Grown_Count and Rare_Count tiles stay. The rare roll, the golden chance mechanic, and rare plant forms are not touched (Req 1.3, 1.4, 1.5).

2. **Record and show daily Focus_Time.** While the Engine is in Growing_Mode, it adds real elapsed seconds to a per-day total keyed by the computer's local date. Totals are saved in `state.json` and never pruned. The Greenhouse_Panel shows today's total in the summary row, in the tile slot the rare-rate tile used to occupy, and shows the 7 most recent Local_Days in a list below the summary row.

Focus_Time counts real seconds. The `--speed` multiplier is not applied to it. Growth still uses the speed multiplier, as it does today. Focus recording does not change any growth, stress, golden chance, or rare value (Req 2.10).

Out of scope: placing plants on screen, shelves, and greenhouse visual redesign.

### Confirmed decisions (from the requester)

- Focus_Time is counted in real seconds and excludes the speed multiplier (Req 2.3).
- Growing_Mode time counts even when the selected plant is complete and waiting for harvest.
- Up to 25 seconds of Focus_Time may be lost on an unexpected exit (Req 2.7). This follows from the 20-second save interval in `Engine.run`.
- Stats appear in the greenhouse panel, in the slot the rare-rate tile occupied.

## Architecture

The app has three layers. Focus recording adds one accumulator inside the Engine. The existing Bridge already serialises `Engine.snapshot()` for `/api/state`, so the Bridge needs no new endpoint. The web UI already polls `/api/state` every second (`setInterval(refresh, 1000)`), so the displayed focus updates within about 1 second, which meets the 5-second bound in Req 3.5.

```mermaid
flowchart LR
    Det[Detector<br/>detect.py] -->|last activity times| Tick[Engine.tick<br/>engine.py]
    Tick -->|Growing_Mode: add real dt to focus of today| Focus[(Engine.focus<br/>date -> seconds)]
    Run[Engine.run loop<br/>1 s] -->|every 20 s| Save[Engine.save]
    Focus --> Save --> File[(state.json)]
    File -->|Engine.load| Focus
    Focus --> Summ[Engine.focus_summary<br/>7 days, zero filled]
    Summ --> Snap[Engine.snapshot<br/>key 'focus']
    Snap -->|GET /api/state, app.py Bridge| Poll[web/app.js refresh<br/>every 1 s]
    Poll --> Render[render -> renderGhStats / renderGhDays]
```

## Components and Interfaces

### Engine (`engine.py`)

| Item | Kind | Change | Requirements |
|---|---|---|---|
| `FOCUS_DATE_RE` | module constant | Regex `^\d{4}-\d{2}-\d{2}$` for stored date keys. | 2.9 |
| `clean_focus(raw)` | module function | Returns a new dict of valid `{date: seconds}` entries from a raw JSON value. Invalid entries are dropped. | 2.9 |
| `format_focus(seconds)` | module function | Returns `"H h M min"` with minutes rounded down. Zero gives `"0 h 0 min"`. | 3.1, 3.3, 3.4 |
| `Engine.focus` | attribute | `dict[str, float]`, the per-day totals. Set in `__init__` to `{}`. | 2.1, 2.6 |
| `Engine._add_focus(seconds, now)` | method | Adds `seconds` to the key for the local date of `now`. Ignores values that are not finite or are `<= 0`. Called under `self.lock`. | 2.1, 2.5, 2.11 |
| `Engine.tick(dt, now)` | method (changed) | In the `elif self.idle <= grace:` branch (Growing_Mode), call `self._add_focus(dt, now)`. `dt` is the real step, not `g = dt * self.speed`. The rest of the branch is unchanged. | 2.1, 2.2, 2.3, 2.10 |
| `Engine._maybe_save(now)` | method (extracted) | Moves the save-throttle check out of `run()` so it can be tested with a fake clock. Saves when `now - self._last_save > 20`. Behaviour is the same as before. | 2.7 |
| `Engine.run()` | method (changed) | Calls `self._maybe_save(now)` instead of the inline check. | 2.7 |
| `Engine.focus_summary(now)` | method | Returns the 7-day window ending at the local date of `now`, oldest first, zero filled. | 3.2, 3.3 |
| `Engine.load()` | method (changed) | Sets `self.focus = clean_focus(data.get("focus"))`. | 2.6, 2.9 |
| `Engine.save()` | method (changed) | Writes `"focus": dict(self.focus)`, copied under the lock. Values are stored unrounded, so the round trip is exact. | 2.6 |
| `Engine.snapshot()` | method (changed) | Adds the `"focus"` key, built from `focus_summary(now)`. | 3.1, 3.2, 3.5 |
| `Engine._rates()` | method | **Unchanged.** It returns growth per second of `grow_hours * 3600`. See "Conflicts" below. | 2.10 |

Local date keys come from `datetime.date.fromtimestamp(now).isoformat()`. This uses the computer's local time zone, which matches the Local_Day definition in the glossary. The date is taken from `now`, the end of the step, so a step that crosses midnight is credited to the day it ends in (Req 2.5).

`tick()` is the only writer of `self.focus` during a run. `_add_focus` runs inside `tick`'s `with self.lock:` block, and `save`/`snapshot` read `self.focus` under the same lock. This keeps the Save_Interval thread and the HTTP handler threads from racing.

### Bridge (`app.py`)

No code change. `/api/state` already returns `engine.snapshot()` as JSON, so the new `"focus"` key reaches the UI automatically. `/api/collection` and the POST endpoints are unchanged.

### Web UI (`web/index.html`, `web/app.js`, `web/style.css`)

| Item | Change | Requirements |
|---|---|---|
| `web/app.js` `renderGreenhouse()` (line ~347) | Remove the `Rare rate` tile. Move the summary-row markup into `renderGhStats()`. | 1.1, 1.2 |
| `web/app.js` `renderGhStats()` (new) | Writes three tiles into `#ghStats`: "Plants grown" (count), "Rare" (count), and "Focus today" (`S.focus.today.label`). Reads `S` from the 1 s poll. | 1.1, 3.1 |
| `web/app.js` `renderGhDays()` (new) | Writes one row per entry of `S.focus.days` into `#ghDays`. Each row shows the date label and `label`. Order is oldest to newest, as the server sends it. | 3.2, 3.3 |
| `web/app.js` `render()` (changed) | When `#greenhouse` is not hidden, calls `renderGhStats()` and `renderGhDays()` on every poll. | 3.5 |
| `web/app.js` `renderGreenhouse()` | Still rebuilds the grid and filters. It calls `renderGhStats()` so the summary row stays in step with the grid. | 1.1 |
| `web/index.html` | Adds `<div class="gh-days" id="ghDays"></div>` directly after `#ghStats` inside `#ghList`. | 3.2 |
| `web/style.css` | Adds `.gh-days` rules that reuse the existing `.gh-stats` tile look. No visual redesign. | 3.2 |

The "Focus today" tile and the day list use the server-formatted `label` strings. The UI does no time arithmetic, so the server's local date and the UI's local date cannot disagree around midnight. Formatting is tested in Python (see Testing Strategy).

The 1-second poll renders the greenhouse summary only while `#greenhouse` is open. Otherwise the poll does no extra work.

## Data Models

### state.json (changed)

A new top-level key `focus` is added next to the existing keys (`settings`, `plants`, `pots_done`, `collection`, `display`, `next_id`).

```json
{
  "settings": { "...": "unchanged" },
  "plants": { "...": "unchanged" },
  "pots_done": 3,
  "collection": [],
  "display": null,
  "next_id": 4,
  "focus": {
    "2025-06-01": 3725.418,
    "2025-06-02": 912.0
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `focus` | object | Map from Local_Day to total Focus_Time. |
| key | string `YYYY-MM-DD` | A real calendar date in the computer's local time zone. |
| value | number, seconds | Real Focus_Time recorded that day. Must be finite and `>= 0`. |

Rules:
- A missing day is the same as a total of zero.
- No entry is ever removed automatically (Req 2.8). The map grows by at most one entry per day. At roughly 30 bytes per entry, ten years of use stays under about 110 KB.
- A file that has no `focus` key loads as `{}`. Existing state files therefore load without migration.
- `clean_focus` drops any entry whose key is not a valid date, whose value is missing, not a number, a boolean, negative, NaN, or infinite (Req 2.9). Valid entries are kept.

### Engine snapshot, `focus` key (new, returned by `/api/state`)

```json
"focus": {
  "today": { "seconds": 3725.4, "label": "1 h 2 min" },
  "days": [
    { "date": "2025-05-29", "seconds": 0.0,    "label": "0 h 0 min" },
    { "date": "2025-05-30", "seconds": 120.0,  "label": "0 h 2 min" },
    { "date": "2025-05-31", "seconds": 0.0,    "label": "0 h 0 min" },
    { "date": "2025-06-01", "seconds": 3600.0, "label": "1 h 0 min" },
    { "date": "2025-06-02", "seconds": 912.0,  "label": "0 h 15 min" },
    { "date": "2025-06-03", "seconds": 0.0,    "label": "0 h 0 min" },
    { "date": "2025-06-04", "seconds": 3725.4, "label": "1 h 2 min" }
  ]
}
```

- `days` always has exactly 7 entries, consecutive dates, oldest first. The last entry is the current Local_Day, and its value equals `today`.
- `label` comes from `format_focus(seconds)`.
- `seconds` is the raw real-second total, sent for completeness. The UI shows only `label`.

### Engine in-memory state (new)

| Attribute | Type | Notes |
|---|---|---|
| `Engine.focus` | `dict[str, float]` | Written by `tick` through `_add_focus`, read by `save`, `snapshot`, and `focus_summary`. Guarded by `Engine.lock`. |

No other Engine attribute changes. `pot["active"]` is unchanged. It accumulates speed-multiplied time for the plant and is a different quantity from Focus_Time (see Conflicts).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Randomised property testing applies here. Focus recording is pure logic with a clear input and output: a sequence of time steps, a focus map, and a serialised state. The properties below are universal statements over that input space. The UI rendering and the rare-rate removal are not covered by properties. They are covered by example and structural tests (see Testing Strategy).

The prework analysis merged several criteria. Req 2.1 and 2.3 form Property 1. Req 2.4 and 2.5 form Property 3. Req 2.8 and 2.11 form Property 6. Req 3.1 and 3.4 form Property 10. Req 3.3 is part of Property 9.

### Property 1: Growing steps add their real duration regardless of speed

*For any* speed factor greater than zero and any sequence of non-negative step durations `dt_i`, where every step is in Growing_Mode, the Focus_Time total of the current Local_Day after the sequence equals the sum of the `dt_i`. The total does not depend on the speed factor.

**Validates: Requirements 2.1, 2.3**

### Property 2: Break and wilting steps leave focus totals unchanged

*For any* sequence of time steps in which every step is in Break_Mode or Wilting_Mode, the `focus` map of the Engine is identical before and after the sequence.

**Validates: Requirements 2.2**

### Property 3: Each step is credited to the day it ends in

*For any* timeline of Growing_Mode steps whose end times cross one or more local midnights, each step's `dt` is added to the Local_Day of that step's end time. Totals for days that are already complete do not change when a later day begins.

**Validates: Requirements 2.4, 2.5**

### Property 4: Focus totals survive a save and load round trip

*For any* valid focus map (keys are `YYYY-MM-DD` dates, values are finite non-negative numbers), writing the map to a state file with `Engine.save` and then loading it into a new `Engine` gives a `focus` map equal to the original.

**Validates: Requirements 2.6**

### Property 5: Invalid stored totals are dropped and valid totals are kept

*For any* raw `focus` value, `clean_focus` returns exactly the entries whose key is a valid date and whose value is a finite, non-negative, non-boolean number. Every other entry (missing, string, boolean, negative, NaN, infinite, or invalid key) is dropped, and no valid entry is changed.

**Validates: Requirements 2.9**

### Property 6: Focus totals are never removed and never decrease

*For any* sequence of ticks, including ticks with negative `dt` (clock moved backward), save and load cycles, and snapshots, every date recorded before an operation is still recorded after it, and no total decreases. Every total is non-negative.

**Validates: Requirements 2.8, 2.11**

### Property 7: Focus recording does not change plant state

*For any* sequence of ticks, two engines that start from the same state and receive the same ticks end with the same plant fields (`growth`, `stress`, `phase`, `bonus`, `rare`, `variant`, `active`), where one engine records Focus_Time and the other has `_add_focus` replaced by a no-op.

**Validates: Requirements 2.10**

### Property 8: Unsaved Focus_Time never exceeds 25 seconds

*For any* sequence of 1-second ticks on a fake clock, where each tick is followed by `_maybe_save(now)`, the Focus_Time that has been recorded but not yet saved never exceeds 25 seconds at any instant.

**Validates: Requirements 2.7**

### Property 9: The 7-day window is consecutive and ends today with zero fill

*For any* focus map and any timestamp `now`, `focus_summary(now)` returns exactly 7 entries. Their dates are consecutive and ascending, and the last date is the local date of `now`. For every date, `seconds` equals the stored total, or `0.0` when the date is not in the map, and `label` equals `format_focus(seconds)`, so missing days show `0 h 0 min`.

**Validates: Requirements 3.2, 3.3**

### Property 10: Displayed Focus_Time is whole minutes in H h M min form

*For any* finite non-negative number of seconds `s`, `format_focus(s)` matches `^\d+ h \d+ min$`, the minute part is in the range 0 to 59, and `hours * 60 + minutes` equals `floor(s / 60)`. Values just below a whole-minute boundary round down.

**Validates: Requirements 3.1, 3.4**

## Error Handling

| Situation | Behaviour | Requirement |
|---|---|---|
| `focus` key missing from `state.json` | `clean_focus(None)` returns `{}`. Existing files load unchanged. | 2.6, 2.9 |
| Individual focus value is missing, a string, a boolean, negative, NaN, or infinite | `clean_focus` drops that day. Other days are kept. The day then reads as zero. | 2.9 |
| Focus key is not a valid `YYYY-MM-DD` date | `clean_focus` drops the entry. | 2.9 |
| Clock moves backward (`dt < 0`) | `run()` already clamps `dt` to `>= 0`. `_add_focus` also ignores values `<= 0`, so no negative total is added. | 2.11 |
| Step is not finite, or `now` is not finite | `_add_focus` ignores the step. | 2.11 |
| Step crosses local midnight | The step is credited to `date.fromtimestamp(now)`, the day in which it ends. | 2.5 |
| App exits unexpectedly | Up to one Save_Interval (20 s) of focus is lost, plus at most one tick. That stays within the 25 s bound. A clean exit calls `Engine.stop()`, which saves. | 2.7 |
| `save()` fails with `OSError` | The existing code ignores the error. Focus accrued since the last successful save is lost. This is the existing behaviour for all state and is recorded under Conflicts. | 2.7 |
| `state.json` is unreadable (not valid JSON) | `load()` renames the file to `state.json.bad-<YYYYmmdd-HHMMSS>` before returning, so no later save can overwrite it. The app then starts from defaults, and the original data stays on disk for manual recovery. | 2.8 |
| Concurrent access from the HTTP handler and the run loop | `_add_focus`, `save`, `snapshot`, and `focus_summary` all run under `Engine.lock` (RLock). Reads copy the map. | 2.6, 3.5 |
| `/api/state` request fails in the UI | `refresh()` already shows "Not connected". The focus tiles keep their last values. | 3.5 |
| Stored total is very large | No cap is applied. Totals are floats, so a value grows without an error. | 2.8 |

## Testing Strategy

### Test layout and tooling

- Tests go in `tests/` at the repository root. No test directory exists today.
- Runner: `python -m unittest discover -s tests` (standard library, no new dependency for example tests).
- Property tests use **Hypothesis**, which is not in `requirements.txt` or `.venv` today. Adding it to a new `requirements-dev.txt` is an assumption this design makes. If the user declines, the property tests can run as seeded `random` loops with the same assertions, at a cost in shrinking.
- Each property test runs at least 100 examples (`@settings(max_examples=100)`). Each test carries a comment tag in the form `**Feature: daily-focus-stats-and-greenhouse-cleanup, Property N: <title>**`.
- Node is not installed, so there is no JavaScript test runner. Time formatting and day windows are therefore tested in Python (`format_focus`, `focus_summary`). The UI only displays the strings it receives.

### Property-based tests (Python, Hypothesis)

Each property above has one test in `tests/test_focus_properties.py`:

| Property | Test subject | Generators |
|---|---|---|
| 1 Growing steps add real dt | `Engine.tick` on Growing_Mode steps with a fake clock | list of non-negative floats for dt, speed in [0.5, 120] |
| 2 Break and wilting unchanged | `Engine.tick` with `brk` set, or idle beyond grace | mixed break and idle steps |
| 3 Day assignment by end time | `Engine.tick` with timelines crossing midnight | start times within a few days, dt values that cross boundaries |
| 4 Save/load round trip | `Engine.save`, `Engine.load` on a temp path | dict of valid dates to non-negative finite floats |
| 5 clean_focus validity | `clean_focus` | dicts mixing valid and invalid keys and values (None, str, bool, negative, NaN, inf) |
| 6 Never removed, never decrease | `tick`, `save`, `load`, `snapshot` in random order | operation sequences, dt including negatives |
| 7 Plant state unchanged | two engines, one with `_add_focus` replaced by a no-op | random tick sequences with modes |
| 8 Unsaved focus at most 25 s | `tick` then `_maybe_save` with fake `now` | 1-second tick sequences with random gaps |
| 9 7-day window | `focus_summary` | random maps, random `now` values across year boundaries |
| 10 Whole-minute format | `format_focus` | non-negative floats, including values near 60-second boundaries |

Property 7 uses a metamorphic setup: it compares two engines rather than checking an absolute value. This avoids copying the growth formula into the test.

### Example and structural tests

| Requirement | Test | Type |
|---|---|---|
| 1.1, 1.2 | `tests/test_greenhouse_static.py` reads `web/index.html` and `web/app.js` and asserts that "Rare rate" is absent and that "Plants grown" and "Rare" are present in the summary markup. | EXAMPLE |
| 1.3 | Seeded example drives `tick` to 100% growth and checks the phase becomes `complete` with `rare` set only from the RARE_CHANCE roll. | EXAMPLE |
| 1.4 | Example: a completed plant in `bonus` phase receives `BONUS_SECONDS` of Growing_Mode dt and becomes rare. | EXAMPLE |
| 1.5 | No new test. `web/plants.js` is not edited. | SMOKE |
| 2.7 | Covered by Property 8. Plus an example that `run()` calls `_maybe_save` and that the 20 s threshold is unchanged. | EXAMPLE |
| 3.5 | `tests/test_greenhouse_static.py` asserts that `setInterval(refresh, 1000)` is present and that `render()` calls `renderGhStats` when `#greenhouse` is open. The 5 s bound is met by structure. End-to-end timing is not automated. | INTEGRATION (structural) |

Unit tests stay few. The properties handle input coverage. Example tests cover the fixed behaviour of 1.3, 1.4, and the static UI checks.

### Checkpoints

After the engine work (tasks 2 to 4), run the Python test suite and confirm it passes. The UI changes (tasks 5 and 6) are checked by the static test. Manual visual review is left to the user.

## Conflicts and Open Questions

These points come from comparing `requirements.md` with the existing code. Each one either changes the design or needs the user to decide.

1. **Name collision with "focus" in the UI.** `web/app.js` line ~513 shows "Grown with X of focus" using `pot.active`. `pot.active` adds the speed-multiplied `g = dt * speed`. Focus_Time adds the real `dt`. At `--speed 60` the two numbers differ by about 60 times. This design leaves the existing text unchanged, since it is outside scope. The user should decide whether to rename that text or keep it.

2. **The rate formula in the request does not match the code literally.** The request describes the growing rate as "1 / grow_hours per real second". The code in `Engine._rates()` is `1 / (grow_hours * 3600)` per second. The literal form would be 3600 times faster. This design keeps the code formula, so a 1-hour target takes 1 real hour of focus at speed 1. At `--speed 60`, growth runs 60 times faster than real focus, as the Speed_Setting already does. `_rates()` is not changed.

3. **Time format conflicts with the existing helper.** Req 3.1 says "matching the time format used elsewhere in the app". The existing `fmtDur` in `web/app.js` prints `N s` under a minute and `N min` under an hour. Req 3.1 and 3.3 require the `H h M min` form, including `0 h 0 min`. This design uses a new `format_focus` for focus only. `fmtDur` is not changed.

4. **Layout of the stats.** The request says the stats go "where the removed rare-rate tile was". Req 3.2 needs 7 days, which one tile cannot show. This design puts "Focus today" in the third tile slot, and the 7-day list sits directly below the summary row.

5. **Unreadable state file.** `Engine.load` renames an unreadable `state.json` to `state.json.bad-<timestamp>` before returning. This keeps the data, so the next save cannot erase it. This also protects plants and the collection, which previously were overwritten.

6. **Save failures lose focus.** `save()` ignores `OSError`. Req 2.7 limits loss to 25 seconds only when saves succeed. Focus accrued during a failing period is lost on exit. This is existing behaviour and is not changed here.

7. **Test tooling is not present.** There is no `tests/` directory. Hypothesis is not installed, and Node is not installed. This design assumes Hypothesis as a dev-only dependency. The user should confirm it, or accept seeded `random` loops instead.

8. **Requirement 3.5 is structural, not measured.** The 1 second poll and the render-while-open rule meet the 5 second bound by design. No automated test measures the time from a change to the display.
