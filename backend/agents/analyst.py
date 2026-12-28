# analyst agent finds patterns, consensus, contradictions, and gaps from evidence
from typing import List, Dict, Any, Set, Optional
import re
import time
from dotenv import load_dotenv

load_dotenv()

from backend.llm_client import OSSLLMClient
from backend.evidence import source_excerpt, SynthesisPayload, research_prompt, RESEARCH_SYSTEM
from backend.agent_planning import PERSONA_OBJECTIVES
from backend.config import get_settings


class AnalystAgent:
    # analyzes the retrieved papers and generates consensus, tensions, and gaps
    
    def __init__(self, cartographer, librarian=None):
        self.name = "The Analyst"
        self.role = "Scientific Intelligence Specialist"
        self.cartographer = cartographer
        self.librarian = librarian
        self.llm = OSSLLMClient()
        self.llm.max_tokens = min(self.llm.max_tokens, 1000)
        self.latest_retrieval_metadata: Dict[str, Any] = {}
        
        # Performance optimization caches
        self.cached_analyses = {}  # Query hash -> analysis result
        self.max_cache_size = 100
        self.concept_patterns = self._build_concept_patterns()
    
    def _build_concept_patterns(self) -> Dict[str, re.Pattern]:
        """Pre-compile regex patterns for fast concept extraction"""
        return {
            'subjects': re.compile(
                r'\b(mice|mouse|rodents?|human|plant|cell|arabidopsis|bacteria|yeast)\b',
                re.IGNORECASE
            ),
            'stressors': re.compile(
                r'\b(microgravity|radiation|space|weightless|cosmic|isolation|confinement)\b',
                re.IGNORECASE
            ),
            'biological': re.compile(
                r'\b(gene|protein|cell|tissue|bone|muscle|cardiovascular|immune|metabolism|growth)\b',
                re.IGNORECASE
            )
        }
        
    def log(self, message: str) -> str:
        """Format log message with agent identity"""
        return f"[{self.name}] {message}"
    
    def analyze_query_with_ai(
        self,
        query: str,
        publications: List[Dict[str, Any]],
        live_data: List[Dict[str, Any]] = None,
        corrective_instructions: Optional[str] = None,
        retrieval_context: Optional[Dict[str, Any]] = None,
        persona: str = 'Research Scientist',
    ) -> Dict[str, Any]:
        """
        AI-Powered Analysis using a local open-source LLM
        
        Args:
            query: User's research question
            publications: Relevant publications from the knowledge base
            live_data: Live NASA data from dynamic sources
            corrective_instructions: Optional auditor feedback for Reflexion self-correction
            
        Returns:
            Dictionary with AI-generated consensus, contradictions, gaps, and evidence
        """
        # Metadata-only records are never sent through the evidence-grounded
        # generation path. This keeps unavailable source text from becoming
        # fabricated scientific certainty.
        if not any(str(pub.get('abstract', '')).strip() for pub in publications):
            return self.analyze_query_fallback(query, publications)

        if not self.llm.is_available():
            return self.analyze_query_fallback(query, publications)
        
        try:
            graph_context = retrieval_context or {}
            communities = graph_context.get('communities', [])
            graphrag_pathway_str = str(communities)[:2000] if communities else "No matching graph community was retrieved."

            # All downstream agents use these same, numbered source excerpts.
            publications = [dict(p, source_excerpt=source_excerpt(p, query)) for p in publications[:get_settings().evidence_source_limit]]

            # Add live NASA repository feeds if available
            live_context = ""
            if live_data:
                live_context = "\n\nLIVE NASA REPOSITORY FEEDS:\n" + "\n\n".join([
                    f"• SOURCE [{item.get('source', 'NASA OSDR')}]: {item.get('title', 'N/A')}\n"
                    f"  URL: {item.get('url', 'N/A')}"
                    for item in live_data[:5]
                ])

            reflexion_section = ""
            if corrective_instructions:
                reflexion_section = (
                    f"\n\nPRIOR AUDIT REFLEXION NOTE (CRITICAL CORRECTION REQUIRED):\n"
                    f"{corrective_instructions}\n"
                    f"You MUST strictly address this feedback and ground every claim directly in the studies above."
                )

            prompt = f"""You are the lead Scientific Intelligence Specialist for Project Chimera — NASA Space Biology Knowledge Engine.

Your task is to analyze the following user research query by synthesizing the retrieved NASA Space Biology Knowledge Base records (OSDR datasets, GeneLab omics packages, and published flight studies).

RESEARCH QUERY:
"{query}"

RETRIEVED GRAPH COMMUNITIES (co-mentions and paths, not causal evidence):
{graphrag_pathway_str}

AUDIENCE: {persona}
AUDIENCE OBJECTIVE: {PERSONA_OBJECTIVES.get(persona, PERSONA_OBJECTIVES['Research Scientist'])}
Select and explain the source-supported findings relevant to this audience. Frame knowledge gaps as audience-specific research questions.
{live_context}
{reflexion_section}

INSTRUCTIONS:
Each consensus sentence must make one small directly observed claim supported by its cited source. Do not combine distinct mechanisms, sites, or exposure durations from different studies into one claim.
Keep the entire response concise: consensus at most 3 sentences and 100 words, up to 2 contradictions and 3 knowledge gaps of at most 30 words each.
1. CONSENSUS: Synthesize the core scientific agreement across the retrieved studies. Be specific about biological subjects (e.g. C57BL/6J mice, Arabidopsis, osteoblasts), stressors (microgravity, cosmic radiation), and molecular pathways.
2. CONTRADICTIONS: Identify any conflicting findings, dosage variations, or disagreements between flight vs. ground-based controls. If no supported contradiction exists, return an empty list.
3. KNOWLEDGE GAPS: Highlight 3 specific unaddressed scientific questions or missing flight data parameters.
4. CITATIONS: EVERY sentence of consensus and EVERY contradiction must include a source marker before its final period. Example: "Bone density fell [S1]. The study used mice [S2]." A single marker at the end of a multi-sentence paragraph is invalid. Use only the provided source IDs. Do not invent sources, numbers, mechanisms, or contradictions. If no contradiction is supported, return an empty list.
5. Do not infer causation or countermeasure effectiveness from correlations or comparisons of different exposures.
6. CONFIDENCE LEVEL: Rate evidence confidence based on dataset quality as "High Confidence", "Medium Confidence", or "Low Confidence".

Respond ONLY with a valid JSON object matching this schema:
{{
  "consensus": "Detailed scientific consensus paragraph citing specific subjects and mechanisms...",
  "contradictions": ["First conflicting finding or methodological variation", "Second variation"],
  "knowledge_gaps": ["First specific research gap", "Second research gap", "Third research gap"],
  "confidence": "High Confidence" or "Medium Confidence" or "Low Confidence"
}}"""

            ai_analysis = self.llm.generate_json(
                research_prompt(publications, query, 'Scientific analyst and audience synthesis', prompt),
                system_prompt=RESEARCH_SYSTEM,
                temperature=0.1,
            )
            
            ai_analysis = SynthesisPayload.model_validate(ai_analysis).model_dump()
            # Compile evidence from the actual publications found
            evidence = self.compile_evidence(publications[:15])  # Use more publications for evidence
            
            return {
                'consensus': ai_analysis.get('consensus', 'Analysis unavailable'),
                'contradictions': self._normalize_list(ai_analysis.get('contradictions', [])),
                'knowledge_gaps': self._normalize_list(ai_analysis.get('knowledge_gaps', [])),
                'evidence': evidence,
                'confidence': ai_analysis.get('confidence', 'Medium Confidence'),
                'publication_count': len(publications),
                'analysis_method': 'Evidence-grounded model synthesis',
                'source_publications': publications[:15],
                '_research_query': query,
                'synthesis_persona': persona,
                'persona_objective': PERSONA_OBJECTIVES.get(persona, PERSONA_OBJECTIVES['Research Scientist']),
                'persona_synthesis_status': 'generated',
                'persona_synthesis_origin': 'analyst',
                'generation_metrics': {'analyst': dict(self.llm.last_metrics)},
            }
            
        except Exception as e:
            print(f"AI Analysis Error: {e}")
            return self.analyze_query_fallback(query, publications)
    
    def analyze_query_fallback(self, query: str, publications: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Return a transparent, non-synthesized result when an LLM is unavailable."""
        concepts = self.extract_concepts(query)
        top_pubs = publications[:5]
        titles = [str(pub.get('title', '')).strip() for pub in top_pubs if pub.get('title')]
        has_abstracts = any(str(pub.get('abstract', '')).strip() for pub in publications)
        if titles:
            title_list = "; ".join(titles[:3])
            consensus = (
                f"The local index returned {len(publications)} records for this query. "
                f"The available metadata includes these relevant titles: {title_list}."
            )
        else:
            consensus = "No relevant indexed publication metadata was found for this query."

        if has_abstracts:
            consensus += " Abstract evidence is available in the index, but no model synthesis was completed because the analysis provider was unavailable."
        else:
            consensus += " Abstract text is not present in the current index, so no scientific mechanism or causal conclusion is asserted."

        contradictions = [
            "Contradictions were not evaluated because a verified synthesis was not completed."
        ]
        knowledge_gaps = [
            "Retry when the analysis provider is healthy so the indexed abstracts can be synthesized.",
            "Capture study design, organism, exposure duration, and control conditions for comparison.",
            f"Validate the query concepts ({', '.join(sorted(concepts['all'])) or query}) against full-text evidence."
        ]
        confidence = "Unverified (provider unavailable)" if has_abstracts else "Unverified (metadata only)"

        return {
            'consensus': consensus,
            'contradictions': contradictions,
            'knowledge_gaps': knowledge_gaps,
            'evidence': self.compile_evidence(publications[:8]),
            'confidence': confidence,
            'publication_count': len(publications),
            'analysis_method': 'Deterministic metadata fallback',
            'source_publications': publications[:15],
        }
    
    def analyze_query(
        self,
        query: str,
        live_data: List[Dict[str, Any]] = None,
        corrective_instructions: Optional[str] = None,
        retrieval_result: Optional[Dict[str, Any]] = None,
        persona: str = 'Research Scientist',
    ) -> Dict[str, Any]:
        """
        Main analysis method - now AI-powered!
        
        Args:
            query: User's research question
            live_data: Live NASA data from dynamic sources
            corrective_instructions: Optional auditor feedback for Reflexion self-correction
            
        Returns:
            Dictionary with AI-generated consensus, contradictions, gaps, and evidence
        """
        start_time = time.time()
        
        # Extract key concepts from query
        concepts = self.extract_concepts(query)
        
        # Find relevant publications
        publications = retrieval_result['results'] if retrieval_result is not None else self.find_relevant_publications(query, concepts)
        retrieval_metadata = retrieval_result.get('metadata', {}) if retrieval_result is not None else self.latest_retrieval_metadata
        
        if not publications:
            return {
                'consensus': 'No sufficiently relevant sources were found in the local index. Try a more specific space-biology question.',
                'contradictions': [],
                'knowledge_gaps': ['This local search result does not establish that published research is absent.'],
                'evidence': [],
                'confidence': 'None',
                'publication_count': 0,
                'analysis_time_ms': round((time.time() - start_time) * 1000, 2),
                'analysis_method': 'No Data',
                'highlighted_concepts': self.order_concepts(query, concepts['all']),
                'source_publications': [],
                'retrieval': retrieval_metadata,
            }
        
        # Use AI-powered analysis
        result = self.analyze_query_with_ai(
            query,
            publications,
            live_data,
            corrective_instructions=corrective_instructions,
            retrieval_context=retrieval_metadata,
            persona=persona,
        )
        
        # Add timing and concepts
        result['analysis_time_ms'] = round((time.time() - start_time) * 1000, 2)
        result['highlighted_concepts'] = self.order_concepts(query, concepts['all'])
        result['from_cache'] = False
        result['retrieval'] = retrieval_metadata
        
        return result

    def _normalize_list(self, value: Any) -> List[str]:
        """Normalize model outputs to a list of strings."""
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []
    
    def extract_concepts(self, query: str) -> Dict[str, Set[str]]:
        """
        Extract subjects, stressors, and other concepts from query in <5ms
        Uses pre-compiled regex patterns for speed
        """
        query_lower = query.lower()
        
        concepts = {
            'subjects': set(),
            'stressors': set(),
            'all': set()
        }
        
        # Use pre-compiled patterns for fast extraction
        subject_matches = self.concept_patterns['subjects'].findall(query_lower)
        concepts['subjects'].update(subject_matches)
        concepts['all'].update(subject_matches)
        
        stressor_matches = self.concept_patterns['stressors'].findall(query_lower)
        concepts['stressors'].update(stressor_matches)
        concepts['all'].update(stressor_matches)
        
        bio_matches = self.concept_patterns['biological'].findall(query_lower)
        concepts['all'].update(bio_matches)
        
        # Also check against known subjects in graph
        for subject in self.cartographer.graph['subjects'].keys():
            if subject.lower() in query_lower:
                concepts['subjects'].add(subject)
                concepts['all'].add(subject)
        
        # Also check against known stressors in graph
        for stressor in self.cartographer.graph['stressors'].keys():
            if stressor.lower() in query_lower:
                concepts['stressors'].add(stressor)
                concepts['all'].add(stressor)
        
        # Additional biological terms
        bio_terms = ['gene', 'protein', 'cell', 'tissue', 'bone', 'muscle', 
                     'cardiovascular', 'immune', 'metabolism', 'growth',
                     'photosynthesis', 'root', 'leaf', 'vision', 'retina']
        
        for term in bio_terms:
            if term in query_lower:
                concepts['all'].add(term.capitalize())
        
        return concepts
    
    @staticmethod
    def order_concepts(query: str, concepts: Set[str]) -> List[str]:
        """List each concept once, in question order, ignoring matches inside other words."""
        found = {}
        for concept in concepts:
            match = re.search(rf"\b{re.escape(concept.lower())}(?:s|es|al|ular)?\b", query.lower())
            if match:
                found.setdefault(concept.lower(), match.start())
        return sorted(found, key=lambda name: (found[name], name))

    def decompose_query(self, query: str) -> List[str]:
        """
        Autonomous Query Decomposition:
        Decomposes complex research questions into 2-3 specific sub-queries
        to perform multi-perspective evidence retrieval.
        """
        # Query decomposition used to make a synchronous LLM call before every
        # search, multiplying latency and causing timeout cascades. Retrieval is
        # already hybrid; keep the request deterministic and bounded here.
        return [query]

    def find_relevant_publications(self, query: str, concepts: Dict[str, Set[str]]) -> List[Dict[str, Any]]:
        """Find publications relevant to the query using Semantic Search if available, fallback to graph concepts"""
        sub_queries = self.decompose_query(query)
        all_results = []
        seen_pmids = set()

        if self.librarian and hasattr(self.librarian, 'hybrid_search'):
            for q in sub_queries:
                retrieval_result = self.librarian.hybrid_search(q, limit=max(8, get_settings().evidence_source_limit))
                pubs = retrieval_result.get("results", [])
                for p in pubs:
                    pid = p.get('pmid') or p.get('title', '')[:50]
                    if pid not in seen_pmids:
                        seen_pmids.add(pid)
                        all_results.append(p)
            if all_results:
                return all_results[:100]
            
        relevant_pubs = []
        pub_ids = set()
        
        # Search by subject
        for subject in concepts['subjects']:
            pubs = self.cartographer.query_by_subject(subject)
            for pub in pubs:
                pub_id = pub.get('pmid', pub.get('title', '')[:50])
                if pub_id not in pub_ids:
                    pub_ids.add(pub_id)
                    relevant_pubs.append(pub)
        
        # Search by stressor
        for stressor in concepts['stressors']:
            pubs = self.cartographer.query_by_stressor(stressor)
            for pub in pubs:
                pub_id = pub.get('pmid', pub.get('title', '')[:50])
                if pub_id not in pub_ids:
                    pub_ids.add(pub_id)
                    relevant_pubs.append(pub)
        
        # Search by subject-stressor combinations
        for subject in concepts['subjects']:
            for stressor in concepts['stressors']:
                pubs = self.cartographer.query_connection(subject, stressor)
                for pub in pubs:
                    pub_id = pub.get('pmid', pub.get('title', '')[:50])
                    if pub_id not in pub_ids:
                        pub_ids.add(pub_id)
                        relevant_pubs.append(pub)
        
        # FALLBACK: If we found fewer than 5 publications, do a broader keyword search
        if len(relevant_pubs) < 5:
            all_pubs_dict = self.cartographer.graph.get('publications', {})
            query_keywords = [word.lower() for word in concepts['all']]
            
            for pub_id, pub in all_pubs_dict.items():
                if pub_id not in pub_ids:
                    # Check if any keyword appears in title or abstract
                    title = pub.get('title', '').lower()
                    abstract = pub.get('abstract', '').lower()
                    
                    if any(keyword in title or keyword in abstract for keyword in query_keywords):
                        pub_ids.add(pub_id)
                        relevant_pubs.append(pub)
                        
                        if len(relevant_pubs) >= 20:  # Get at least 20 for good AI analysis
                            break
        
        return relevant_pubs[:50]  # Limit to top 50
    
    def identify_consensus(self, publications: List[Dict[str, Any]], concepts: Dict[str, Set[str]]) -> str:
        """Identify the main consensus from publications"""
        if len(publications) < 3:
            return "Limited data available. "
        
        subjects = list(concepts['subjects'])
        stressors = list(concepts['stressors'])
        
        if subjects and stressors:
            return (f"Based on {len(publications)} publications, research shows consistent "
                   f"evidence regarding the effects of {', '.join(stressors)} on {', '.join(subjects)}. "
                   f"Multiple studies confirm significant biological responses under these conditions.")
        elif subjects:
            return (f"Based on {len(publications)} publications, there is established research "
                   f"on {', '.join(subjects)} in space biology contexts.")
        elif stressors:
            return (f"Based on {len(publications)} publications, the effects of {', '.join(stressors)} "
                   f"are well-documented across multiple biological systems.")
        else:
            return f"Analysis of {len(publications)} publications shows consistent findings in this research area."
    
    def find_contradictions(self, publications: List[Dict[str, Any]], concepts: Dict[str, Set[str]]) -> List[str]:
        """Identify contradictory findings"""
        # This is a simplified implementation
        # In a real system, would use NLP to analyze abstracts for contradictory claims
        
        if len(publications) < 10:
            return []
        
        # Look for variation in publication years - older vs newer findings
        years = [int(pub.get('year', 0)) for pub in publications if pub.get('year')]
        if years:
            old_pubs = [p for p in publications if int(p.get('year', 0)) < 2015]
            new_pubs = [p for p in publications if int(p.get('year', 0)) >= 2015]
            
            if len(old_pubs) > 2 and len(new_pubs) > 2:
                return [
                    f"Some variation exists between earlier studies (pre-2015, n={len(old_pubs)}) "
                    f"and more recent research (post-2015, n={len(new_pubs)}), "
                    f"possibly due to improved methodologies or measurement techniques."
                ]
        
        return []
    
    def identify_knowledge_gaps(self, concepts: Dict[str, Set[str]], publications: List[Dict[str, Any]]) -> List[str]:
        """Identify gaps in the current research"""
        gaps = []
        
        # Check publication count
        if len(publications) < 5:
            gaps.append(f"Limited research available (only {len(publications)} publications found). More studies needed.")
        
        # Check for long-term studies
        if any('long-term' in str(pub.get('abstract', '')).lower() for pub in publications[:10]):
            gaps.append("Long-term effects (>90 days) require additional investigation.")
        
        # Check for human studies vs animal models
        has_human = any('human' in str(pub.get('title', '') + pub.get('abstract', '')).lower() 
                       for pub in publications[:10])
        has_animal = any(term in str(pub.get('title', '') + pub.get('abstract', '')).lower() 
                        for term in ['mice', 'mouse', 'rat', 'rodent'] 
                        for pub in publications[:10])
        
        if has_animal and not has_human:
            gaps.append("Translation of findings from animal models to human applications needs further validation.")
        
        # Check for mechanism studies
        has_mechanism = any(term in str(pub.get('abstract', '')).lower() 
                           for term in ['mechanism', 'pathway', 'molecular']
                           for pub in publications[:10])
        
        if not has_mechanism:
            gaps.append("Molecular mechanisms and pathways underlying these effects are not fully elucidated.")
        
        return gaps if gaps else ["Research in this area appears comprehensive. Consider specific sub-topics for deeper analysis."]
    
    def compile_evidence(self, publications: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """Compile key publications as evidence - returns different publications for each query"""
        evidence = []
        
        # Take more publications to show variety (up to 15)
        for pub in publications[:15]:  # Top 15 most relevant
            url = str(pub.get('url', '')).strip()
            if not url.startswith(('http://', 'https://')):
                continue
            evidence.append({
                'title': pub.get('title', 'Untitled'),
                'year': str(pub.get('year', 'N/A')),
                'url': url,
                'journal': pub.get('journal', ''),
                'pmid': pub.get('pmid', ''),
                'pmcid': pub.get('pmcid', ''),
                'abstract': str(pub.get('abstract', ''))[:5000],
                'source_excerpt': source_excerpt(pub),
                'identity_verification': pub.get('identity_verification', {}),
                'canonical_url': pub.get('canonical_url', ''),
                'graph_paths': pub.get('_graph_paths', []),
            })
        
        return evidence
    
    def calculate_confidence(self, pub_count: int) -> str:
        """Calculate confidence level based on publication count"""
        if pub_count >= 15:
            return "High"
        elif pub_count >= 5:
            return "Medium"
        elif pub_count >= 1:
            return "Low"
        else:
            return "None"
