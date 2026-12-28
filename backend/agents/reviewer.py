import os
import json
from dotenv import load_dotenv
from backend.llm_client import OSSLLMClient
from backend.evidence import SynthesisPayload, research_prompt, RESEARCH_SYSTEM

load_dotenv()

class ReviewerAgent:
    """
    The Reviewer: Anti-Hallucination & Accuracy Specialist
    
    Role: Cross-check the Analyst's output against the raw source data.
    Ensures that free LLM models do not hallucinate scientific facts.
    """
    def __init__(self):
        self.name = "The Reviewer"
        self.role = "Scientific Accuracy & Anti-Hallucination Specialist"
        self.ai_client = OSSLLMClient()
        self.ai_client.max_tokens = min(self.ai_client.max_tokens, 1000)
                
    def log(self, message: str) -> str:
        return f"[{self.name}] {message}"
                
    def verify(self, analysis_json: dict, publications: list) -> dict:
        """
        Verify the analysis against the raw publications.
        If a claim is unsupported, it is stripped.
        """
        if analysis_json.get("analysis_method") == "Deterministic metadata fallback":
            return {**analysis_json, "review_status": "UNVERIFIED_PROVIDER_ERROR"}

        if not any(str(p.get("abstract", "")).strip() for p in publications):
            return {**analysis_json, "review_status": "UNVERIFIED_METADATA_ONLY"}

        if not self.ai_client.is_available():
            return {**analysis_json, "review_status": "UNVERIFIED_PROVIDER_ERROR"}
            
        prompt = f"""You are a rigorous Scientific Fact Checker.
Verify the following JSON analysis against the provided sources.

ANALYSIS TO CHECK:
{json.dumps(analysis_json, indent=2)}

INSTRUCTIONS:
1. If the 'consensus', 'contradictions', or 'knowledge_gaps' contain ANY claims NOT supported by the sources, REMOVE or re-write them.
2. Preserve valid [S1], [S2] source markers; add the correct provided source marker to each factual claim. Never assign a source by sentence order.
3. Keep consensus to at most 3 sentences / 100 words, contradictions to at most 2 strings, and gaps to at most 3 short research questions.
4. EVERY consensus sentence and EVERY contradiction must include its supporting [S1] marker before the final period. Example: "Bone density fell [S1]. The subjects were mice [S2]." A single marker at the end of multiple sentences is invalid. Return an empty contradictions list when no conflict is supported.
5. Keep one small directly observed claim per consensus sentence. Split or remove claims combining mechanisms or conditions from different studies. Preserve the selected audience focus and keep the response concise. Return ONLY the exact JSON structure. Do NOT include markdown blocks like ```json.

REQUIRED JSON FORMAT:
{{
  "consensus": "...",
  "contradictions": [],
  "knowledge_gaps": [],
  "confidence": "..."
}}
"""
        try:
            verified_json = self.ai_client.generate_json(
                research_prompt(publications, analysis_json.get('_research_query',''), 'Independent source reviewer', prompt),
                system_prompt=RESEARCH_SYSTEM,
                temperature=0.0,
            )
            
            verified_json = SynthesisPayload.model_validate(verified_json).model_dump()
            # Ensure required keys exist
            for key in ["consensus", "contradictions", "knowledge_gaps", "confidence"]:
                if key not in verified_json:
                    verified_json[key] = analysis_json.get(key, "")
                    
            verified_json["review_status"] = "REVIEWED"
            return verified_json
        except Exception as e:
            print(f"Reviewer failed: {e}")
            return {**analysis_json, "review_status": "UNVERIFIED_PROVIDER_ERROR"}
