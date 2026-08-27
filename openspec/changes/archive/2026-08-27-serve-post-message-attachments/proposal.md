## Why

News posts and thread messages often contain only a short introduction while the actionable information lives in an attached PDF, document, image, or other file. The MCP server currently reveals that attachments exist but gives an AI agent no supported way to retrieve their bytes, so summaries and answers can omit the most important content.

## What Changes

- Expose structured attachment descriptors on news posts and individual thread messages, including a stable MCP resource URI, filename, media type, and size when Aula supplies them.
- Add authenticated, read-only MCP resource retrieval for attachment URIs so an MCP client can open the actual file content.
- Resolve Aula's short-lived attachment download URLs only when the resource is read; do not expose access tokens, cookies, or signed upstream URLs in tool output.
- Enforce bounded downloads, validate that the requested attachment belongs to an accessible post or thread message, and return clear errors for missing, expired, oversized, or unauthorized files.
- Preserve existing post pagination, message pagination, attachment counts, and authentication behavior.

## Capabilities

### New Capabilities
- `aula-attachment-resources`: Discover and read authenticated file attachments belonging to AULA news posts and message-thread messages through MCP resource URIs.

### Modified Capabilities
- `posts`: Include structured attachment descriptors, in addition to the existing attachment count, in normalized post output.

## Impact

- `aula_mcp/client.py`: authenticated binary download support, attachment URL resolution, ownership validation, and response metadata handling.
- `aula_mcp/normalize.py`: normalized post attachment descriptors.
- `aula_mcp/server.py`: MCP resource capability advertisement, resource URI parsing, and `resources/read` handling; thread-message and post results expose usable resource URIs.
- `tests/test_aula_mcp.py`: client, normalization, protocol, security, size-limit, and error-path coverage.
- `README.md`: document attachment discovery, resource reading, limits, and privacy implications.
- No new runtime dependency is expected; the implementation can use the existing Python standard-library HTTP and base64 support.
