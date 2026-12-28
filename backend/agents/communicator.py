# communicator agent adapts output tone for different user personas and adds citation links
from typing import Dict, Any, List, Optional
import re
import time
from backend.evidence import render_citations, SynthesisPayload, research_prompt, RESEARCH_SYSTEM
from backend.llm_client import OSSLLMClient
from backend.agent_planning import PERSONA_OBJECTIVES

EXPOSURES = {
    'microgravity', 'radiation', 'space radiation', 'space', 'weightless', 'weightlessness', 'gravity', 'cosmic',
    'isolation', 'confinement', 'hypoxia', 'oxygen', 'temperature', 'heat', 'cold',
}
ORGANISMS = {
    'mice', 'mouse', 'rodent', 'rodents', 'rat', 'rats', 'human', 'humans', 'plant', 'plants', 'arabidopsis',
    'wheat', 'lettuce', 'bacteria', 'yeast', 'fungus', 'nematode', 'cell', 'cells',
}


class CommunicatorAgent:
    # formats the final response based on chosen persona (scientist, doctor, director)
    
    def __init__(self):
        self.name = "The Communicator"
        self.role = "Communication Specialist"
        self.llm = OSSLLMClient()
        self.llm.max_tokens = min(self.llm.max_tokens, 1000)
        
        # Persona communication styles
        self.persona_styles = {
            'Research Scientist': {
                'tone': 'technical',
                'detail': 'high',
                'format': 'detailed_analysis'
            },
            'Mission Architect': {
                'tone': 'practical',
                'detail': 'medium',
                'format': 'actionable_insights'
            },
            'Manager': {
                'tone': 'executive',
                'detail': 'low',
                'format': 'strategic_summary'
            }
        }
        
        # Performance optimization caches
        self.response_cache = {}
        self.max_cache_size = 50
        
    def synthesize_for_persona(self, analysis: Dict[str, Any], persona: str, query: str) -> Dict[str, Any]:
        updated = dict(analysis)
        objective = PERSONA_OBJECTIVES.get(persona, PERSONA_OBJECTIVES['Research Scientist'])
        updated['persona_objective'] = objective
        if analysis.get('analysis_method') in {'Deterministic metadata fallback', 'No Data'}:
            updated['persona_synthesis_status'] = 'unavailable'
            return updated
        if (analysis.get('synthesis_persona') == persona
                and analysis.get('_research_query') == query
                and analysis.get('persona_synthesis_status') == 'generated'):
            # The analyst already generated this audience's content; it still
            # goes through the independent reviewer and auditor next.
            updated['persona_synthesis_origin'] = 'analyst'
            return updated
        try:
            task = (
                f'QUESTION: {query}\nAUDIENCE: {persona}\nOBJECTIVE: {objective}\n'
                f'COMMON SCIENTIFIC ANALYSIS: {str({key:analysis.get(key) for key in ["consensus","contradictions","knowledge_gaps"]})[:5000]}\n'
                'Produce a genuinely audience-specific synthesis using only these sources. Keep consensus to at most 3 sentences and 100 words. '
                'Keep at most 2 contradictions and 3 research gaps. EVERY consensus sentence and EVERY contradiction must end with the original source marker before its final period, e.g. Result one [S1]. Result two [S2]. A single marker at the end of a multi-sentence paragraph is invalid. Return an empty contradictions list when there is no supported conflict. '
                'Each consensus sentence must make one small source-supported observation; do not merge distinct mechanisms or study conditions into a compound claim. Choose details relevant to the stated audience objective; do not simply copy the common analysis. Frame research gaps as audience-specific research questions, rather than unsupported assertions. Keep observed results distinct from proposed actions. Return JSON with consensus:string, contradictions:list of strings, knowledge_gaps:list of strings, confidence:string.'
            )
            result = self.llm.generate_json(
                research_prompt(analysis.get('source_publications', []), query, 'Audience adaptation', task),
                system_prompt=RESEARCH_SYSTEM, temperature=0.1)
            updated.update(SynthesisPayload.model_validate(result).model_dump())
            updated['persona_synthesis_status'] = 'generated'
            updated['persona_synthesis_origin'] = 'communicator'
            updated['generation_metrics'] = {**analysis.get('generation_metrics', {}), 'communicator':dict(self.llm.last_metrics)}
        except (RuntimeError, ValueError):
            updated['persona_synthesis_status'] = 'fallback_shared_analysis'
        return updated

    def log(self, message: str) -> str:
        """Format log message with agent identity"""
        return f"[{self.name}] {message}"
    
    def communicate(self, analysis: Dict[str, Any], persona: str, query: str) -> Dict[str, Any]:
        """
        Transform analysis into persona-adapted communication
        
        Args:
            analysis: Raw analysis from the Analyst
            persona: Target audience (Research Scientist, Mission Architect, Manager)
            query: Original user query
            
        Returns:
            Formatted brief with highlighted concepts and follow-up questions
        """
        # Get persona style
        style = self.persona_styles.get(persona, self.persona_styles['Manager'] if persona == 'Executive Leader' else self.persona_styles['Mission Architect'] if persona == 'Flight Director' else self.persona_styles['Research Scientist'])
        
        # Format consensus with confidence
        consensus_text = self.format_consensus(
            analysis['consensus'],
            analysis['confidence'],
            analysis['publication_count'],
            style
        )
        
        # Format contradictions
        contradictions_text = self.format_contradictions(
            analysis['contradictions'],
            style
        )
        
        # Format knowledge gaps
        gaps_text = self.format_knowledge_gaps(
            analysis['knowledge_gaps'],
            style
        )
        
        # Add concept highlighting & sentence-level citation footnotes
        consensus_text_with_citations = self.anchor_sentence_citations(consensus_text, analysis.get('evidence', []))
        highlighted_consensus = self.highlight_concepts(
            consensus_text_with_citations,
            analysis['highlighted_concepts']
        )
        highlighted_contradictions = self.highlight_concepts(
            render_citations(contradictions_text, analysis.get('evidence', [])),
            analysis['highlighted_concepts']
        )
        highlighted_gaps = self.highlight_concepts(
            render_citations(gaps_text, analysis.get('evidence', [])),
            analysis['highlighted_concepts']
        )
        
        # Generate follow-up questions
        follow_ups = self.generate_follow_ups(analysis, persona, query)
        
        return {
            'brief': {
                'consensus': highlighted_consensus,
                'contradictions': highlighted_contradictions,
                'knowledge_gaps': highlighted_gaps,
                'confidence': analysis['confidence'],
                'analysis_method': analysis.get('analysis_method'),
                'review_status': analysis.get('review_status'),
            },
            'evidence': analysis['evidence'],
            'highlighted_concepts': analysis['highlighted_concepts'],
            'follow_up_questions': follow_ups,
            'persona': persona,
            'audit': analysis.get('audit'),
            'retrieval': analysis.get('retrieval'),
            'persona_synthesis': {'status': analysis.get('persona_synthesis_status'), 'objective': analysis.get('persona_objective'), 'origin':analysis.get('persona_synthesis_origin')},
            'generation_metrics': analysis.get('generation_metrics', {}),
        }
    
    def format_consensus(self, consensus: str, confidence: str, pub_count: int, style: Dict) -> str:
        """Format consensus statement based on persona style"""
        conf_str = confidence.replace('Confidence', '').strip()
        confidence_badge = f"Confidence: {conf_str} (analyzed across {pub_count} indexed records)"
        
        # If consensus already starts with confidence info, clean it up
        clean_consensus = consensus
        if clean_consensus.startswith("Based on"):
            # remove redundant leading "Based on X publications, "
            parts = clean_consensus.split(",", 1)
            if len(parts) > 1:
                clean_consensus = parts[1].strip()
                if clean_consensus:
                    clean_consensus = clean_consensus[0].upper() + clean_consensus[1:]

        if style['tone'] == 'technical':
            return f"{confidence_badge}\n\n{clean_consensus}"
        elif style['tone'] == 'practical':
            return f"{confidence_badge}\n\nKey Finding: {clean_consensus}"
        else:  # executive
            return f"{confidence_badge}\n\nBottom Line: {clean_consensus}"

    def anchor_sentence_citations(self, text: str, evidence: List[Dict[str, Any]]) -> str:
        """
        Sentence-Level Footnote Citation Anchoring:
        Attaches clickable inline PMID footnotes [PMC3630201] directly to specific sentences.
        """
        return render_citations(text, evidence)

    def format_contradictions(self, contradictions: List[str], style: Dict) -> str:
        """Format contradictions based on persona style"""
        if not contradictions:
            return "No major contradictions detected in the reviewed literature."
        
        if style['tone'] == 'technical':
            header = "Methodological Variations Detected:"
        elif style['tone'] == 'practical':
            header = "Areas Requiring Careful Interpretation:"
        else:  # executive
            header = "Key Uncertainties:"
        
        formatted = [header]
        for contradiction in contradictions:
            formatted.append(f"\n- {contradiction}")
        
        return ''.join(formatted)
    
    def format_knowledge_gaps(self, gaps: List[str], style: Dict) -> str:
        """Format knowledge gaps based on persona style"""
        if style['tone'] == 'technical':
            header = "Recommended Research Directions:"
        elif style['tone'] == 'practical':
            header = "What We Still Need to Know:"
        else:  # executive
            header = "Strategic Research Priorities:"
        
        formatted = [header]
        for gap in gaps:
            formatted.append(f"\n- {gap}")
        
        return ''.join(formatted)
    
    def highlight_concepts(self, text: str, concepts: List[str]) -> str:
        """
        Wrap key concepts in HTML spans for highlighting safely without nesting HTML tags
        """
        # Keep API content plain text. The browser highlights concepts as
        # React nodes, so model output is never interpreted as HTML.
        return text
    
    @staticmethod
    def describe_topic(concepts: List[str], query: str) -> str:
        """Name the subject so a follow-up is searchable without the original brief."""
        exposures = [name for name in concepts if name in EXPOSURES]
        subjects = [name for name in concepts if name in ORGANISMS]
        systems = [name for name in concepts if name not in EXPOSURES and name not in ORGANISMS]
        if not systems and not (exposures and subjects):
            # Too little was recognized to paraphrase; keep the reader's own words.
            return f'"{query.strip().rstrip("?.! ")[:200]}"'
        topic = f"{' and '.join(systems[:2])} responses" if systems else "biological responses"
        if exposures:
            topic += f" to {' and '.join(exposures[:2])}"
        if subjects:
            topic += f" in {' and '.join(subjects[:2])}"
        return topic

    def generate_follow_ups(self, analysis: Dict[str, Any], persona: str, query: str) -> List[str]:
        """Suggest up to three questions that each stand alone as a new research run."""
        if analysis.get('analysis_method') == 'No Data':
            return []
        topic = self.describe_topic(analysis.get('highlighted_concepts', []), query)
        templates = {
            'Research Scientist': [
                f"What molecular mechanisms have been reported for {topic}?",
                f"How do exposure duration and study design differ across research on {topic}?",
                f"What longitudinal or recovery data exist for {topic}?",
            ],
            'Mission Architect': [
                f"Which countermeasures have been tested for {topic}?",
                f"How do {topic} change with longer spaceflight exposure?",
                f"What environmental conditions were studied for {topic}?",
            ],
            'Flight Director': [
                f"Which physiological markers were monitored in studies of {topic}?",
                f"What recovery after landing has been reported for {topic}?",
                f"Which countermeasures have been tested for {topic}?",
            ],
        }.get(persona, [
            f"What are the strongest supported findings on {topic}?",
            f"Which open questions remain in research on {topic}?",
            f"Which countermeasures have been tested for {topic}?",
        ])
        # Research gaps written for this brief are more specific than any template.
        gaps = [re.sub(r"\s*\[S\d+(?::E\d+)?\]", "", str(gap)).strip() for gap in analysis.get('knowledge_gaps', [])]
        specific = [gap for gap in gaps if gap.endswith('?') and 25 <= len(gap) <= 300]
        asked = query.strip().casefold()
        return [item for item in dict.fromkeys(specific[:1] + templates) if item.casefold() != asked][:3]
