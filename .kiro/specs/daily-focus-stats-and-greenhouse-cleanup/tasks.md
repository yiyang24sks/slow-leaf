# Implementation Plan: Daily Focus Stats and Greenhouse Cleanup

## Overview

The work runs in four parts. First, the rare-rate tile is removed from the greenhouse summary. Second, the Engine records real Focus_Time per Local_Day during Growing_Mode, and that total is saved in `state.json` with no pruning. Third, the totals are exposed through the engine snapshot and shown as a "Focus today" tile plus a 7-day list in the greenhouse panel. Property-based tests (Hypothesis) cover the accumulation, persistence, and window logic. Example and static tests cover the fixed UI behaviour.

Language: Python for `engine.py` and the tests, JavaScript for `web/app.js`. The design names concrete files and functions, so no language choice is needed.

## Tasks

- [x] 1. Set up test support
  - [x] 1.1 Create the test harness files
    - Create `requirements-dev.txt` with `hypothesis` as the only entry.
    - Create `tests/helpers.py` with `make_engine(path, speed)` that builds an `Engine` on a temp state file with a `FakeDetector`, and a `drive(engine, steps, start)` helper that calls `engine.tick(dt, now)` with a fake clock.
    - _Requirements: 2.1 to 2.11, 3.1 to 3.4 (test support for all properties)_

- [x] 2. Remove the rare-rate tile from the greenhouse summary
  - [x] 2.1 Remove the Rare rate tile
    - In `web/app.js` `renderGreenhouse()` (around line 347), delete the third tile that shows `Rare rate`.
    - Move the summary markup into a new `renderGhStats()` function that writes "Plants grown" and "Rare" tiles into `#ghStats`. `renderGreenhouse()` calls it.
    - Do not change the rare roll, the golden chance, or the rare plant forms.
    - _Requirements: 1.1, 1.2_

  - [ ]* 2.2 Write static test for the summary row
    - Create `tests/test_greenhouse_static.py`. It reads `web/app.js` and `web/index.html` and asserts that the text "Rare rate" is absent and that "Plants grown" and "Rare" are in `renderGhStats`.
    - _Requirements: 1.1, 1.2_

- [x] 3. Add focus helpers and accumulation to the Engine
  - [x] 3.1 Add focus helper functions to `engine.py`
    - Add `FOCUS_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")`.
    - Add `clean_focus(raw)`: returns a dict of `{date: float}` entries. Keep only entries whose key matches the regex and parses with `datetime.date.fromisoformat`, and whose value is a finite, non-negative int or float (not bool). Return `{}` for non-dict input.
    - Add `format_focus(seconds)`: returns `"H h M min"`. Minutes are `floor(seconds / 60)`, with hours and remaining minutes shown. Non-finite or negative input is treated as zero, so zero returns `"0 h 0 min"`.
    - Do not change `fmtDur` or any existing function.
    - _Requirements: 2.9, 3.1, 3.3, 3.4_

  - [x] 3.2 Add the focus accumulator and record Growing_Mode time
    - In `Engine.__init__`, set `self.focus = {}`.
    - Add `Engine._add_focus(seconds, now)`. It ignores values that are not finite or are `<= 0`, and it adds the value to `self.focus[datetime.date.fromtimestamp(now).isoformat()]`.
    - In `Engine.tick()`, inside the `elif self.idle <= grace:` branch, call `self._add_focus(dt, now)`. Use the real `dt`, not `g = dt * self.speed`.
    - Do not change `_rates()` or any growth, stress, or bonus code.
    - _Requirements: 2.1, 2.2, 2.3, 2.5, 2.10, 2.11_

  - [ ]* 3.3 Write property test for Property 1 (growing steps add real dt)
    - File: `tests/test_focus_accumulation.py`.
    - **Property 1: Growing steps add their real duration regardless of speed**
    - For any speed in [0.5, 120] and any sequence of non-negative dt values, all in Growing_Mode, the day total equals the sum of dt.
    - Tag: **Feature: daily-focus-stats-and-greenhouse-cleanup, Property 1**. Use `@settings(max_examples=100)`.
    - **Validates: Requirements 2.1, 2.3**

  - [ ]* 3.4 Write property test for Property 2 (break and wilting leave totals unchanged)
    - File: `tests/test_focus_breaks.py`.
    - **Property 2: Break and wilting steps leave focus totals unchanged**
    - For any sequence of steps that are all in Break_Mode or Wilting_Mode, the `focus` map is identical before and after.
    - **Validates: Requirements 2.2**

  - [ ]* 3.5 Write property test for Property 3 (step credited to the day it ends in)
    - File: `tests/test_focus_midnight.py`.
    - **Property 3: Each step is credited to the day it ends in**
    - For any Growing_Mode timeline that crosses local midnight, each dt is added to the date of its end time, and earlier totals are unchanged.
    - **Validates: Requirements 2.4, 2.5**

  - [ ]* 3.6 Write property test for Property 7 (focus does not change plant state)
    - File: `tests/test_focus_plant_isolation.py`.
    - **Property 7: Focus recording does not change plant state**
    - For any random tick sequence, two engines from the same state end with equal plant fields (`growth`, `stress`, `phase`, `bonus`, `rare`, `variant`, `active`). One engine has `_add_focus` replaced by a no-op.
    - **Validates: Requirements 2.10**

  - [ ]* 3.7 Write property test for Property 10 (whole-minute H h M min format)
    - File: `tests/test_focus_format.py`.
    - **Property 10: Displayed Focus_Time is whole minutes in H h M min form**
    - For any finite non-negative seconds `s`, `format_focus(s)` matches `^\d+ h \d+ min$`, the minute part is 0 to 59, and `hours * 60 + minutes == floor(s / 60)`. Include values just below minute boundaries.
    - **Validates: Requirements 3.1, 3.4**

  - [ ]* 3.8 Write example tests for the unchanged rare mechanics
    - File: `tests/test_focus_examples.py`.
    - Seeded example: drive `tick` to 100% growth and check the phase becomes `complete`, with `rare` set only from the `RARE_CHANCE` roll.
    - Example: a plant in `bonus` phase that receives `BONUS_SECONDS` of Growing_Mode dt becomes rare.
    - **Validates: Requirements 1.3, 1.4**

