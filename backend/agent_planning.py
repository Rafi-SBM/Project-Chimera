"""Bounded research planning and explicit persona objectives."""
from __future__ import annotations

import re
from typing import Literal
from pydantic import BaseModel, Field
from backend.llm_client import OSSLLMClient
from backend.config import get_settings

PERSONA_OBJECTIVES = {
    'Research Scientist': 'Prioritize study design, organisms, exposure conditions, biological mechanisms, conflicting evidence, and experiments needed to resolve uncertainty. Retain relevant scientific terminology.',
    'Mission Architect': 'Prioritize evidence-supported implications for mission design, environmental controls and candidate countermeasures. Separate observed biological results from engineering hypotheses. Never invent hardware specifications or exposure thresholds.',
    'Flight Director': 'Prioritize operational monitoring needs, crew-health uncertainties and questions needed before an operational decision. Never invent go/no-go thresholds or medical instructions.',
    'Executive Leader': 'Prioritize the strongest supported findings, major uncertainties, research priorities and decisions requiring further evidence. Use accessible language. Never invent budgets, ROI or institutional commitments.',
    'Manager': 'Prioritize the strongest supported findings, research priorities, and uncertainties requiring a decision. Use accessible language. Do not invent financial estimates.',
}


class ResearchPlan(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=3)
    intent: Literal['mechanism','comparison','countermeasures','dataset_search','overview'] = 'overview'
    graph_focus: list[Literal['organism','stressor','gene','pathway','dataset','mesh_term','chemical']] = Field(default_factory=list, max_length=7)
    source_policy: Literal['indexed','refresh_if_stale'] = 'indexed'
    rationale: str = Field(default='', max_length=400)
    mode: str = 'model_planned'


class ResearchPlanner:
    def __init__(self):
        self.llm = OSSLLMClient()
        self.llm.max_tokens = min(self.llm.max_tokens, 500)

    async def plan(self, query: str, persona: str, feedback: str | None = None) -> dict:
        lower = query.casefold()
        fallback = ResearchPlan(queries=[query], intent='dataset_search' if re.search(r'\b(dataset|genelab|osdr|omics)\b',lower) else 'comparison' if re.search(r'\b(compare|conflict|contradict)\w*', lower) else 'mechanism' if re.search(r'\b(gene|pathway|mechanism)\w*',lower) else 'overview',
            graph_focus=['gene','pathway'] if re.search(r'\b(gene|pathway)\w*',lower) else ['organism','stressor','mesh_term'],
            source_policy='refresh_if_stale' if re.search(r'\b(latest|newest|dataset|osdr|genelab)\b',lower) else 'indexed',
            rationale='Use bounded hybrid retrieval and source-linked graph expansion.', mode='policy_fallback')
        if get_settings().enable_agent_planning and self.llm.is_available():
            try:
                payload = await self.llm.agenerate_json(
                    f'Plan retrieval for this research question: {query}\nAudience: {persona}\nObjective: {PERSONA_OBJECTIVES.get(persona, PERSONA_OBJECTIVES["Research Scientist"])}\nPrior audit feedback: {(feedback or "none")[:1200]}\n'
                    'Return JSON in this shape: {"queries":["original question","focused keyword query"],"intent":"mechanism","graph_focus":["organism","gene"],"source_policy":"indexed","rationale":"brief tool-selection reason"}. '
                    'Use at most 2 short queries. Allowed intents: mechanism, comparison, countermeasures, dataset_search, overview. Allowed graph_focus values: organism, stressor, gene, pathway, dataset, mesh_term, chemical. Choose source_policy indexed for existing research, or refresh_if_stale for current NASA datasets. Each field must have a single valid value. Do not answer the scientific question.',
                    system_prompt='You plan bounded research tool use. Return only the requested JSON, with a short decision summary.', temperature=0)
                payload["mode"] = "model_planned"
                if payload.get("source_policy") not in {"indexed", "refresh_if_stale"}:
                    payload["source_policy"] = fallback.source_policy
                    payload["mode"] = "model_planned_with_policy_fallback"
                plan = ResearchPlan.model_validate(payload)
                plan.queries = [query] + [text.strip()[:300] for text in plan.queries if text.strip() and text.strip().casefold() != query.casefold()][:1]
                return plan.model_dump()
            except (RuntimeError, ValueError):
                pass
        return fallback.model_dump()
