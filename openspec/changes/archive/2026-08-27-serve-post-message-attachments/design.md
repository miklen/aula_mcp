## Context

`aula_get_posts` and `aula_get_thread_messages` already receive attachment metadata from Aula, but the normalized overview reduces post attachments to `attachment_count` and the MCP server has no binary-resource handler. Independent Aula clients indicate that attachments can be downloaded through short-lived signed object-storage URLs, but this repository does not yet contain sanitized post and message attachment payloads or a confirmed download trace. Returning upstream URLs directly would couple agents to expiring credentials and disclose bearer-like links in conversation context.

The server is local-first, uses a handwritten MCP JSON-RPC implementation over stdio, and currently advertises only tools. The existing authentication layer already refreshes access tokens, persists cookies, and primes portal sessions for message access; attachment retrieval must preserve those paths. MCP's `resources/read` response supports binary content as a base64 `blob`, which gives clients a standard way to open a PDF, office document, image, or other attachment without writing school data to a shared directory. Before implementing Aula-specific retrieval, sanitized live traffic must confirm the attachment fields, resolution endpoints, authorization requirements, redirect chain, and storage hosts for both supported parent types.

## Goals / Non-Goals

**Goals:**

- Make attachments on posts and individual thread messages discoverable through a consistent descriptor.
- Let MCP clients retrieve attachment bytes through authenticated, read-only `resources/read` calls.
- Keep upstream signed URLs, cookies, and access tokens out of tool and resource responses.
- Reject forged, stale, oversized, or unsafe attachment requests with predictable errors.
- Preserve existing tool inputs, pagination, and attachment counts.

**Non-Goals:**

- Parsing, OCR, summarization, virus scanning, or format conversion inside the MCP server.
- Uploading, replacing, or deleting Aula attachments.
- Serving gallery media, secure documents, calendar attachments, or third-party widget files in this change.
- Persisting downloaded attachments to disk or maintaining a long-lived attachment cache.
- Listing every attachment through `resources/list`; attachments remain discoverable in their parent post or message.

## Decisions

### 1. Use MCP resources for binary delivery

The server will advertise the MCP `resources` capability and handle `resources/read`. A successful read returns one resource content entry containing the requested URI, the detected media type, and a base64 `blob`.

An attachment tool that returned base64 inside JSON text was considered, but it would make binary data part of an LLM-facing text result, inflate token context, and duplicate the MCP resource contract. Writing files to a local cache and returning paths was also considered, but paths are not portable across MCP client sandboxes and would leave sensitive school documents on disk.

### 2. Give each attachment a stable, provenance-bearing URI

Attachment descriptors will contain:

- `id`: Aula's opaque attachment identifier as a string
- `file_name`: the display filename when available
- `mime_type`: Aula's media type when available, otherwise `application/octet-stream`
- `size_bytes`: the declared byte length when available, otherwise `null`
- `resource_uri`: a server-generated URI

Post URIs use `aula://attachments/post/{post_id}/{attachment_id}`. Message URIs use `aula://attachments/message/{thread_id}/{message_id}/{attachment_id}`. URI path segments are percent-encoded and parsed as opaque identifiers; callers cannot supply an upstream URL.

Including the parent identifiers lets the server re-fetch the parent and prove that the attachment is still visible to the authenticated user. A process-local registry was considered, but it would make URIs fail after server restarts and could retain expiring signed URLs.

### 3. Make endpoint discovery an implementation gate

Implementation begins by capturing sanitized responses for a post with a file attachment and a thread message with a file attachment, followed by their browser download request and redirect chain. The capture must establish:

- attachment ID, filename, media-type, size, and download-reference fields;
- whether a fresh download URL is returned in parent content or requires a separate API method;
- whether a single-post lookup is supported and sufficient, or whether post access must be resolved through another scoped endpoint;
- whether message resolution requires the thread ID, message ID, attachment ID, or another media identifier;
- which requests require Aula cookies, access tokens, CSRF headers, or only the signed URL; and
- the expected HTTPS hosts and redirects used for file delivery.

These findings will be recorded as sanitized fixtures and an endpoint/field map in the test suite. Implementation of the resolver is blocked until both post and message flows are known. If one parent type cannot be confirmed, that type remains unimplemented rather than being inferred from the other.

When a resource is read, the server will use the confirmed parent-specific flow to revalidate that the current session can access the identified parent and that the requested attachment belongs to it. Only fresh metadata obtained through that flow may supply the internal download target.

