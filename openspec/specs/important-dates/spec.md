# important-dates Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch important dates
The system SHALL fetch upcoming important school dates from `calendar.getImportantDates` using `limit=11` and `include_today=false`. The response SHALL be included in `build_overview_snapshot()` under the key `important_dates`.

#### Scenario: Important dates included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain an `important_dates` key with a list of event objects including `title`, `creator_name`, `invited_groups`, `start_date`, and `end_date`

#### Scenario: Provider failure is silent
- **WHEN** `calendar.getImportantDates` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `important_dates` set to `[]`

### Requirement: Important dates in normalized overview
The system SHALL include important dates in `normalize_overview()` output as a top-level `important_dates` list, each entry containing `title`, `creator_name`, `invited_groups` (list of `{name, institution_name}`), `start_date`, and `end_date`.

#### Scenario: Important dates normalized correctly
- **WHEN** `normalize_overview()` is called with a snapshot containing important dates data
- **THEN** the output SHALL contain an `important_dates` list with normalized date objects extracting start/end from `timeSlot.timeSlots[0]`

#### Scenario: Missing important dates handled
- **WHEN** `normalize_overview()` is called with a snapshot where `important_dates` is absent or empty
- **THEN** the output SHALL contain `important_dates` as an empty list

