# ADR 0001: Use a Python Polar core with MCP and agent adapters

- Status: Proposed
- Date: 2026-08-20
- Related research: [Polar MCP landscape](../../research/polar-mcp-landscape.md)

## Context

The project has two horizons:

- In the near term, verify that querying data from a Polar Pacer through a local MCP server is useful in Claude Code.
- Later, support a web application and an iOS application whose agent runs through the Claude Agent SDK.

The required Polar data access is read-only. Python is preferred over TypeScript. Polar credentials and health data should not pass through an MCP service operated by somebody else.

These horizons need different delivery mechanisms but the same domain behavior: OAuth, Polar API requests, pagination, validation, normalization, caching, privacy controls, and model-friendly response shaping. If that behavior lives inside an MCP server, the future application backend would either depend on the MCP process or duplicate the implementation.

The [Claude Agent SDK supports Python custom tools through an in-process MCP server](https://code.claude.com/docs/en/agent-sdk/custom-tools). Anthropic describes the Agent SDK as appropriate for agents embedded in a backend and describes a hosted agent as a process with its own session and lifecycle concerns in its [Agent SDK hosting guidance](https://platform.claude.com/cookbook/claude-agent-sdk-07-hosting-the-agent). This makes a backend adapter a more suitable product boundary than embedding the agent or its credentials in an iOS client.

## Decision

Build the durable implementation as a reusable Python Polar core. MCP, the Claude Agent SDK, command-line utilities, and any future HTTP API will be thin adapters around that core.

Use an existing local MCP server for the first proof of concept rather than building the durable implementation before MCP usefulness has been demonstrated. The current first choice is [davidmosiah/polar-mcp](https://github.com/davidmosiah/polar-mcp), run locally over `stdio` and restricted to an allow-list of read-only tools. Its TypeScript implementation is acceptable for this disposable experiment; it does not determine the language of this repository.

If the proof of concept succeeds, use this conceptual structure:

```text
polar-mcp/
├── polar_core/        OAuth, API clients, models, cache, privacy policy
├── adapters/
│   ├── mcp/           Local stdio MCP for Claude Code and Codex
│   ├── agent/         Claude Agent SDK tools for the application backend
│   └── cli/           Authentication and diagnostics outside the agent
└── applications/
    ├── backend/       Authentication, user isolation, sessions, HTTP API
    ├── web/           Web client
    └── ios/           iOS client and optional Polar BLE integration
```

The directory names are illustrative. The architectural boundaries are the decision.

### Repository implementation

As of 2026-08-20, the repository implements the durable boundary described above:

- [`polar_core`](../../../src/polar_core/) owns OAuth refresh, version-specific API clients,
  normalized result envelopes, request limits, an in-memory cache, and privacy filtering.
- The [`MCP adapter`](../../../src/adapters/mcp/server.py) exposes five annotated read-only tools
  over `stdio`. Its schemas do not accept authentication, raw-data, or location operations.
- The [`Agent SDK adapter`](../../../src/adapters/agent/tools.py) exposes the same service calls as
  an in-process SDK MCP server without launching the `stdio` process.
- The [`authentication CLI`](../../../src/adapters/cli/main.py) performs consent URL generation,
  code exchange, and non-secret status checks outside the agent boundary.
- The [`tests`](../../../tests/) verify request chunking, refresh behavior, token-file permissions,
  response bounds, provenance, redaction, and tool signatures without using live Polar data.
  Optional-integration checks additionally verify adapter construction and read-only annotations.

This implementation does not by itself satisfy the live Polar Pacer proof of concept below. The
ADR therefore remains `Proposed` until those checks are completed.

### Polar APIs

Use the [Polar AccessLink Dynamic API v4](https://www.polar.com/polar-api-v4/) as the primary cloud API. Isolate version-specific API code so [AccessLink v3](https://www.polar.com/accesslink-api/) can complement it when a required endpoint or export is unavailable in v4. For example, the v3 documentation currently includes dedicated Cardio Load, SleepWise, and exercise-export resources.

The core must own credential refresh. Polar documents v4 access tokens as valid for 12 hours and renewed with a refresh token. Credentials must never be included in an MCP result, model prompt, application log, or client-side bundle.

### Read-only boundary

Only data-reading operations will be agent-callable. OAuth consent, token exchange, account connection, diagnostics that reveal sensitive configuration, and credential revocation belong in an explicit CLI or authenticated settings flow.

Every agent-facing tool must:

- be marked read-only when the adapter supports tool annotations;
- enforce bounded date ranges and response sizes;
- return structured data with provenance and units;
- keep access tokens, refresh tokens, client secrets, and Polar user identifiers out of results;
- redact precise location by default;
- require explicit user action before returning raw or location-bearing data.

### Application boundary

The future web and iOS clients will call a backend. The backend will hold the Anthropic credential, Polar client secret, encrypted per-user Polar tokens, authorization policy, and Claude Agent SDK process.

Anthropic instructs developers to keep API keys out of client-side code in its [credential guidance](https://platform.claude.com/docs/en/intro). The same boundary is required for the Polar client secret.

The Agent SDK adapter may expose the same Python service functions as in-process MCP tools. It does not need to launch the local `stdio` server for each application request.

### Polar Pacer and BLE

Historical training, sleep, activity, and recovery data will come through Polar Flow and AccessLink. Direct BLE is a separate, optional iOS capability for live measurements.

Polar lists the Polar Pacer among watches that support streaming some data types through the Polar BLE SDK. However, [Polar's watch instructions](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/UsingSDKWithWatches.md) require explicit pairing and sharing steps, and streaming starts only from an exercise-wait view. BLE therefore does not replace normal Polar Flow synchronization or the AccessLink integration.

## Data flows

```text
Proof of concept

Polar Pacer -> Polar Flow -> local MCP over stdio -> Claude Code -> Anthropic

Future application

Polar Flow -> Python Polar core -> Claude Agent SDK backend -> web / iOS
                         |
                         +-> MCP adapter -> Claude Code / Codex

Optional live measurements

Polar Pacer -> BLE -> iOS
```

Running MCP locally removes an unknown MCP operator from the path. It does not make the complete interaction local: the watch normally synchronizes through Polar Flow, and tool results selected for a Claude request are sent to Anthropic.

## Consequences

### Positive

- Polar behavior is implemented and tested once.
- Claude Code can validate the interaction model before the product backend exists.
- MCP remains replaceable and does not become the domain layer.
- Python can be used for the core, MCP adapter, and Agent SDK adapter.
- Secrets and user isolation have a clear server-side boundary.
- The iOS app can use native BLE without coupling BLE concerns to historical cloud synchronization.

### Negative

- The system has explicit core and adapter boundaries, which adds initial structure.
- The future product requires a backend even if the first MCP experiment runs entirely on the developer machine.
- Supporting both AccessLink versions may require two API adapters and normalized internal models.
- Multi-user operation will later require encrypted token storage, authorization, consent, deletion, and background synchronization.

## Alternatives considered

### Adopt an existing MCP as the permanent backend

Rejected as the default architecture. Existing projects are useful for validation and as implementation references, but none exactly combines the desired Python core, v4-first coverage, strictly read-only agent surface, and reuse across local MCP and an Agent SDK backend. The supporting [landscape review](../../research/polar-mcp-landscape.md) records the individual trade-offs.

### Build only an MCP server

Rejected. It would make a transport protocol the owner of Polar domain behavior and complicate reuse by the web and iOS backend.

### Let the web and iOS clients call Polar and Anthropic directly

Rejected. It would put long-lived service credentials and authorization policy in untrusted client environments and fragment the agent implementation across platforms.

### Use direct BLE as the primary Polar integration

Rejected. Polar Pacer BLE streaming is user-initiated and limited to a special watch state. It is useful for optional live experiences, not general historical health-data access.

## Validation before acceptance

Keep this ADR in `Proposed` status until a local proof of concept demonstrates all of the following:

- Claude Code connects to a locally running Polar MCP over `stdio`.
- At least sleep or recovery, activity, and training-session queries return real Polar Pacer data.
- The approved tool set is read-only.
- OAuth credentials never appear in model-visible tool results or logs.
- Large time series are bounded or summarized without losing access to structured detail.
- Precise GPS data is absent by default.
- The experiment is useful enough to justify maintaining a Polar integration.

After successful validation, change the status to `Accepted` and add the proof-of-concept date and implementation used. If the experiment is not useful, change the status to `Rejected` without building the Python core.

## Follow-up decisions

Separate ADRs should cover these choices when implementation begins:

- token storage and encryption;
- internal data model and local retention;
- API v4 versus v3 coverage by domain;
- multi-user backend and session isolation;
- whether live Polar Pacer BLE belongs in the first iOS prototype.
