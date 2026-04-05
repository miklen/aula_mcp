## 1. Plugin Foundation

- [x] 1.1 Choose the Claude Cowork MCP plugin packaging/layout and scaffold the server entrypoint, config, and dependency manifest.
- [x] 1.2 Define the local credential state format and storage location for access tokens, refresh tokens, session cookies, and auth metadata.
- [x] 1.3 Split the implementation into auth/session, AULA API client, and MCP tool modules with clear interfaces.

## 2. Authentication And Session Lifecycle

- [x] 2.1 Implement startup credential loading and the decision path for reuse, refresh, or interactive reauthentication.
- [x] 2.2 Implement refresh-token based access token renewal against the AULA token endpoint and persist updated token metadata.
- [x] 2.3 Implement the interactive MitID bootstrap flow by reusing or extracting the existing local capture logic to store a fresh authenticated session.
- [x] 2.4 Implement failure handling for expired refresh tokens and stale session-only fallbacks so the plugin returns a clear reauthentication requirement.
- [x] 2.5 Redact sensitive values from logs and verify that secret material is not exposed through normal diagnostics.

## 3. AULA Client And MCP Tools

- [x] 3.1 Implement an authenticated AULA client that wraps the frontend endpoints needed for child overview data.
- [x] 3.2 Add normalization code that maps raw AULA responses into stable child-centric structures for messages, schedules, weekly plans, tasks, and related school context.
- [x] 3.3 Define and implement the MCP tools for overview retrieval and any supporting targeted queries needed by Claude Cowork.
- [x] 3.4 Ensure every tool validates session state before querying and surfaces reauthentication requirements when automatic recovery fails.

## 4. Validation And Documentation

- [x] 4.1 Test first-run login, successful token refresh, expired refresh-token recovery, and restart behavior with persisted credentials.
- [x] 4.2 Test overview queries against accounts with representative AULA data, including missing/empty categories and multiple-child responses.
- [x] 4.3 Document plugin setup, MitID reauthentication behavior, credential storage expectations, and known limitations around undocumented AULA APIs.
