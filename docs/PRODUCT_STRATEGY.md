# Product strategy — 2026-12-12

## Direction
Global, open-source, AI-native transportation management on Frappe/ERPNext. Customer-owned data, self-hosting, API-first and MCP-enabled, configurable regional workflows and role-based access. Prefer framework capabilities, simple engineering and incremental delivery; never compromise security, integrity or reliability. Git is the shared memory for humans and all agents.

## Customization governance (v1 requirement; not implemented as a complete system)
Support routine configuration without developers and upgrade-safe extensions. Maintain a discoverable customization registry with ownership, versioned manifests, dependencies and compatibility constraints. Record changes and approvals in audit history; validate permissions and business invariants, test extensions and upgrades, and provide rollback/recovery paths. Use the shared action registry for REST, MCP and UI; custom actions must obey the same permission, preview, idempotency and audit contracts. Prefer Frappe metadata and hooks; avoid a new platform or infrastructure until justified. Detailed implementation and acceptance tests require a brief/ADR before coding.

## Knowledge and documentation
Keep product and engineering documentation with Vecto for now; split public product documentation only when independent publishing warrants it. Maintain an independent logistics knowledge repository (Freight-Verse/logistics-knowledge), intended for public community contributions, currently private and on hold. Global fundamentals, terminology, industry workflows, country-specific compliance and authoritative references should be searchable, versioned and usable by people and AI. Track source, jurisdiction and verification date; distinguish regulation from guidance. Vecto may consume this knowledge through a future integration, not a hard dependency. No confidential customer information.

## Optional telemetry (planned)
Default off, explicit opt-in, revocable. Aim for aggregate reported active installations/users, load counts, feature adoption, retention and performance indicators. Never collect confidential business records, customer identities, load details, credentials or document contents. Minimize data, document consent, retention, aggregation and deletion; no hidden tracking. Exact event schema, transport, destination and privacy review remain open. Metrics represent participating installations only, not total adoption.

## Release and first 90 days
Target v0.1.0 Public Preview on January 1, 2027; not production-ready. Exact preview scope remains Q7. January–March: run adoption and feedback, incremental development, quality/upgrade improvements, and community building in parallel. Knowledge work resumes only when authorized. Use feedback and optional telemetry to prioritize; publish clear release notes and known limitations. Stable v1 depends on demonstrated maturity, security, reliability, upgrade compatibility and customization governance, not a calendar date.

## Collaboration
Use AGENTS.md as canonical entry point; tool-specific files supplement it. Keep decisions, feature status, architecture and handover current. Distinguish requirements, proposals and implemented capabilities. No agent approvals or merges.
