# birthdays Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch birthdays
The system SHALL fetch class birthday events from `calendar.getBirthdayEventsForInstitutions` using `start` and `end` ISO datetime parameters (covering the configured days-ahead window) and `instCodes[]` (institution codes). The response SHALL be included in `build_overview_snapshot()` under the key `birthdays`.

#### Scenario: Birthdays included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain a `birthdays` key with a list of birthday objects including `name`, `birthday`, `main_group_name`, and `related_children_ids`

#### Scenario: Provider failure is silent
- **WHEN** `calendar.getBirthdayEventsForInstitutions` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `birthdays` set to `[]`

### Requirement: Birthdays in normalized overview
The system SHALL include birthdays in `normalize_overview()` output as a top-level `birthdays` list, each entry containing `name`, `birthday`, `main_group_name`, and `related_children_ids`.

#### Scenario: Birthdays normalized correctly
- **WHEN** `normalize_overview()` is called with a snapshot containing birthdays data
- **THEN** the output SHALL contain a `birthdays` list with normalized birthday objects

#### Scenario: Missing birthdays data handled
- **WHEN** `normalize_overview()` is called with a snapshot where `birthdays` is absent or empty
- **THEN** the output SHALL contain `birthdays` as an empty list

