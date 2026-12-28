"""Canonical runtime roster for the eight Chimera roles.

This registry is deliberately data-only so the API, health checks, and frontend
can report the same roster without importing agent implementations or creating
the orchestrator during module import.
"""

from __future__ import annotations

from typing import Any


AGENT_ROSTER: tuple[dict[str, Any], ...] = (
    {
        "id": "orchestrator",
        "execution": "model_and_tools",
        "name": "The Orchestrator",
        "role": "Workflow coordinator",
        "description": "Plans bounded research queries and source policy, and coordinates corrective re-retrieval.",
    },
    {
        "id": "librarian",
        "execution": "tools",
        "name": "The Librarian",
        "role": "Retrieval and indexing",
        "description": "Indexes publications and runs BM25, FAISS, and reranked retrieval.",
    },
    {
        "id": "cartographer",
        "execution": "tools",
        "name": "The Cartographer",
        "role": "Knowledge graph architect",
        "description": "Traverses biological evidence paths and Louvain communities, reranks sources, and checks PubMed identity.",
    },
    {
        "id": "nasa_data",
        "execution": "tools",
        "name": "NASA Data Source Manager",
        "role": "External source manager",
        "description": "Manages NASA source connectors, caching, and live-source status.",
    },
    {
        "id": "analyst",
        "execution": "model_and_tools",
        "name": "The Analyst",
        "role": "Scientific synthesis",
        "description": "Generates source-grounded findings for the selected audience.",
    },
    {
        "id": "reviewer",
        "execution": "model_and_tools",
        "name": "The Reviewer",
        "role": "Accuracy verifier",
        "description": "Checks generated claims against the selected source excerpts.",
    },
    {
        "id": "auditor",
        "execution": "model_and_tools",
        "name": "The Auditor",
        "role": "Grounding and reflexion",
        "description": "Checks exact supporting quotes and source identities; can request one corrective retrieval pass.",
    },
    {
        "id": "communicator",
        "execution": "tools_with_model_fallback",
        "name": "The Communicator",
        "role": "Persona-adapted output",
        "description": "Prepares audience-specific content for review, reusing analyst synthesis when available.",
    },
)

AGENT_COUNT = len(AGENT_ROSTER)


def agent_statuses(default: str = "ready") -> dict[str, str]:
    """Return the roster as an API-friendly status map."""
    return {agent["id"]: default for agent in AGENT_ROSTER}