- [x] 4. Persist daily focus totals in state.json with no pruning
  - [x] 4.1 Load and save focus totals
    - In `Engine.load()`, set `self.focus = clean_focus(data.get("focus"))`. If the file is not valid JSON, rename it to `state.json.bad-<timestamp>` before returning, and do not let any later save write over the original path first.
    - In `Engine.save()`, under `self.lock`, add `"focus": dict(self.focus)` to the written data. Store values unrounded.
    - Do not add any code that removes a date key.
    - _Requirements: 2.6, 2.8, 2.9_

  - [x] 4.2 Extract the save throttle into `_maybe_save(now)`
    - Move the `if now - self._last_save > 20:` check from `Engine.run()` into `Engine._maybe_save(now)`. Keep the 20-second threshold, and keep `run()` calling it once per loop.
    - _Requirements: 2.7_

  - [ ]* 4.3 Write property test for Property 4 (save and load round trip)
    - File: `tests/test_focus_roundtrip.py`.
    - **Property 4: Focus totals survive a save and load round trip**
    - For any valid focus map, `save` to a temp path and `load` into a new `Engine` gives an equal `focus` map.
    - **Validates: Requirements 2.6**

  - [ ]* 4.4 Write property test for Property 5 (invalid totals dropped, valid kept)
    - File: `tests/test_focus_validation.py`.
    - **Property 5: Invalid stored totals are dropped and valid totals are kept**
    - For any raw mapping mixing valid and invalid keys and values (None, str, bool, negative, NaN, inf, valid floats), `clean_focus` returns exactly the valid entries, unchanged.
    - **Validates: Requirements 2.9**

  - [ ]* 4.5 Write property test for Property 6 (totals never removed or decreased)
    - File: `tests/test_focus_retention.py`.
    - **Property 6: Focus totals are never removed and never decrease**
    - For random sequences of ticks (including negative dt), save/load cycles, and snapshots, every recorded date stays recorded and no total decreases. All totals are non-negative.
    - **Validates: Requirements 2.8, 2.11**

  - [ ]* 4.6 Write property test for Property 8 (unsaved focus at most 25 seconds)
    - File: `tests/test_focus_save_interval.py`.
    - **Property 8: Unsaved Focus_Time never exceeds 25 seconds**
    - For 1-second tick sequences on a fake clock, each followed by `_maybe_save(now)`, the recorded but unsaved focus never exceeds 25 seconds.
    - **Validates: Requirements 2.7**

- [x] 5. Checkpoint - Ensure all tests pass, ask the user if questions arise.
  - Run `python -m unittest discover -s tests`. Ensure all tests pass, ask the user if questions arise.

