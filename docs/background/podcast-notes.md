# Podcast notes: "What context really means in data engineering and AI"

Source: Data Engineering Podcast, episode "What context really means in data engineering and AI". These are Ajay's notes, dictated while listening (2026-12-21). They are the inspiration for this project; where a note shaped a decision, the ADR is linked.

1. **Define what good looks like first.** Build evals of known correct questions (the user's real intent) and their correct answers before building anything else. → [ADR-0009](../decisions/0009-eval-authoring.md), [ADR-0010](../decisions/0010-grading.md), Phase 0.
2. **A context engine has three concerns:**
   - *Just enough context*: the smallest context that gives the best output.
   - *Token efficiency*, input and output: wrong initial context causes extra LLM turns, which adds latency.
   - *Cost.*
3. **Sources of context:**
   - Architecture: source code (for example GitHub), events, telemetry.
   - Semantic layer: dbt, MetricFlow (dbt Semantic Layer).
   - Combine them in the context engine so LLM calls and tokens are used efficiently.
4. **A knowledge graph** on top of architecture and the semantic layer, so the agent understands how the pieces connect. → [ADR-0008](../decisions/0008-knowledge-graph.md).
5. **A feedback loop** on how the agent is doing: prune context, improve runtime efficiency. → Phase 3.
6. **Plan for unexpected usage.** Non-technical users with many MCP servers connected will use the agent in ways you didn't design for. → [ADR-0002](../decisions/0002-users-business-teams.md), safety gate in [ADR-0010](../decisions/0010-grading.md).
7. **The semantic layer is not the whole truth.** The guest first assumed the semantic layer would be the single source of truth; that proved wrong within about six months. → the governed SQL fallback, [ADR-0005](../decisions/0005-sql-scope-core-metrics.md), and more graph sources in Phase 4.
8. **Lessons shared:**
   - AI felt like an existential crisis for the job; he now sees it as empowerment.
   - Like painting on a blank slate: give teams room to imagine.
   - "My data isn't ready" is a common complaint. Bronze/silver/gold layers exist, but agents don't have to consume only from gold.
