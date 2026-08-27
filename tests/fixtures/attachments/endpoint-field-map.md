# Sanitized Aula attachment endpoint and field map

Captured 2026-08-27 through the authenticated repository client. All identifiers,
names, path values, signed query values, cookies, tokens, message/post text, and
document bytes are omitted or synthetic.

| Concern | News post | Thread message |
| --- | --- | --- |
| Parent lookup | `posts.getAllPosts`, scoped by active institution profile IDs and paginated with `index`/`limit` | `messaging.getMessagesForThread`, scoped by `threadId` and paginated with `page`/`pageSize` |
| Parent ID | `post.id` | caller's thread ID plus `message.id` |
| Attachment ID | `attachments[].id` | `attachments[].id` |
| Display name | `attachments[].name`, falling back to `attachments[].file.name` | `attachments[].name`, falling back to `attachments[].file.name` |
| Payload MIME type | Not present | Not present |
| Payload byte size | Not present | Not present |
| Fresh download reference | `attachments[].file.url` on each parent lookup | `attachments[].file.url` on each parent lookup |
| Download metadata | Response `Content-Type` and `Content-Length` | Response `Content-Type` and `Content-Length` |
| Authentication context | Existing OAuth/session lifecycle; observed browser-equivalent request includes matching Aula cookies, CSRF token, Origin, and Referer | Existing OAuth/session lifecycle; observed browser-equivalent request includes matching Aula cookies, CSRF token, Origin, and Referer |
| Trusted HTTPS host | `media-prod.aula.dk` | `media-prod.aula.dk` |
| Redirect chain | Direct `200`; no redirects observed | Direct `200`; no redirects observed |

The download references are CloudFront-style signed URLs containing `Expires`,
`Key-Pair-Id`, `Signature`, `response-content-disposition`, and
`response-content-type`. They are internal-only and must never appear in MCP tool
or error output. No confirmed single-post endpoint was observed, so post
revalidation uses bounded traversal of the scoped paginated list. Message
revalidation uses the confirmed thread-specific method and bounded page traversal.
