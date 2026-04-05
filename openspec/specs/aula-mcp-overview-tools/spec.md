# aula-mcp-overview-tools Specification

## Purpose
TBD - created by archiving change add-aula-cowork-mcp-plugin. Update Purpose after archive.
## Requirements
### Requirement: Child overview retrieval
The MCP plugin SHALL provide a tool that returns a normalized overview of the user's children and their current school-related information available through AULA.

#### Scenario: Overview request with active session
- **WHEN** Claude Cowork invokes the overview tool while the plugin has a valid authenticated session
- **THEN** the plugin returns structured child-centric data assembled from the relevant AULA sources

#### Scenario: Multiple children in AULA
- **WHEN** the authenticated account is associated with more than one child
- **THEN** the overview result includes separate entries for each child rather than merging their data ambiguously

### Requirement: School information coverage
The MCP plugin SHALL expose enough AULA-backed information for Claude Cowork to summarize the status of each child, including at minimum relevant messages, schedules or calendars, weekly plans, and pending tasks when those data are available.

#### Scenario: Data source available in AULA
- **WHEN** AULA returns messages, schedules, weekly plans, or tasks for a child
- **THEN** the plugin includes those items in the normalized response using stable field names and source labels

#### Scenario: Data source unavailable for a child
- **WHEN** one of the expected data categories is unavailable or empty for a child
- **THEN** the plugin returns an explicit empty or unavailable value instead of failing the whole overview request

### Requirement: MCP-friendly tool contracts
The MCP plugin SHALL expose its AULA queries through explicit MCP tool definitions with documented inputs and predictable outputs suitable for LLM consumption.

#### Scenario: Tool schema inspection
- **WHEN** a client inspects the plugin's tool definitions
- **THEN** it can discover the purpose, inputs, and response shape of each AULA tool without reading implementation code

#### Scenario: Tool call returns data
- **WHEN** Claude Cowork calls an AULA tool successfully
- **THEN** the response uses normalized JSON-compatible structures rather than opaque frontend blobs where practical

### Requirement: Auth-aware query handling
The MCP plugin SHALL ensure that AULA query tools only execute against a valid authenticated session and SHALL surface reauthentication requirements clearly when the session cannot be restored automatically.

#### Scenario: Query with expired refresh path
- **WHEN** Claude Cowork calls an AULA tool and the plugin cannot restore a valid session automatically
- **THEN** the tool response indicates that user reauthentication is required before the query can proceed

#### Scenario: Query after automatic refresh
- **WHEN** Claude Cowork calls an AULA tool and the plugin refreshes the access token as part of request preparation
- **THEN** the tool completes normally after the refresh succeeds

