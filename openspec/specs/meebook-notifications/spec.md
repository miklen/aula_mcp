# meebook-notifications Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch Meebook notifications
The system SHALL fetch Meebook annual plan notifications from `https://app.meebook.com/aulaapi/relatednotifications` using widget `0004` (same token as weekplan), with the same parameters as `get_meebook_weekplan()`. The response SHALL be included in `build_overview_snapshot()` under the key `meebook_notifications`.

#### Scenario: Meebook notifications included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain a `meebook_notifications` key with the raw `notifications.items` list, each item including `id`, `date`, `type`, and `data` (with `studentName`, `groupName`, `categories`, `senderName`)

#### Scenario: Provider failure is silent
- **WHEN** `get_meebook_notifications()` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `meebook_notifications` set to `[]`

### Requirement: Meebook notifications in normalized child output
The system SHALL include Meebook notifications in `normalize_overview()` per-child output under `meebook_notifications`, matched by comparing the child's first name (lowercase) against `data.studentName` first word (lowercase).

#### Scenario: Notifications matched to child
- **WHEN** `normalize_overview()` is called with snapshot containing Meebook notifications and a child whose first name matches a notification's `data.studentName`
- **THEN** that child's `meebook_notifications` SHALL contain a list of notification objects, each with `id`, `date`, `type`, `group_name`, `categories`, and `sender_name`

#### Scenario: No name match
- **WHEN** no Meebook notification matches the child's first name
- **THEN** the child's `meebook_notifications` SHALL be an empty list

#### Scenario: Missing meebook notifications data handled
- **WHEN** `normalize_overview()` is called with a snapshot where `meebook_notifications` is absent or empty
- **THEN** all children SHALL have `meebook_notifications` as an empty list

