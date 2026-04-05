## Why

The MCP server currently misses seven AULA data sources that are visible in the AULA portal — posts/announcements, notifications, important dates, birthdays, Docendo week plans, and Meebook reading books and notifications. These were discovered via live CDP network capture (`aula_sniff.py`) and their full request/response shapes are now known. Without them, the automated Claude Cowork school-day overview is missing the Overblik news feed and several week-plan providers.

## What Changes

- **New**: `posts.getAllPosts` — school/institution announcement feed (the Overblik news items)
- **New**: `notifications.getNotificationsForActiveProfile` — AULA system notifications (unread messages, new media, etc.)
- **New**: `calendar.getImportantDates` — upcoming important school events (parent meetings, excursions, etc.)
- **New**: `calendar.getBirthdayEventsForInstitutions` — class birthday list for the window period
- **New**: Docendo week plan via widget `0057` at `app.docendo.dk/aula/v2/weekplan`
- **New**: Meebook reading books via `/aulaapi/relatedweeklybook/all`
- **New**: Meebook notifications via `/aulaapi/relatednotifications`
- **New MCP tool**: `aula_get_posts` for on-demand post fetching with pagination
- **Modified**: `build_overview_snapshot` — includes all new sources, silently degrading per-provider
- **Modified**: `normalize_overview` — surfaces all new data in the normalized child-centric output

## Capabilities

### New Capabilities

- `posts`: School/institution announcement feed from `posts.getAllPosts`; exposed as `aula_get_posts` MCP tool and included in overview snapshot
- `notifications`: AULA system notification list from `notifications.getNotificationsForActiveProfile`; included in overview snapshot
- `important-dates`: Upcoming school important dates from `calendar.getImportantDates`; included in overview snapshot
- `birthdays`: Class birthday events from `calendar.getBirthdayEventsForInstitutions` for the days-ahead window; included in overview snapshot
- `docendo-weekplan`: Per-class week plan from Docendo widget `0057`; normalized per child by class name match; included in overview snapshot
- `meebook-books`: Current reading books per child from Meebook `/relatedweeklybook/all`; included in overview snapshot per child
- `meebook-notifications`: Meebook annual plan notifications per child from `/relatednotifications`; included in overview snapshot

### Modified Capabilities

_(none — no existing spec-level requirements are changing, only new sources are added)_

## Impact

- `aula_mcp/client.py` — 6 new fetch methods, updated `build_overview_snapshot`
- `aula_mcp/normalize.py` — normalization for all 7 new sources
- `aula_mcp/server.py` — 1 new MCP tool (`aula_get_posts`)
- `aula_mcp/config.py` — new constant `DOCENDO_API`
- `tests/test_aula_mcp.py` — new normalize tests for new data paths
- No breaking changes to existing tools or normalized output shape (new keys added alongside existing ones)
