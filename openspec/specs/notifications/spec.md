# notifications Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch notifications
The system SHALL fetch AULA notifications from `notifications.getNotificationsForActiveProfile` using `activeChildrenIds[]` (child institution profile IDs) and `activeInstitutionCodes[]` (institution codes). The response SHALL be included in `build_overview_snapshot()` under the key `notifications`.

#### Scenario: Notifications included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain a `notifications` key with a list of notification objects including `notificationEventType`, `notificationArea`, `senderName`, `triggered`, `threadId`, `mediaId`, `albumId`, and `institutionCode`

#### Scenario: Provider failure is silent
- **WHEN** `notifications.getNotificationsForActiveProfile` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `notifications` set to `[]`

### Requirement: Notifications in normalized overview
The system SHALL include notifications in `normalize_overview()` output as a top-level `notifications` list, each entry containing `event_type`, `area`, `sender_name`, `triggered`, `thread_id`, `media_id`, `album_id`, and `institution_code`.

#### Scenario: Notifications normalized correctly
- **WHEN** `normalize_overview()` is called with a snapshot containing notifications data
- **THEN** the output SHALL contain a `notifications` list with normalized notification objects

#### Scenario: Missing notifications data handled
- **WHEN** `normalize_overview()` is called with a snapshot where `notifications` is absent or empty
- **THEN** the output SHALL contain `notifications` as an empty list

