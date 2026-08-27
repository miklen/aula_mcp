## 1. Attachment Contract and Fixtures

- [x] 1.1 Capture and sanitize an authenticated news-post attachment payload plus its browser download request and complete redirect chain, without retaining tokens, cookies, signed query values, or document content.
- [x] 1.2 Capture and sanitize an authenticated thread-message attachment payload plus its browser download request and complete redirect chain, without retaining tokens, cookies, signed query values, or document content.
- [x] 1.3 Record and review an endpoint/field map for both flows: parent lookup method, attachment identifiers, metadata fields, URL-resolution method, required auth state/headers, trusted HTTPS hosts, and redirects; block implementation or narrow scope if either flow remains unconfirmed.
- [x] 1.4 Add sanitized fixtures covering the confirmed fields plus missing optional metadata, malformed entries, and expired or unavailable download references.
- [x] 1.5 Add a shared attachment descriptor/URI helper that normalizes only confirmed post and message fields, percent-encodes opaque identifiers, and excludes upstream URLs.
- [x] 1.6 Add unit tests for descriptor defaults, malformed-entry omission, URI round-tripping, and signed URL redaction.

## 2. Authenticated Attachment Client

- [x] 2.1 Implement the confirmed parent lookup flows for posts and thread messages, including bounded traversal if no single-parent endpoint is available.
- [x] 2.2 Implement resource resolution that revalidates current parent access, verifies the attachment belongs to it, and returns only fresh internal download metadata.
- [x] 2.3 Implement bounded binary HTTP retrieval with HTTPS/credential validation, the trace-derived host and redirect allowlist, confirmed auth handling, media-type detection, timeout handling, and the 25 MiB declared and streamed size limits.
- [x] 2.4 Preserve the existing token-refresh, session-priming, and reauthentication behavior while resolving post and message attachments.

## 3. Tool and Overview Attachment Discovery

- [x] 3.1 Decorate `aula_get_posts` results with attachment descriptors while preserving post fields, pagination, and attachment counts.
- [x] 3.2 Decorate each message returned by `aula_get_thread_messages` with attachment descriptors that include thread and message provenance.
- [x] 3.3 Extend `normalize_overview()` posts with an `attachments` list while retaining the existing `attachment_count` behavior and empty-data handling.
- [x] 3.4 Add tests proving post, thread-message, and overview responses expose descriptors but never upstream attachment URLs or query parameters.

## 4. MCP Resource Protocol

- [x] 4.1 Advertise the MCP resources capability and implement strict parsing for post and message attachment resource URIs.
- [x] 4.2 Implement `resources/read` success responses with URI, media type, and base64 blob content, without persisting attachment bytes to disk.
- [x] 4.3 Map malformed URIs, missing parents/attachments, unsafe targets, oversized files, authentication failures, and upstream failures to sanitized JSON-RPC errors.
- [x] 4.4 Add protocol tests for post and message reads, unknown media types, forged ownership, unavailable parents, reauthentication guidance, and absence of global attachment listing.

## 5. Security and Verification

- [x] 5.1 Add binary-download tests for declared and streamed size overflow, non-HTTPS URLs, URL credentials, unapproved hosts, unsafe redirects, timeouts, and error redaction.
- [x] 5.2 Update `README.md` with attachment discovery/read usage, the 25 MiB limit, supported parent types, and the privacy implications of sending document content to the connected MCP client.
- [x] 5.3 Run the complete unit test suite and verify existing post, message, authentication, and JSON-RPC behavior remains compatible.
