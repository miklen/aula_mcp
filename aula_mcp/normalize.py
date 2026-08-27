from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from .attachments import attachment_descriptors


def _coerce_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _normalize_calendar_event(event: dict[str, Any]) -> dict[str, Any]:
    primary_resource = event.get("primaryResource") or {}
    participants = _coerce_list(event.get("participants") or event.get("lessonParticipants"))
    normalized_participants = []
    for p in participants:
        if isinstance(p, dict):
            normalized_participants.append(
                p.get("name") or p.get("displayName") or p.get("fullName") or str(p)
            )
        else:
            normalized_participants.append(str(p))
    return {
        "title": event.get("title"),
        "start": event.get("startDateTime"),
        "end": event.get("endDateTime"),
        "location": primary_resource.get("name"),
        "type": event.get("type"),
        "description": event.get("description") or event.get("content"),
        "note": event.get("note") or event.get("teamNote") or event.get("classNote"),
        "participants": normalized_participants,
        "lesson_content": event.get("lessonContent"),
        "belongs_to_profiles": _coerce_list(event.get("belongsToProfiles")),
    }


def _normalize_meebook(meebook_raw: Any) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for person in _coerce_list(meebook_raw):
        name = str(person.get("name", "")).split()[0].lower() if person.get("name") else ""
        days = []
        for day in _coerce_list(person.get("weekPlan")):
            tasks = []
            for task in _coerce_list(day.get("tasks")):
                pill = task.get("pill", "")
                subject = "" if pill == "Ingen fag tilknyttet" else pill
                content = task.get("content") if task.get("type") in ("comment", "task") else task.get("title")
                tasks.append({
                    "type": task.get("type"),
                    "subject": subject,
                    "author": task.get("author"),
                    "group": task.get("group"),
                    "content": content,
                })
            days.append({"date": day.get("date"), "tasks": tasks})
        if name:
            result[name] = days
    return result


def _normalize_mu_opgaver(mu_raw: Any) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if isinstance(mu_raw, dict):
        opgaver = _coerce_list(mu_raw.get("opgaver"))
    else:
        opgaver = _coerce_list(mu_raw)
    for task in opgaver:
        name = str(task.get("kuvertnavn", "")).split()[0].lower()
        if not name:
            continue
        hold = [h.get("navn") for h in _coerce_list(task.get("hold")) if h.get("navn")]
        forloeb = (task.get("forloeb") or {}).get("navn")
        result[name].append({
            "title": task.get("title"),
            "day": task.get("ugedag"),
            "type": task.get("opgaveType"),
            "teams": hold,
            "course": forloeb,
        })
    return dict(result)


def _normalize_huskelisten(huskelisten_raw: Any) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for person in _coerce_list(huskelisten_raw):
        name = str(person.get("userName", "")).split()[0].lower()
        if not name:
            continue
        reminders = []
        for reminder in _coerce_list(person.get("teamReminders")):
            reminders.append({
                "due": reminder.get("dueDate"),
                "team": reminder.get("teamName"),
                "subject": reminder.get("subjectName"),
                "text": reminder.get("reminderText"),
                "institution": reminder.get("institutionName"),
            })
        for reminder in _coerce_list(person.get("assignmentReminders")):
            reminders.append({
                "due": reminder.get("dueDate"),
                "team": ", ".join(_coerce_list(reminder.get("teamNames"))),
                "subject": None,
                "text": reminder.get("assignmentText"),
                "institution": reminder.get("institutionName"),
            })
        result[name] = reminders
    return result


def _normalize_class_name(name: str) -> str:
    return re.sub(r"[^\w]", "", name.lower())


