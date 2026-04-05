## 1. Config

- [x] 1.1 Add `DOCENDO_API = "https://app.docendo.dk/aula/v2"` constant to `aula_mcp/config.py`

## 2. Client — new fetch methods

- [x] 2.1 Add `get_posts(limit=10, index=0)` to `AulaClient` — calls `posts.getAllPosts` with `parent=profile`, `index`, `limit`, and `institutionProfileIds[]` collected from guardian + children institution profiles
- [x] 2.2 Add `get_notifications()` to `AulaClient` — calls `notifications.getNotificationsForActiveProfile` with `activeChildrenIds[]` and `activeInstitutionCodes[]`
- [x] 2.3 Add `get_important_dates()` to `AulaClient` — calls `calendar.getImportantDates` with `limit=11` and `include_today=false`
- [x] 2.4 Add `get_birthday_events()` to `AulaClient` — calls `calendar.getBirthdayEventsForInstitutions` with `start`, `end`, and `instCodes[]`
- [x] 2.5 Add `get_docendo_weekplan()` to `AulaClient` — fetches widget token for `0057`, GETs `DOCENDO_API/weekplan` with `group=undefined`, `currentWeekNumber`, and `userProfile=guardian`; uses `Authorization: Bearer {token}`
- [x] 2.6 Add `get_meebook_reading_books()` to `AulaClient` — reuses widget `0004` token, GETs `https://app.meebook.com/aulaapi/relatedweeklybook/all` with same params as `get_meebook_weekplan()`
- [x] 2.7 Add `get_meebook_notifications()` to `AulaClient` — reuses widget `0004` token, GETs `https://app.meebook.com/aulaapi/relatednotifications` with same params as `get_meebook_weekplan()`

## 3. Client — update build_overview_snapshot

- [x] 3.1 Collect `institution_profile_ids` in `build_overview_snapshot()` from guardian's `institutionProfiles[].id` plus each child's `id`
- [x] 3.2 Add `posts` to snapshot via `self._try(self.get_posts, [])`
- [x] 3.3 Add `notifications` to snapshot via `self._try(self.get_notifications, [])`
- [x] 3.4 Add `important_dates` to snapshot via `self._try(self.get_important_dates, [])`
- [x] 3.5 Add `birthdays` to snapshot via `self._try(self.get_birthday_events, [])`
- [x] 3.6 Add `docendo` to snapshot via `self._try(self.get_docendo_weekplan, [])`
- [x] 3.7 Add `meebook_books` to snapshot via `self._try(self.get_meebook_reading_books, [])`
- [x] 3.8 Add `meebook_notifications` to snapshot via `self._try(self.get_meebook_notifications, [])`

## 4. Normalize — top-level fields

- [x] 4.1 Normalize `posts` in `normalize_overview()` — extract `id`, `title`, `html_content` (from `content.html`), `published_at`, `author` (from `author.name`), `attachment_count` (len of `attachments`)
- [x] 4.2 Normalize `notifications` in `normalize_overview()` — extract `event_type`, `area`, `sender_name`, `triggered`, `thread_id`, `media_id`, `album_id`, `institution_code`
- [x] 4.3 Normalize `important_dates` in `normalize_overview()` — extract `title`, `creator_name`, `invited_groups` (list of `{name, institution_name}`), `start_date`/`end_date` from `timeSlot.timeSlots[0]`
- [x] 4.4 Normalize `birthdays` in `normalize_overview()` — extract `name`, `birthday`, `main_group_name`, `related_children_ids`

## 5. Normalize — per-child fields

- [x] 5.1 Add `docendo_weekplan` to each child in `normalize_overview()` — match child's `institutionProfile.mainGroupName` (lowercase, strip punctuation) against Docendo `weekPlan.name`; extract events with `color`, `start_time`, `end_time`, `title`, `description`, `learning_goal`, `notes_for_students`
- [x] 5.2 Add `meebook_books` to each child in `normalize_overview()` — match by child first name (lowercase) against first word of Meebook `name`; extract `id`, `title`, `category` per book
- [x] 5.3 Add `meebook_notifications` to each child in `normalize_overview()` — match by child first name (lowercase) against first word of `data.studentName`; extract `id`, `date`, `type`, `group_name`, `categories`, `sender_name`

## 6. Server — new MCP tool

- [x] 6.1 Add `aula_get_posts` tool to `server.py` with `limit` (int, default 10) and `index` (int, default 0) parameters; call `client.get_posts(limit, index)`; return formatted list or `isError: true` with `reauth_required: true` on auth failure

## 7. Tests

- [x] 7.1 Add `test_normalize_posts` — snapshot with posts list, assert normalized output contains correct fields
- [x] 7.2 Add `test_normalize_posts_empty` — snapshot with no posts key, assert `posts` is `[]`
- [x] 7.3 Add `test_normalize_notifications` — snapshot with notifications list, assert normalized fields
- [x] 7.4 Add `test_normalize_important_dates` — snapshot with important dates, assert title/dates extracted
- [x] 7.5 Add `test_normalize_birthdays` — snapshot with birthdays list, assert fields
- [x] 7.6 Add `test_normalize_docendo_match` — snapshot with docendo weekPlans, child class name matches, assert child gets events
- [x] 7.7 Add `test_normalize_docendo_no_match` — class name mismatch, child gets empty list
- [x] 7.8 Add `test_normalize_meebook_books_match` — child first name matches, assert books list
- [x] 7.9 Add `test_normalize_meebook_notifications_match` — child first name matches studentName, assert notifications
