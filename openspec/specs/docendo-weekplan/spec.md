# docendo-weekplan Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch Docendo week plan
The system SHALL fetch the Docendo week plan from widget `0057` at `https://app.docendo.dk/aula/v2/weekplan` using `group=undefined`, `currentWeekNumber={week}`, and `userProfile=guardian`. Auth SHALL use `Authorization: Bearer {token}` from `get_widget_token("0057")`. The response SHALL be included in `build_overview_snapshot()` under the key `docendo`.

#### Scenario: Docendo week plan included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain a `docendo` key with the raw `weekPlans` list from `data.weekPlans`, each entry including `name` (class name) and `events`

#### Scenario: Provider failure is silent
- **WHEN** `get_docendo_weekplan()` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `docendo` set to `[]`

### Requirement: Docendo week plan in normalized child output
The system SHALL include Docendo events in `normalize_overview()` per-child output under `docendo_weekplan`, matched by normalizing the child's `institutionProfile.mainGroupName` against the Docendo `weekPlan.name` (both lowercased, punctuation stripped).

#### Scenario: Docendo events matched to child
- **WHEN** `normalize_overview()` is called with snapshot containing Docendo data and a child whose class name matches a Docendo `weekPlan.name`
- **THEN** that child's `docendo_weekplan` SHALL contain the matched week plan's events, each with `color`, `start_time`, `end_time`, `title`, `description`, `learning_goal`, and `notes_for_students`

#### Scenario: No class name match
- **WHEN** no Docendo `weekPlan.name` matches the child's class name
- **THEN** the child's `docendo_weekplan` SHALL be an empty list

#### Scenario: Missing docendo data handled
- **WHEN** `normalize_overview()` is called with a snapshot where `docendo` is absent or empty
- **THEN** all children SHALL have `docendo_weekplan` as an empty list

