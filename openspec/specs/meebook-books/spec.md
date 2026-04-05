# meebook-books Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch Meebook reading books
The system SHALL fetch current reading books from Meebook at `https://app.meebook.com/aulaapi/relatedweeklybook/all` using widget `0004` (same token as weekplan), with the same parameters as `get_meebook_weekplan()`: `currentWeekNumber`, `userProfile=guardian`, `childFilter[]`, and `institutionFilter[]`. The response SHALL be included in `build_overview_snapshot()` under the key `meebook_books`.

#### Scenario: Meebook books included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain a `meebook_books` key with the raw list of per-student book objects, each including `name`, `unilogin`, and `books`

#### Scenario: Provider failure is silent
- **WHEN** `get_meebook_reading_books()` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `meebook_books` set to `[]`

### Requirement: Meebook books in normalized child output
The system SHALL include Meebook reading books in `normalize_overview()` per-child output under `meebook_books`, matched by comparing the child's first name (lowercase) against the first word of Meebook `name` (lowercase).

#### Scenario: Books matched to child
- **WHEN** `normalize_overview()` is called with snapshot containing Meebook books data and a child whose first name matches a Meebook entry
- **THEN** that child's `meebook_books` SHALL contain a list of book objects, each with `id`, `title`, and `category`

#### Scenario: No name match
- **WHEN** no Meebook entry matches the child's first name
- **THEN** the child's `meebook_books` SHALL be an empty list

#### Scenario: Missing meebook books data handled
- **WHEN** `normalize_overview()` is called with a snapshot where `meebook_books` is absent or empty
- **THEN** all children SHALL have `meebook_books` as an empty list