- [x] 6. Expose focus totals through the engine snapshot
  - [x] 6.1 Add focus_summary and the focus key
    - Add `Engine.focus_summary(now)`. It builds 7 entries for the local dates `today - 6` to `today`, oldest first. Each entry is `{"date", "seconds", "label"}`, where `seconds` is `self.focus.get(date, 0.0)` and `label` is `format_focus(seconds)`. Also return `today` as `{"seconds", "label"}` for `days[-1]`.
    - In `Engine.snapshot()`, add the key `"focus"` set to `focus_summary(now)`, computed under the existing lock.
    - Do not change `app.py`. `/api/state` already returns `engine.snapshot()`.
    - _Requirements: 3.1, 3.2, 3.3, 3.5_

  - [ ]* 6.2 Write example test for the snapshot focus shape
    - File: `tests/test_focus_snapshot.py`.
    - Check that `snapshot()["focus"]` has `today` and exactly 7 `days`, that `today` equals `days[-1]` in seconds and label, and that the dates are consecutive and end on the local date.
    - _Requirements: 3.2_

  - [ ]* 6.3 Write property test for Property 9 (7-day window)
    - File: `tests/test_focus_window.py`.
    - **Property 9: The 7-day window is consecutive and ends today with zero fill**
    - For any focus map and any `now`, `focus_summary(now)` returns 7 consecutive ascending dates ending on the local date of `now`. `seconds` equals the stored total or `0.0`, and `label` equals `format_focus(seconds)`.
    - **Validates: Requirements 3.2, 3.3**

- [x] 7. Render the focus stats in the greenhouse panel
  - [x] 7.1 Add the Focus today tile and the 7-day list in the UI
    - In `web/app.js` `renderGhStats()`, add a third tile after "Rare": `<div><b>${S.focus.today.label}</b><span>Focus today</span></div>`. Guard against `S` or `S.focus` being missing.
    - Add `renderGhDays()`. It writes one row per entry of `S.focus.days` into `#ghDays`, showing a short weekday and date label and the entry's `label`. Keep the server order (oldest first).
    - In `render()`, when `#greenhouse` is not hidden, call `renderGhStats()` and `renderGhDays()`. Do this on every poll, so the greenhouse updates within the existing 1-second refresh.
    - Update the preview `makeMock` snapshot in `web/app.js` so it includes a `focus` object of the same shape, so preview mode still runs.
    - _Requirements: 3.1, 3.2, 3.5_

  - [x] 7.2 Add the day list container
    - In `web/index.html`, add `<div class="gh-days" id="ghDays"></div>` directly after `<div class="gh-stats" id="ghStats"></div>`, inside `#ghList`.
    - _Requirements: 3.2_

  - [x] 7.3 Add styles for the day list
    - In `web/style.css`, add `.gh-days` rules that reuse the look of `.gh-stats` tiles. Use existing CSS variables. Do not change other greenhouse layout.
    - _Requirements: 3.2_

  - [ ]* 7.4 Extend the static greenhouse test
    - In `tests/test_greenhouse_static.py`, assert that `ghDays` is in `index.html`, that "Focus today" and `renderGhDays` are in `app.js`, that `render()` calls `renderGhStats` and `renderGhDays` when the greenhouse is open, and that `setInterval(refresh, 1000)` is present.
    - _Requirements: 3.2, 3.5_

- [ ] 8. Final checkpoint - Ensure all tests pass, ask the user if questions arise.
  - Run `python -m unittest discover -s tests`. Confirm that the rare-rate label is gone and that the focus stats are in place. Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional test tasks. They can be skipped for a faster first pass, but the property tests are the main check on the accumulation logic.
- Property tests use Hypothesis, which is listed in `requirements-dev.txt` (task 1.1). Each property has its own test file so that tasks can run in parallel.
- Task 4.2 changes only the timing structure of `run()`. The 20-second save interval stays the same.
- Focus is real seconds. The speed multiplier applies only to growth, as it does today (see design.md, Conflicts 1 and 2).
- No JavaScript test runner exists. UI checks are static string tests in `tests/test_greenhouse_static.py`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "3.1", "7.2", "7.3"] },
    { "id": 1, "tasks": ["2.2", "3.2"] },
    { "id": 2, "tasks": ["3.3", "3.8", "4.1"] },
    { "id": 3, "tasks": ["3.4", "3.5", "3.7", "4.2"] },
    { "id": 4, "tasks": ["3.6", "4.3", "4.4", "4.5", "4.6"] },
    { "id": 5, "tasks": ["5"] },
    { "id": 6, "tasks": ["6.1"] },
    { "id": 7, "tasks": ["6.2", "6.3", "7.1"] },
    { "id": 8, "tasks": ["7.4"] },
    { "id": 9, "tasks": ["8"] }
  ]
}
```
