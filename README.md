# SatSitRep: Build Pack for the Coding Agent

Put these files in `/docs` of the repo (or keep them at the root of a fresh repo; the paths below are relative).

| File | Purpose |
|---|---|
| `prd.md` | WHAT to build: users, features, priorities, acceptance criteria |
| `trd.md` | HOW to build: free stack, data access, algorithms, copilot rules, API, free deployment |
| `agents.md` | Agent contracts, copilot system prompt, tool schemas, response shape, ten test questions |
| `schema.md` | PostGIS schema, copilot views, roles, demo event bounding boxes |
| `app-flow.md` | Pages, routes, where each button goes, empty/loading/error states |
| `design-brief.md` | "Relief Model Table" visual concept, 3D and motion spec, palette, type, performance fallback |
| `plan.md` | Build order with a check after every phase, including early free deployment |
| `RUNNING.md` | How to run everything without Docker, what was verified |
| `DECISIONS.md` | Decisions already made, and the log for new ones |
| `pitch.md` | Hackathon pitch: claims that are safe to make, 3-minute demo script, judge Q&A |

## Precedence
If two files disagree: `trd.md` > `schema.md` > `agents.md` > `prd.md` > `app-flow.md` > `design-brief.md` > `plan.md`. Record the conflict in `DECISIONS.md`.

## First prompt to give the agent

> Read every file in /docs before writing code. The PRD decides WHAT, the TRD decides HOW, design-brief.md decides how it looks. Use only the stack in the TRD and only free tiers. Work one phase of plan.md at a time: make a short plan, implement, run the phase check, and report what passed with evidence. If something is not covered, choose the simplest option and record it in DECISIONS.md. Never hardcode demo numbers; every number shown must come from a SQL query. The LLM must never write a digit (placeholder protocol in agents.md).

## In Kiro
`.kiro/steering/` already contains steering files that load these docs. Use `plan.md` phases as the spec task list. Start with Phase 0.

## Changes made to the original pack (so nothing surprises you)
- Mapbox GL replaced by MapLibre GL (no token). "WorldDEM-30" replaced by Copernicus GLO-30 (free, public).
- CDSE GRD is not terrain-corrected, so the TRD uses the Process API with `orthorectify` (fallback: ASF HyP3).
- LLM is Groq only (free tier, console.groq.com/keys), through its OpenAI-compatible API (`GROQ_API_KEY`, `GROQ_MODEL`, default `openai/gpt-oss-120b`). With no key the app runs in template mode.
- Hallucination guard changed from "check numbers appear" to a placeholder protocol: the model never writes a digit.
- Slope gate fixed at 10 degrees (earlier drafts said 30 in the pitch and 10 in the TRD).
- Bridge Criticality now covers every bridge, and adds a "repair first" value.
- Backend hosting moved to a Hugging Face Docker Space (more RAM than Render free) with Neon for the database.
- Added: agents contract, route map, 3D and motion design spec, Method and Limits page, pitch file, ML moved to P2.
# SatSitRep
