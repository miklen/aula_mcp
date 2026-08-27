# aula-attachment-resources Specification

## Purpose
Define how clients discover and securely download private AULA post and message attachments through MCP resources.

## Requirements

### Requirement: Attachment discovery on supported parent content
The system SHALL expose a structured attachment descriptor for each valid file attachment returned on an AULA news post or individual message in a thread. Each descriptor SHALL include `id`, `file_name`, `mime_type`, `size_bytes`, and a server-generated `resource_uri`; unavailable optional metadata SHALL be represented predictably, and upstream download URLs SHALL NOT be returned.

#### Scenario: Post attachment is discoverable
- **WHEN** `aula_get_posts` returns a post containing a valid attachment
- **THEN** the post contains an attachment descriptor whose resource URI identifies that post and attachment

#### Scenario: Message attachment is discoverable
- **WHEN** `aula_get_thread_messages` returns a message containing a valid attachment
- **THEN** the message contains an attachment descriptor whose resource URI identifies that thread, message, and attachment

#### Scenario: Malformed attachment metadata is isolated
- **WHEN** a post or message contains an attachment entry without an attachment identifier
- **THEN** the system omits that entry without failing the parent tool response

#### Scenario: Signed URL is not disclosed
- **WHEN** Aula includes a signed or authenticated download URL in attachment metadata
- **THEN** tool output contains the server-generated resource URI but not the upstream URL or its query parameters

### Requirement: Attachment resource reading
The MCP server SHALL advertise resource support and SHALL resolve a supported attachment `resource_uri` through `resources/read`, returning the file as a base64 `blob` with its URI and media type.

#### Scenario: PDF attachment is read
- **WHEN** a client reads a valid resource URI for an accessible PDF attachment
- **THEN** the server returns the complete PDF bytes as a base64 blob with media type `application/pdf`

#### Scenario: Unknown media type is read
- **WHEN** a valid attachment has no usable media type in Aula metadata or its download response
- **THEN** the server returns the blob with media type `application/octet-stream`

#### Scenario: Attachments are not globally listed
- **WHEN** a client needs to discover available post or message attachments
- **THEN** the client uses the relevant post or thread-message tool rather than receiving all private attachments through `resources/list`

### Requirement: Attachment ownership validation
The system SHALL use a confirmed parent-specific AULA lookup flow for every resource read to revalidate current access to the identified post or thread message and SHALL download bytes only when the requested attachment identifier is present on that parent content.

#### Scenario: Accessible attachment is validated
- **WHEN** the requested attachment still belongs to the identified post or message and the current user can access that parent
- **THEN** the server resolves fresh attachment metadata through the confirmed flow and downloads the file

#### Scenario: Forged attachment URI is rejected
- **WHEN** an attachment identifier is not present on the post or message named by the resource URI
- **THEN** the server returns a not-found resource error and performs no attachment download

#### Scenario: Parent is no longer accessible
- **WHEN** the current session cannot access the post or thread identified by a resource URI
- **THEN** the server returns a sanitized authorization or not-found error without disclosing attachment metadata

### Requirement: Safe bounded attachment download
The system SHALL download attachments only from validated HTTPS targets derived from fresh Aula metadata, SHALL reject URL credentials and unapproved hosts or redirects, and SHALL limit each decoded attachment body to 25 MiB.

#### Scenario: Declared file exceeds the limit
- **WHEN** a validated download response declares a `Content-Length` greater than 25 MiB
- **THEN** the server rejects the resource before reading its body

#### Scenario: Streamed file exceeds the limit
- **WHEN** a validated download response has no trustworthy length and the bytes read exceed 25 MiB
- **THEN** the server aborts the download and returns an oversized-resource error

#### Scenario: Unsafe target is rejected
- **WHEN** fresh attachment metadata or a redirect points to a non-HTTPS URL, contains URL credentials, or uses an unapproved host
- **THEN** the server rejects the resource without sending credentials or attachment data to that target

### Requirement: Attachment authentication and error behavior
Attachment metadata resolution and downloads SHALL use the existing AULA authentication lifecycle and SHALL return sanitized errors that do not contain access tokens, cookies, signed URLs, or upstream response bodies.

#### Scenario: Session refresh succeeds
- **WHEN** attachment metadata resolution encounters an expired access token that can be refreshed
- **THEN** the system refreshes and primes the session through the existing auth path before retrying the resource read once

#### Scenario: Reauthentication is required
- **WHEN** the session cannot be restored while reading an attachment resource
- **THEN** the server returns an authentication error that indicates reauthentication is required

#### Scenario: Upstream download fails
- **WHEN** the validated upstream attachment download returns an error or times out
- **THEN** the server returns a sanitized resource error without exposing the signed download URL or response body
