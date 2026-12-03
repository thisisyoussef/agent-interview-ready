#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/.."
echo "Workspace: $PWD"
echo "Free disk: $(df -h . | awk 'NR==2 {print $4}')"
for tool in codex claude gh git uv node npm; do
  if command -v "$tool" >/dev/null 2>&1; then echo "$tool: ready"; else echo "$tool: missing"; fi
done
if gh auth status >/dev/null 2>&1; then echo "GitHub: signed in"; else echo "GitHub: sign-in needed"; fi
if codex login status 2>&1 | grep -q 'Logged in'; then echo "Codex: signed in"; else echo "Codex: sign-in needed"; fi
if claude auth status 2>/dev/null | grep -q '"loggedIn": true'; then echo "Claude Code: signed in"; else echo "Claude Code: sign-in needed"; fi
for key in OPENAI_API_KEY ANTHROPIC_API_KEY LANGSMITH_API_KEY; do
  if grep -Eq "^${key}=.+" .env 2>/dev/null; then echo "$key: present in .env"; else echo "$key: missing from .env"; fi
done
echo "Qdrant local mode: no API key or Docker required"
