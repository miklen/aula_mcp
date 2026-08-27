# posts Specification

## Purpose
TBD - created by archiving change add-missing-aula-data-sources. Update Purpose after archive.
## Requirements
### Requirement: Fetch school posts
The system SHALL fetch institution posts from `posts.getAllPosts` using `parent=profile` and all institution profile IDs for the guardian and children. The response SHALL be included in `build_overview_snapshot()` under the key `posts`.

#### Scenario: Posts included in overview snapshot
- **WHEN** `build_overview_snapshot()` is called
- **THEN** the snapshot SHALL contain a `posts` key with a list of post objects including `id`, `title`, `html_content`, `published_at`, `author`, and `attachment_count`

#### Scenario: Provider failure is silent
- **WHEN** `posts.getAllPosts` returns an error or times out
- **THEN** `build_overview_snapshot()` SHALL still return successfully with `posts` set to `[]`

### Requirement: aula_get_posts MCP tool
The system SHALL expose a standalone MCP tool `aula_get_posts` that fetches posts with `limit` and `index` parameters for pagination and returns structured descriptors for valid post attachments.

#### Scenario: Tool returns posts
- **WHEN** `aula_get_posts` is called with default parameters
- **THEN** the tool SHALL return up to 10 posts with title, HTML content, author, published date, and attachment descriptors when attachments exist

#### Scenario: Tool supports pagination
- **WHEN** `aula_get_posts` is called with `index=10`
- **THEN** the tool SHALL fetch posts starting from offset 10

#### Scenario: Auth required
- **WHEN** the session is expired and `aula_get_posts` is called
- **THEN** the tool SHALL return `isError: true` with `reauth_required: true`

### Requirement: Posts in normalized overview
The system SHALL include posts in `normalize_overview()` output as a top-level `posts` list, each entry containing `id`, `title`, `html_content`, `published_at`, `author`, `attachment_count`, and an `attachments` list of structured descriptors.

#### Scenario: Posts normalized correctly
- **WHEN** `normalize_overview()` is called with a snapshot containing a post with valid attachment metadata
- **THEN** the output SHALL contain a normalized post whose `attachment_count` matches the source attachments and whose `attachments` list contains usable descriptors

#### Scenario: Missing posts data handled
- **WHEN** `normalize_overview()` is called with a snapshot where `posts` is absent or empty
- **THEN** the output SHALL contain `posts` as an empty list

#### Scenario: Post has no attachments
- **WHEN** `normalize_overview()` is called with a post that has no attachment data
- **THEN** the normalized post SHALL contain `attachment_count` set to `0` and `attachments` as an empty list