def normalize_overview(snapshot: dict[str, Any]) -> dict[str, Any]:
    children = snapshot.get("children") or []
    threads = snapshot.get("threads") or {}
    calendar_events = _coerce_list(snapshot.get("calendar"))
    weekplans = snapshot.get("weekplans") or {}
    mu_opgaver_raw = snapshot.get("mu_opgaver") or {}
    huskelisten_raw = snapshot.get("huskelisten") or []
    meebook_raw = snapshot.get("meebook") or []
    easyiq = snapshot.get("easyiq") or {}
    easyiq_links_raw = snapshot.get("easyiq_links") or {}

    # Posts (task 4.1)
    normalized_posts = []
    for post in _coerce_list(snapshot.get("posts")):
        raw_attachments = _coerce_list(post.get("attachments"))
        normalized_posts.append({
            "id": post.get("id"),
            "title": post.get("title"),
            "html_content": (post.get("content") or {}).get("html"),
            "published_at": post.get("publishedAt"),
            "author": (post.get("author") or {}).get("name"),
            "attachment_count": len(raw_attachments),
            "attachments": attachment_descriptors(
                raw_attachments,
                parent_type="post",
                post_id=post.get("id"),
            ),
        })

    # Notifications (task 4.2)
    normalized_notifications = []
    for n in _coerce_list(snapshot.get("notifications")):
        normalized_notifications.append({
            "event_type": n.get("notificationEventType"),
            "area": n.get("notificationArea"),
            "sender_name": n.get("senderName"),
            "triggered": n.get("triggered"),
            "thread_id": n.get("threadId"),
            "media_id": n.get("mediaId"),
            "album_id": n.get("albumId"),
            "institution_code": n.get("institutionCode"),
        })

    # Important dates (task 4.3)
    normalized_important_dates = []
    for date in _coerce_list(snapshot.get("important_dates")):
        time_slot_data = date.get("timeSlot") or {}
        slots = _coerce_list(time_slot_data.get("timeSlots"))
        first_slot = slots[0] if slots else {}
        normalized_important_dates.append({
            "title": date.get("title"),
            "creator_name": (date.get("creator") or {}).get("name"),
            "invited_groups": [
                {"name": g.get("name"), "institution_name": g.get("institutionName")}
                for g in _coerce_list(date.get("invitedGroups"))
            ],
            "start_date": first_slot.get("startDate"),
            "end_date": first_slot.get("endDate"),
        })

    # Birthdays (task 4.4)
    normalized_birthdays = []
    for b in _coerce_list(snapshot.get("birthdays")):
        normalized_birthdays.append({
            "name": b.get("name"),
            "birthday": b.get("birthday"),
            "main_group_name": b.get("mainGroupName"),
            "related_children_ids": _coerce_list(b.get("relatedChildInstitutionProfileIds")),
        })

    # Docendo by normalized class name (task 5.1)
    docendo_by_class: dict[str, list[dict[str, Any]]] = {}
    for plan in _coerce_list(snapshot.get("docendo")):
        class_key = _normalize_class_name(str(plan.get("name") or ""))
        events = []
        for ev in _coerce_list(plan.get("events")):
            events.append({
                "color": ev.get("color"),
                "start_time": ev.get("startTime"),
                "end_time": ev.get("endTime"),
                "title": ev.get("title"),
                "description": ev.get("description"),
                "learning_goal": ev.get("learningGoal"),
                "notes_for_students": ev.get("notesForStudents"),
            })
        if class_key:
            docendo_by_class[class_key] = events

    # Meebook books by first name (task 5.2)
    meebook_books_by_name: dict[str, list[dict[str, Any]]] = {}
    for person in _coerce_list(snapshot.get("meebook_books")):
        name_parts = str(person.get("name") or "").split()
        first_name_key = name_parts[0].lower() if name_parts else ""
        if not first_name_key:
            continue
        meebook_books_by_name[first_name_key] = [
            {"id": b.get("id"), "title": b.get("title"), "category": b.get("category")}
            for b in _coerce_list(person.get("books"))
        ]

    # Meebook notifications by first name of studentName (task 5.3)
    meebook_notif_by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _coerce_list(snapshot.get("meebook_notifications")):
        data = item.get("data") or {}
        student_parts = str(data.get("studentName") or "").split()
        first_name_key = student_parts[0].lower() if student_parts else ""
        if not first_name_key:
            continue
        meebook_notif_by_name[first_name_key].append({
            "id": item.get("id"),
            "date": item.get("date"),
            "type": item.get("type"),
            "group_name": data.get("groupName"),
            "categories": _coerce_list(data.get("categories")),
            "sender_name": data.get("senderName"),
        })

    # Calendar: group by child profile id, include full event details
    events_by_child: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in calendar_events:
        normalized = _normalize_calendar_event(event)
        for profile_id in normalized["belongs_to_profiles"]:
            events_by_child[str(profile_id)].append(normalized)

    # MinUddannelse ugebrev (week letter) - keyed by first name
    weekplans_by_name: dict[str, Any] = {}
    for person in _coerce_list(weekplans.get("personer")):
        name = str(person.get("navn", "")).split()[0].lower()
        institutions = _coerce_list(person.get("institutioner"))
        ugebreve = _coerce_list(institutions[0].get("ugebreve") if institutions else [])
        content = ugebreve[0].get("indhold") if ugebreve else None
        if name:
            weekplans_by_name[name] = content

    # EasyIQ - keyed by user_id
    easyiq_by_user: dict[str, list[dict[str, Any]]] = {}
    for user_id, payload in easyiq.items():
        events = []
        for item in _coerce_list((payload or {}).get("Events")):
            events.append({
                "title": item.get("title") or item.get("ownername"),
                "description": item.get("description"),
                "start": item.get("start"),
                "end": item.get("end"),
                "item_type": item.get("itemType"),
            })
        easyiq_by_user[user_id] = events

    normalized_easyiq_links = []
    for panel in _coerce_list(easyiq_links_raw.get("panels")):
        panel_name = panel.get("name")
        for link in _coerce_list(panel.get("links")):
            normalized_easyiq_links.append({
                "panel_name": panel_name,
                "name": link.get("name"),
                "url": link.get("url"),
                "icon_url": link.get("iconpath"),
                "scope": link.get("scope"),
                "sso_to_school_portal": link.get("ssoaulatoschoolportal"),
            })

    # New providers - keyed by first name (lowercase)
    meebook_by_name = _normalize_meebook(meebook_raw)
    mu_opgaver_by_name = _normalize_mu_opgaver(mu_opgaver_raw)
    huskelisten_by_name = _normalize_huskelisten(huskelisten_raw)

    normalized_children: list[dict[str, Any]] = []
    for child in children:
        first_name = str(child.get("name", "")).split()[0].lower()
        child_id = str(child.get("child_id", ""))
        user_id = str(child.get("user_id", ""))
        main_group_key = _normalize_class_name(str(child.get("main_group_name") or ""))
        normalized_children.append(
            {
                "child_id": child_id,
                "user_id": user_id,
                "name": child.get("name"),
                "institution": child.get("institution"),
                "daily_overview": _coerce_list(child.get("daily_overview")),
                "calendar_events": sorted(
                    events_by_child.get(child_id, []),
                    key=lambda e: e.get("start") or "",
                ),
                "week_letter": weekplans_by_name.get(first_name),
                "easyiq_weekplan": easyiq_by_user.get(user_id, []),
                "meebook_weekplan": meebook_by_name.get(first_name, []),
                "tasks": mu_opgaver_by_name.get(first_name, []),
                "reminders": huskelisten_by_name.get(first_name, []),
                "docendo_weekplan": docendo_by_class.get(main_group_key, []),
                "meebook_books": meebook_books_by_name.get(first_name, []),
                "meebook_notifications": list(meebook_notif_by_name.get(first_name, [])),
            }
        )

    thread_items = _coerce_list(threads.get("threads") or threads.get("results"))
    normalized_threads = []
    unread_count = 0
    for thread in thread_items:
        unread = bool(thread.get("isUnread") or thread.get("unread") or thread.get("hasUnreadMessages"))
        if unread:
            unread_count += 1
        normalized_threads.append(
            {
                "id": thread.get("id") or thread.get("threadId"),
                "subject": thread.get("subject") or thread.get("headline"),
                "last_message_at": thread.get("lastMessageDate") or thread.get("lastActivityTime"),
                "unread": unread,
                "participants": _coerce_list(thread.get("participants")),
                "preview": thread.get("snippet") or thread.get("messagePreview"),
            }
        )

    normalized_threads.sort(key=lambda item: item.get("last_message_at") or "", reverse=True)

    return {
        "generated_at": snapshot.get("generated_at") or datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "days_ahead": snapshot.get("days_ahead", 14),
        "available_widgets": _coerce_list(snapshot.get("available_widgets")),
        "provider_support": dict(snapshot.get("provider_support") or {}),
        "children": normalized_children,
        "messages": {
            "unread_threads": unread_count,
            "threads": normalized_threads,
        },
        "posts": normalized_posts,
        "notifications": normalized_notifications,
        "important_dates": normalized_important_dates,
        "birthdays": normalized_birthdays,
        "easyiq_links": normalized_easyiq_links,
        "available_sources": {
            "calendar": bool(calendar_events),
            "week_letter": bool(weekplans_by_name),
            "easyiq": any(bool(v) for v in easyiq_by_user.values()),
            "easyiq_links": bool(normalized_easyiq_links),
            "meebook": bool(meebook_by_name),
            "tasks": bool(mu_opgaver_by_name),
            "reminders": bool(huskelisten_by_name),
            "posts": bool(normalized_posts),
            "notifications": bool(normalized_notifications),
            "important_dates": bool(normalized_important_dates),
            "birthdays": bool(normalized_birthdays),
        },
    }
