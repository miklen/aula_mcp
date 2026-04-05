## Context

The MCP server (`aula_mcp/`) fetches data from AULA and normalizes it for Claude Cowork. The existing `build_overview_snapshot()` already uses a `_try()` helper that silently degrades per provider. New providers follow the same pattern: add a fetch method, wrap with `_try()` in the snapshot builder, normalize in `normalize_overview()`.

All 7 new endpoints were captured live with exact URLs, parameters, headers, and response shapes. No guesswork required.

**Current snapshot sources:** profiles, daily overview, threads, calendar events, MinUddannelse ugebrev, MU Opgaver, Huskelisten, Meebook weekplan, EasyIQ weekplan.

**New sources:** posts, notifications, important dates, birthdays, Docendo weekplan, Meebook books, Meebook notifications.

## Goals / Non-Goals

**Goals:**
- Add all 7 new data sources to `build_overview_snapshot()` with silent per-provider failure
- Normalize all new data into the existing child-centric output structure
- Expose `aula_get_posts` as a standalone MCP tool for paginated on-demand access
- Keep all changes additive — no existing keys removed or renamed

**Non-Goals:**
- Gallery/media retrieval (`gallery.getAlbums`) — not relevant to school-day overview
- EasyIQ links (`/api/aula/links`) — school website shortcuts, not overview data
- Write operations (`messaging.setLastReadMessage`) — out of scope
- Caching or incremental refresh — outside this change

## Decisions

**D1: Institution profile IDs for `posts.getAllPosts`**
The captured URL shows `institutionProfileIds[]` includes both the guardian's institution profile ID(s) and the children's institution profile IDs. These are collected in `build_overview_snapshot()` from `profile.get("institutionProfiles", [])` → `inst.get("id")` (guardian) and `child.get("id")` (children). A new `institution_profile_ids` list is built alongside the existing `child_profile_ids`.

**D2: Docendo `group=undefined`**
The live capture shows the SPA literally sends `group=undefined`. This returns all groups/classes for the session. We replicate this exactly rather than trying to substitute real group IDs, as the API returns per-class week plans which we match to children by class name.

**D3: Docendo child matching**
Docendo returns `weekPlans[].name` as the class name (e.g. `"6.A"`). Children have an `institutionProfile.mainGroupName` or similar field. We match by normalizing both to lowercase and stripping punctuation (e.g. `"6.a"` == `"6a"`). If no match, the child gets an empty list.

**D4: Meebook books/notifications use same widget token as weekplan (0004)**
The live capture confirms all three Meebook endpoints hit the same domain with the same auth headers. We reuse `get_widget_token("0004")` for all three. Since token acquisition is the same call regardless of endpoint, this adds no extra API calls.

**D5: Meebook child matching by first name**
Meebook returns `name` as full name and `unilogin` as the text login. The existing `get_meebook_weekplan()` normalizer already matches by first name (lowercase). Books and notifications follow the same pattern. Meebook notifications match by `data.studentName` first name.

**D6: `calendar.getImportantDates` is not per-child**
It returns school-wide upcoming events without profile filtering. Added to the top-level snapshot (not per-child). `include_today=false` and `limit=11` match observed behavior.

**D7: Notifications are top-level, not per-child**
`notifications.getNotificationsForActiveProfile` returns a flat list across all children and institutions. Added at the top level of the normalized output. Callers can filter by `institutionCode` or `relatedChildInstitutionProfileId` if needed.

## Risks / Trade-offs

- **Docendo class name matching may fail** if the class name format differs between systems → Mitigation: fall back to empty list silently; log nothing (consistent with all other providers)
- **`posts.getAllPosts` institution profile ID collection** requires reading `institutionProfiles[].id` from the profiles response, which we haven't previously needed → Mitigation: add collection in `build_overview_snapshot()`, fail silently if missing
- **More API calls per overview** — snapshot now makes ~7 additional requests → Mitigation: all wrapped in `_try()`; total added latency is network-bound but parallelism is not implemented (out of scope)
- **Meebook widget 0004 rate** — books and notifications call the same widget as weekplan, meaning 3 calls to Meebook per overview → Mitigation: acceptable, widget tokens are cached for 1 minute server-side per scaarup reference

## Migration Plan

Additive change only. No schema migration. Existing MCP tools unchanged. New keys appear in snapshot and normalized output automatically after deploy. No rollback needed beyond reverting the code.

## Open Questions

- Docendo may require a specific `group` value for some school configurations. If `group=undefined` returns empty `events` for a child, that child simply shows no Docendo plan — acceptable behavior.
