# Requirements Document

## Introduction

This spec covers two changes to the Slow Leaf desktop app.

First, the Greenhouse_Panel drops its Rare_Rate_Statistic, the percentage of rare plants among plants grown. Only that percentage is removed. The Rare_Count tile, rare plant forms, the rare roll at 100% growth, and the golden chance mechanic stay as they are.

Second, the app records Focus_Time for each Local_Day, meaning the active time the user spends while the plant is growing. The Greenhouse_Panel shows today's Focus_Time and the Focus_Time of recent days.

Out of scope: placing plants visually on screen, shelves, and any other greenhouse visual redesign. Focus_Time tracking does not change how plants grow.

## Glossary

- **Slow_Leaf_App**: The Windows desktop plant app. It consists of the Engine, the Bridge, and the web UI.
- **Engine**: The plant state engine in engine.py. It owns the plants, the growth rules, and the state file.
- **Bridge**: The Python class in app.py that passes Engine state to the web UI.
- **Greenhouse_Panel**: The greenhouse sheet in web/index.html (element `#greenhouse`), including its summary row.
- **Plants_Grown_Count**: The "Plants grown" tile in the Greenhouse_Panel summary row.
- **Rare_Count**: The "Rare" tile in the Greenhouse_Panel summary row, showing the number of rare plants.
- **Rare_Rate_Statistic**: The "Rare rate" tile in the Greenhouse_Panel summary row, showing the percentage of plants grown that are rare. This statistic is removed by this spec.
- **Growing_Mode**: The Engine state in which the user has been active within the grace period and no break is in progress.
- **Break_Mode**: The Engine state while a break is in progress (the `sleeping` mode).
- **Wilting_Mode**: The Engine state in which the grace period has expired and no break is in progress.
- **Focus_Time**: Real elapsed seconds spent in Growing_Mode. It is the same time that counts toward plant growth, summed per Local_Day.
- **Local_Day**: A calendar day in the computer's local time zone, starting at local midnight.
- **Speed_Setting**: The `--speed` launch value. It multiplies growth for testing.
- **State_File**: The `state.json` file in the app data directory that the Engine saves to disk.
- **Save_Interval**: The 20-second interval after which the Engine writes the State_File during its run loop.

## Requirements

### Requirement 1: Remove the rare rate statistic

**User Story:** As a plant keeper, I want the greenhouse summary to stop showing the rare-pot percentage, so that the summary shows only the counts I use.

#### Acceptance Criteria

1. THE Greenhouse_Panel SHALL display the Plants_Grown_Count and the Rare_Count in its summary row.
2. THE Greenhouse_Panel SHALL NOT display the Rare_Rate_Statistic.
3. THE Engine SHALL keep the rare roll unchanged, so that each plant that reaches 100% growth is rolled once for rarity with a 10% chance.
4. THE Engine SHALL keep the golden chance mechanic unchanged, so that 30 minutes of Growing_Mode time on a completed plant produces a guaranteed rare plant.
5. THE Slow_Leaf_App SHALL keep rare plant forms unchanged, so that every rare plant keeps its variant appearance in the greenhouse.

### Requirement 2: Record daily focus time

**User Story:** As a plant keeper, I want the app to record how much focus time I spend each day, so that I can see how much growing time I put in over time.

#### Acceptance Criteria

1. WHILE the Engine is in Growing_Mode, THE Engine SHALL add the elapsed real time to the Focus_Time of the current Local_Day.
2. WHILE the Engine is in Break_Mode or Wilting_Mode, THE Engine SHALL leave the Focus_Time of the current Local_Day unchanged.
3. THE Engine SHALL measure Focus_Time in real seconds that are not multiplied by the Speed_Setting.
4. WHEN a new Local_Day begins, THE Engine SHALL record subsequent Focus_Time under the new Local_Day and keep the Focus_Time totals of earlier days unchanged.
5. WHEN a time step ends after local midnight, THE Engine SHALL assign that step's Focus_Time to the Local_Day in which the step ends.
6. THE Engine SHALL store the Focus_Time total of each Local_Day in the State_File, so that totals persist across app restarts.
7. IF the Slow_Leaf_App exits unexpectedly, THEN THE Engine SHALL lose no more than 25 seconds of recorded Focus_Time.
8. THE Engine SHALL retain the Focus_Time totals of every Local_Day that has recorded Focus_Time, and SHALL NOT delete any stored total automatically.
9. IF the State_File contains a Focus_Time total that is missing, not a number, or negative, THEN THE Engine SHALL treat that day's total as zero and keep the other valid totals.
10. THE Engine SHALL keep plant growth, stress, and golden chance progress unchanged by Focus_Time recording.
11. IF the system clock moves backward, THEN THE Engine SHALL add no negative Focus_Time.

### Requirement 3: Display daily focus time

**User Story:** As a plant keeper, I want to see my focus time for today and for recent days in the greenhouse, so that I can track my growing time at a glance.

#### Acceptance Criteria

1. WHEN the Greenhouse_Panel is opened, THE Greenhouse_Panel SHALL display the Focus_Time of the current Local_Day in the format `H h M min`, matching the time format used elsewhere in the app.
2. WHEN the Greenhouse_Panel is opened, THE Greenhouse_Panel SHALL display the Focus_Time of each of the 7 most recent Local_Days, including the current Local_Day, ordered from oldest to newest.
3. IF a displayed Local_Day has no recorded Focus_Time, THEN THE Greenhouse_Panel SHALL display `0 h 0 min` for that day.
4. THE Greenhouse_Panel SHALL round displayed Focus_Time down to whole minutes.
5. WHILE the Greenhouse_Panel is open, THE Greenhouse_Panel SHALL update the displayed Focus_Time within 5 seconds of a change in the Engine's recorded Focus_Time.
