# Live build and explanation checklist

The exact product comes from the interview prompt. Build one clear user journey with an attractive frontend and a working backend. Timebox the first runnable version, then add these demonstrations in the order that fits the prompt:

1. **Tool call:** The LLM selects a defined function. Show the tool name, validated arguments, execution result, and final answer. Explain why this is a tool call rather than app code directly calling an API.
2. **RAG:** Ingest a few relevant documents; chunk text; create embeddings; store vectors in Qdrant local mode; search semantically; show retrieved chunks and citations in the answer. Say that embeddings represent meaning as numbers and retrieval supplies evidence to the model.
3. **Memory:** Store a useful user preference or conversation fact, then show it retrieved in a later turn. Distinguish short-term state from persisted memory.
4. **Guardrails:** Validate inputs and tool arguments with Pydantic, restrict tool actions, and test one unsafe or out-of-scope request. Show the safe result.
5. **Evals:** Save a small set of normal, edge, and guardrail cases with expected results. Run them, show pass/fail, and explain one observed failure or improvement. LangSmith tracing is optional if configured.
6. **Multi-agent:** Use a standard framework such as LangGraph for two specialist roles with a clear handoff, only when the roles help the user journey. Show the graph path.
7. **Delivery:** Run locally, show a complete user flow, and keep the repo ready for GitHub. Do not claim cloud deployment unless verified.

Explain to a kindergartener: “A helpful robot hears your question, looks in its library, chooses a tool, checks the answer, and writes useful things in its notebook.”

The interviewer is an Insight Global AI architect, not a Perficient representative. They may ask what is happening on screen. Describe the visible action, why it matters, and the next step. The session is recorded, so narrate tradeoffs and course corrections honestly.
