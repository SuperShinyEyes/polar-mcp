# Polar MCP landscape

- Last reviewed: 2026-08-20
- Decision supported: [ADR 0001](../architecture/adr/0001-python-core-with-mcp-and-agent-adapters.md)

## Scope and limitations

This note reviews public repositories found through searches for Polar, Polar Flow, Polar AccessLink, and MCP. It assesses project documentation and visible repository structure. Private, deleted, unindexed, or package-registry-only projects may be absent. This is not a source-code security audit, dependency audit, or live authentication test.

Repository capabilities and maintenance status can change. Recheck a candidate before installing it, pin the reviewed revision, and inspect its credential and logging behavior locally.

## Project requirements

The target use case is:

- a Polar Pacer;
- broad read-only access to available Polar data;
- local execution, initially connected to Claude Code;
- no health data routed through an MCP service operated by somebody else;
- Python preferred over TypeScript for maintained project code;
- future reuse by a web application and an iOS application using the Claude Agent SDK;
- no direct BLE requirement for the first experiment.

## Conclusion

There is no need to build a new server merely to learn whether Polar data through MCP is useful.

[davidmosiah/polar-mcp](https://github.com/davidmosiah/polar-mcp) is currently the closest fit for a disposable local Claude Code experiment because it uses AccessLink v4, defaults to local `stdio`, handles OAuth locally, supports bounded summaries, and redacts GPS by default. It is TypeScript and exposes more than a strictly read-only data surface, so the experiment must use an explicit read-only tool allow-list and its CLI-based authentication flow.

No reviewed project exactly matches the intended long-term architecture. [Kymylyy/polar-accesslink](https://github.com/Kymylyy/polar-accesslink) comes closest structurally by separating a Python core from MCP and CLI adapters, but its documented data scope is narrow. [StuMason/polar-flow-server](https://github.com/StuMason/polar-flow-server) is the most complete Python self-hosted application, but it brings a database, web application, synchronization service, multi-user authentication, and remote MCP surface that are unnecessary for the first local test.

The recommended sequence is therefore:

1. Audit, pin, and run an existing server locally for the proof of concept.
2. Restrict Claude Code to read-only, non-location tools.
3. Decide whether the interaction is valuable.
4. If it is, build or adopt a reusable Python Polar core and place MCP and Agent SDK adapters around it.

## Evaluation criteria

Each candidate was considered against:

- ability to run locally without a third-party MCP operator;
- Claude Code compatibility, especially `stdio`;
- Polar API version and data breadth;
- Python versus TypeScript;
- read-only and credential boundaries;
- local persistence and large-response handling;
- suitability as a quick experiment;
- suitability as a reusable web and iOS product foundation;
- project and dependency licenses.

## MCP candidates

### davidmosiah/polar-mcp

Repository: [davidmosiah/polar-mcp](https://github.com/davidmosiah/polar-mcp)

- TypeScript, MIT licensed.
- Uses Polar AccessLink Dynamic API v4.
- Defaults to `stdio`; also offers loopback Streamable HTTP.
- Provides local setup, OAuth, diagnostics, summaries, and broad data-domain tools.
- Stores tokens in a local file with owner-only permissions according to its README.
- Offers optional SQLite caching and defaults to structured responses with GPS removed; raw data is opt-in.
- Includes daily and weekly summaries intended to bound model context.

Fit: best immediate proof-of-concept candidate. Do not adopt it automatically as the permanent implementation because the target maintained stack is Python. Its complete tool list also includes authentication, revocation, and local profile operations, so expose or approve only the read-only data tools for this experiment.

### StuMason/polar-flow-server

Repository: [StuMason/polar-flow-server](https://github.com/StuMason/polar-flow-server)

- Python, MIT licensed.
- Uses AccessLink v3 through the separate [StuMason/polar-flow](https://github.com/StuMason/polar-flow) Python client.
- Synchronizes documented Polar domains into PostgreSQL and computes personal baselines.
- Includes a Litestar REST API, HTMX administration interface, background synchronization, multi-user support, and Streamable HTTP MCP.
- Supports self-hosting with Docker and encrypts persisted tokens when configured for production.
- Its MCP surface includes local synchronization control as well as queries, so the agent surface is not side-effect-free even though synchronization reads rather than edits Polar health data.

Fit: strongest ready-made Python platform and a useful reference for archival synchronization, user isolation, and a future backend. It is substantially heavier than a local `stdio` experiment and would commit the project early to PostgreSQL and an application server.

### chanezgr/polar_mcp

Repository: [chanezgr/polar_mcp](https://github.com/chanezgr/polar_mcp)

- Python 3.10+, GPL-3.0 licensed.
- Uses the official AccessLink API and requires an existing access token.
- Caches API data in SQLite and exercise `.fit` files on disk.
- Exposes sport sessions, sampled time-series data, sleep, continuous heart rate, cardio load, activity, profile, and weight tools.
- Includes a GPS-route tool that returns sampled latitude and longitude.

Fit: a useful lightweight Python reference for FIT parsing, caching, and dynamic time-series sampling. It needs an external OAuth bootstrap, does not provide the v4-first design sought here, and its GPL license must be considered before copying or incorporating code. GPS would need to be disabled or redacted by default.

### Kymylyy/polar-accesslink

Repository: [Kymylyy/polar-accesslink](https://github.com/Kymylyy/polar-accesslink)

- Python 3.11+, MIT licensed.
- Explicitly separates `service` and `client` core modules from MCP and CLI adapters.
- Exposes structured response envelopes through both adapters.
- Documents activities, Cardio Load, and exercises, with optional samples, zones, routes, and TCX metadata.
- Uses a pre-obtained AccessLink token, with a separate one-time OAuth helper.

Fit: the closest architectural precedent for this repository and a candidate for detailed code study. Its documented domain coverage is too narrow for the desired “everything available” scope, and it is AccessLink v3-oriented rather than v4-first.

### NelsonNew/polar-mcp-server

Repository: [NelsonNew/polar-mcp-server](https://github.com/NelsonNew/polar-mcp-server)

- TypeScript, MIT licensed.
- Uses AccessLink v3 and documents 25 tools across exercises, sleep, recovery, activity, heart rate, training load, SleepWise, biosensing, and profile data.
- Presents a public Cloudflare Worker as its primary quick start.
- Can also be cloned, authenticated, and run locally with Claude Desktop.

Fit: broad v3 reference and locally runnable, but the hosted-first path conflicts with the privacy requirement. Its local mode uses an access token supplied in MCP configuration. It is not the preferred proof-of-concept while a local-first v4 option exists.

### mbentham/PolarMCP

Repository: [mbentham/PolarMCP](https://github.com/mbentham/PolarMCP)

- TypeScript, MIT licensed.
- Uses AccessLink v3 and runs as a local MCP process.
- Provides 13 tools for OAuth, user information, exercises, activity, heart rate, sleep, recovery, Cardio Load, and SleepWise.
- Preprocesses large sensor and time-series responses into bounded summaries such as pace splits and half-hour heart-rate buckets.
- Its documented OAuth exchange tool returns the Polar access token and user ID for the user to place in MCP configuration.

Fit: a good reference for model-context management. The model-facing OAuth design does not meet this project's credential boundary, where tokens must never appear in tool results.

### antsal06/pace-mcp

Repository: [antsal06/pace-mcp](https://github.com/antsal06/pace-mcp)

- Python, MIT licensed.
- The README identifies it as an archived reference implementation that operated from March through July 2026.
- Combined a native Polar AccessLink v3 and FIT integration with the third-party Terra wearable aggregator.
- Used FastMCP, FastAPI, PostgreSQL, Firebase Authentication, Stripe, Cloud Run, and a self-hosted OAuth 2.1 provider.
- Includes a postmortem about operational lessons.

Fit: not a current local connector choice. It is valuable later as a reference for remote MCP authorization and multi-user product operations, but its external services and product-sized stack conflict with the immediate local-only goal.

### Polar Coach AI

Repository: [Didier2024-hue/-mon-projet-Data-Engeneering-Polar](https://github.com/Didier2024-hue/-mon-projet-Data-Engeneering-Polar)

- Python, MIT licensed.
- Combines AccessLink ingestion, historical exports, InfluxDB, Grafana, a Flask and Claude chatbot, and a custom MCP server.
- Represents an end-to-end application prototype rather than a reusable Polar MCP package.

Fit: relevant as a later application and analytics reference, but too broad and infrastructure-heavy for the local MCP experiment.

## Adjacent Python projects

### StuMason/polar-flow

[StuMason/polar-flow](https://github.com/StuMason/polar-flow) is an async Python client that documents complete AccessLink v3 coverage, Pydantic models, strict typing, a CLI authentication helper, and tests. It is a strong candidate dependency or reference if the future core needs v3 endpoints or exercise exports. It does not cover Dynamic API v4.

### antsal06/polar-sync

[antsal06/polar-sync](https://github.com/antsal06/polar-sync) is a Python v3 synchronization library rather than an MCP server. It includes OAuth, FIT parsing, normalized storage, SQLite and PostgreSQL support, backfill, and incremental synchronization. It is relevant if permanent local history becomes a requirement.

## Garmin precedents

The Garmin ecosystem demonstrates the value of keeping the API layer separate from the MCP layer:

- [cyberjunky/python-garminconnect](https://github.com/cyberjunky/python-garminconnect) is a widely used Python API wrapper with authentication, token storage, many API methods, tests, and examples.
- [stitrace/garmin-mcp-server](https://github.com/stitrace/garmin-mcp-server) builds an MCP tool surface on that wrapper, runs locally over `stdio`, trims large time-series responses, and keeps authentication as a separate command.

The Polar implementation should make this separation explicit: a reusable Polar service owns API behavior, while MCP owns tool schemas and transport.

## Polar platform implications

### AccessLink v4 and v3

The [Dynamic API v4 documentation](https://www.polar.com/polar-api-v4/) exposes fine-grained OAuth scopes and cloud data domains including activity, sleep, training sessions, continuous samples, PPI, tests, routes, and devices. It documents 12-hour access tokens renewed with refresh tokens.

The [AccessLink v3 documentation](https://www.polar.com/accesslink-api/) still exposes useful dedicated resources, including Cardio Load, SleepWise, and exercise files such as FIT. Version-specific clients should therefore sit behind normalized internal models rather than leak v3 or v4 response shapes into MCP tools.

### Polar Pacer BLE

Polar's [BLE SDK watch instructions](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/UsingSDKWithWatches.md) explicitly include the Polar Pacer among watches that can stream some data types. Streaming requires special pairing and sharing steps and can begin only from an exercise-wait view. This makes BLE an optional live-data feature for a future native iOS client, not a replacement for cloud history through Polar Flow and AccessLink.

## Claude application implications

Anthropic's [custom tool documentation](https://code.claude.com/docs/en/agent-sdk/custom-tools) supports Python tools through an in-process MCP server and supports a `readOnlyHint` annotation. The future Agent SDK backend can therefore wrap the same Python core functions without launching the local MCP adapter.

Anthropic's [Agent SDK hosting guidance](https://platform.claude.com/cookbook/claude-agent-sdk-07-hosting-the-agent) positions the SDK for agents embedded in a backend and describes the agent as a process with session, persistence, routing, and lifecycle concerns. The web and iOS clients should call that backend rather than host the agent themselves.

Anthropic also instructs developers to keep API keys out of client-side code in its [credential guidance](https://platform.claude.com/docs/en/intro). Both the Anthropic credential and Polar client secret belong on the backend in the future application.

## Privacy boundary

A local `stdio` MCP avoids sending Polar data to a third-party MCP operator and avoids opening a network listener. It does not make the complete data path local:

```text
Polar Pacer -> Polar Flow -> local MCP -> Claude Code -> Anthropic
```

Only data needed for a question should enter a model-visible tool result. The server should default to bounded, structured responses; remove secrets and precise location; and make raw data an explicit user choice.

## Sources

- [Polar AccessLink Dynamic API v4](https://www.polar.com/polar-api-v4/)
- [Polar AccessLink API v3](https://www.polar.com/accesslink-api/)
- [Polar BLE SDK: Using the SDK with Polar watches](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/UsingSDKWithWatches.md)
- [Claude Agent SDK: Give Claude custom tools](https://code.claude.com/docs/en/agent-sdk/custom-tools)
- [Claude Agent SDK: Hosting your agent](https://platform.claude.com/cookbook/claude-agent-sdk-07-hosting-the-agent)
- [Claude credential guidance](https://platform.claude.com/docs/en/intro)
- The candidate and adjacent GitHub repositories linked in their respective sections
