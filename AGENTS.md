# Interview workspace

Build only after the interview prompt is known. The candidate directs AI agents; do not ask them to manually code. Optimize for a working, explainable, polished prototype within 2.5 hours.

Use FastAPI and Pydantic for the backend, LangGraph for orchestration, Qdrant local mode for vector search, and a React/Next.js frontend if the prompt calls for a web app. Keep deployment local unless cloud deployment has a clear benefit and credentials are ready. Never commit `.env` or print API keys.

Demonstrate, rather than merely name: a model-initiated tool call with arguments and result; document ingestion, embeddings, vector search, and cited RAG answer; memory across turns; a guardrail case; and a small eval set with visible pass/fail results. Show a useful reason for each feature. Give the candidate concise explanations of visible actions and tradeoffs. Report what was actually verified.