Revalidation may add one or more Aula metadata requests before each download, but prevents an attachment URI from becoming an authorization bypass and refreshes expiring download references. The existing auth-refresh and message-session behavior remains authoritative for these lookups.

### 4. Centralize tolerant attachment-field normalization

A single client/helper layer will translate attachment objects from posts and messages into the descriptor schema. It will support only the concrete fields or aliases confirmed by the discovery fixtures and omit malformed entries that have no attachment ID. Post normalization and thread-message response decoration will call the same helper so URI construction, filename handling, and metadata defaults do not drift.

Tool responses will not include the upstream download URL, including inside otherwise raw thread-message or post attachment objects. Non-attachment fields remain unchanged.

### 5. Stream bounded HTTPS downloads without persistence

Binary retrieval will use a `_request_bytes` path separate from `_request_json`, because content must not be UTF-8 decoded or JSON parsed. It will:

- accept only an HTTPS URL obtained from freshly resolved Aula metadata;
- reject URL credentials and hosts outside an allowlist derived from the confirmed Aula download traces, including after redirects;
- use the existing request timeout and response-cookie handling where applicable;
- preserve the upstream `Content-Type` when valid;
- reject a declared `Content-Length` over 25 MiB before reading;
- read in chunks and abort if the actual body exceeds 25 MiB;
- keep bytes in memory only long enough to encode the MCP response.

The 25 MiB limit balances ordinary school PDFs and office files against base64 expansion and stdio memory use. Chunked MCP streaming is not available in the current server protocol.

### 6. Map failures to clear MCP errors

Malformed or unsupported resource URIs, missing parents, missing attachments, unsafe download targets, and oversize files will produce JSON-RPC errors without exposing upstream URLs or response bodies. Authentication failures retain the existing reauthentication guidance. Upstream failures are sanitized through `AulaApiError`.

## Risks / Trade-offs

- [Aula uses undocumented attachment fields and resolution endpoints] -> Treat sanitized discovery of both supported flows as an implementation gate; do not infer one parent type from the other.
- [A single-parent lookup may not exist or may not return fresh attachment metadata] -> Use the confirmed scoped lookup flow even if it requires bounded list traversal, and document the resulting request cost.
- [Object-storage hostnames can change] -> Build the initial allowlist from confirmed traces, keep it explicit and tested, and report rejected hosts without logging query strings; update it from new observed traces when Aula changes providers.
- [Base64 increases a 25 MiB file to roughly 33 MiB] -> Enforce the pre-encoding limit and avoid duplicate in-memory copies where practical; callers can choose not to read large attachments.
- [A parent can change or be deleted between discovery and read] -> Re-resolve ownership on every read and return a not-found error rather than using stale metadata.
- [Some MCP clients may not expose binary resources conveniently] -> Use the standard `resources/read` shape and retain rich descriptors so clients can identify unsupported cases; do not add a bespoke text/base64 tool in the first version.
- [Attachments contain sensitive child and school data] -> Keep downloads on demand, avoid disk persistence and URL leakage, and document that resource content is shared with the connected MCP client/AI provider.

## Migration Plan

1. Capture and sanitize a real post attachment flow and a real thread-message attachment flow, then record the endpoint/field map, auth requirements, redirects, and trusted hosts as fixtures.
2. Review the captures before implementation; stop or narrow scope if either supported flow remains unknown.
3. Add descriptor normalization and authenticated binary retrieval using only the confirmed flows, without changing existing public tool inputs.
4. Decorate post and thread-message outputs with descriptors while retaining `attachment_count` and existing fields.
5. Advertise resources and add `resources/read` request handling.
6. Add tests for both parent types, auth refresh, URI validation, signed URL redaction, content type, missing files, and both declared and streamed size overflow.
7. Update user documentation and run the complete test suite.

Rollback consists of removing the resource capability/handler and descriptor fields. Existing clients remain compatible because current tool names, inputs, and fields are preserved.

## Open Questions

- What are the exact attachment ID, filename, media-type, size, and download-reference fields for posts and thread messages?
- Does Aula provide a supported single-post lookup with fresh attachment metadata, or must post ownership be resolved through a scoped list endpoint?
- Do message files download directly from metadata, through a separate Aula API method, or through another media identifier?
- Which cookies, tokens, headers, hosts, and redirects are required for each download flow?

These questions must be answered by sanitized authenticated captures before the Aula-specific resolver is implemented. They do not change the public descriptor or MCP resource contract.
