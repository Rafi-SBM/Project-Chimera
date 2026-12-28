"""Typed biological evidence graph with a local NetworkX backend.

The publication snapshot is intentionally treated as evidence, not as a source
of asserted biomedical truth. Entity extraction is lexical and every extracted
node records its extraction method. The graph can be exported to Neo4j when a
Neo4j connection is explicitly configured, but local NetworkX remains the
default so development does not depend on a remote database.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping

import networkx as nx


_GENE_STOPWORDS = {
    "ABC", "ATP", "DNA", "RNA", "MRNA", "GTP", "HIV", "ISS", "NASA",
    "OSDR", "PMC", "PMID", "ROS", "RNS", "UV", "USA", "WHO", "C57BL",
}

_KNOWN_GENES = {
    "AKT1", "APOE", "BAX", "BCL2", "CAT", "FYN", "FOXO3", "HIF1A",
    "IL6", "JUN", "MAPK1", "MTOR", "NFKB1", "NFE2L2", "PPARG", "TP53",
    "VEGFA", "XRCC1", "SOD1", "SOD2", "TNF", "TGFB1", "BRCA1", "MYC",
}

_PATHWAYS = (
    "oxidative stress",
    "reactive oxygen species",
    "dna damage and repair",
    "inflammatory response",
    "immune response",
    "mitochondrial function",
    "apoptosis",
    "autophagy",
    "cell cycle",
    "angiogenesis",
    "bone remodeling",
    "muscle atrophy",
    "lipid metabolism",
    "glucose metabolism",
    "protein folding",
    "circadian rhythm",
    "hypoxia response",
)

_STRESSORS = (
    "microgravity", "spaceflight", "space radiation", "radiation", "hypoxia",
    "hyperoxia", "weightlessness", "isolation", "confinement", "temperature",
    "hindlimb unloading", "simulated microgravity", "gravity",
)


def _clean_label(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _as_list(value: Any) -> List[str]:
    if isinstance(value, (list, tuple, set)):
        return [_clean_label(item) for item in value if _clean_label(item)]
    label = _clean_label(value)
    return [label] if label else []


class BiologicalKnowledgeGraph:
    """A typed, queryable NetworkX evidence graph."""

    def __init__(self) -> None:
        self.graph = nx.MultiDiGraph(name="Project Chimera Biological Evidence Graph")
        self.build_metadata: Dict[str, Any] = {}

    def build(self, publications: Iterable[Mapping[str, Any]], datasets: Iterable[Mapping[str, Any]] | None = None) -> Dict[str, Any]:
        self.graph.clear()
        publication_count = 0

        for publication in publications:
            # Prefer the corpus record id so duplicate/related PMID values do
            # not collapse distinct source records into one graph node.
            record_id = publication.get("id")
            pub_id = _clean_label(
                record_id if record_id is not None and _clean_label(record_id) else (
                    publication.get("pmid")
                    or publication.get("pmcid")
                    or publication.get("title")
                )
            )
            if not pub_id:
                continue

            pub_node = f"publication:{pub_id}"
            abstract = _clean_label(publication.get("abstract"))
            title = _clean_label(publication.get("title"))
            self.graph.add_node(
                pub_node,
                type="publication",
                title=title,
                pmid=_clean_label(publication.get("pmid")),
                pmcid=_clean_label(publication.get("pmcid")),
                year=_clean_label(publication.get("year")),
                journal=_clean_label(publication.get("journal")),
                url=_clean_label(publication.get("url") or publication.get("link")),
                enrichment_status=_clean_label(publication.get("enrichment_status")),
            )
            publication_count += 1

            subjects = _as_list(publication.get("subjects"))
            stressors = _as_list(publication.get("stressors"))
            genes = _extract_genes(f"{title} {abstract}")
            pathways = _extract_pathways(f"{title} {abstract}")
            publication_datasets = _extract_datasets(f"{title} {abstract}", publication)

            # Keep extracted entities on the source record for retrieval and API use.
            if isinstance(publication, dict):
                publication["genes"] = genes
                publication["pathways"] = pathways
                publication["datasets"] = publication_datasets

            provenance = {"source": "NCBI PubMed EFetch", "source_pmid": _clean_label(publication.get("pmid"))}
            for term in publication.get("mesh_terms", []):
                key = _clean_label(term.get("id"))
                if key:
                    node = f"mesh_term:{key}"
                    self.graph.add_node(node, type="mesh_term", name=term.get("name", key), identifier=key, extraction_method="PubMed indexed descriptor")
                    self.graph.add_edge(pub_node, node, relation="indexed_with", **provenance)
            for term in publication.get("chemicals", []):
                key = _clean_label(term.get("id"))
                if key:
                    node = f"chemical:{key}"
                    self.graph.add_node(node, type="chemical", name=term.get("name", key), identifier=key, extraction_method="PubMed indexed substance")
                    self.graph.add_edge(pub_node, node, relation="investigates_substance", **provenance)
            for author in publication.get("authors", []):
                label = _clean_label(author.get("name"))
                identity = author.get("orcid") or re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
                if identity:
                    node = f"author:{identity}"
                    self.graph.add_node(node, type="author", name=label, orcid=author.get("orcid", ""), identity_method="ORCID" if author.get("orcid") else "name; homonyms may be merged")
                    self.graph.add_edge(pub_node, node, relation="authored_by", **provenance)
            journal = _clean_label(publication.get("journal"))
            if journal:
                node = f"journal:{publication.get('journal_issn') or journal.casefold()}"
                self.graph.add_node(node, type="journal", name=journal, extraction_method="publication metadata")
                self.graph.add_edge(pub_node, node, relation="published_in", source="publication metadata", source_pmid=_clean_label(publication.get("pmid")))

            for label in subjects:
                node = self._entity_node("organism", label)
                self.graph.add_edge(pub_node, node, relation="studies")
            for label in stressors:
                node = self._entity_node("stressor", label)
                self.graph.add_edge(pub_node, node, relation="examines")
            for label in genes:
                node = self._entity_node("gene", label)
                self.graph.add_edge(pub_node, node, relation="mentions", extraction_method="lexical")
            for label in pathways:
                node = self._entity_node("pathway", label)
                self.graph.add_edge(pub_node, node, relation="mentions", extraction_method="lexical")
            for label in publication_datasets:
                node = self._entity_node("dataset", label)
                self.graph.add_edge(pub_node, node, relation="references")

            for subject in subjects:
                for stressor in stressors:
                    subject_node = self._entity_node("organism", subject)
                    stressor_node = self._entity_node("stressor", stressor)
                    self.graph.add_edge(
                        subject_node,
                        stressor_node,
                        relation="co_occurs_in_publication",
                        publication_id=pub_id,
                    )

        dataset_count = 0
        for dataset in datasets or []:
            accession = _clean_label(dataset.get("accession") or dataset.get("id") or dataset.get("title"))
            if not accession:
                continue
            dataset_node = self._entity_node("dataset", accession)
            metadata_text = " ".join([
                _clean_label(dataset.get("title")),
                _clean_label(dataset.get("description")),
                _clean_label(dataset.get("organism")),
                _clean_label(dataset.get("material_type")),
                _clean_label(dataset.get("mission")),
            ])
            self.graph.nodes[dataset_node].update({
                "name": accession,
                "title": _clean_label(dataset.get("title")),
                "source": _clean_label(dataset.get("source") or "NASA OSDR"),
                "url": _clean_label(dataset.get("url")),
                "organism": _clean_label(dataset.get("organism")),
                "mission": _clean_label(dataset.get("mission")),
            })
            dataset_count += 1
            organism = _clean_label(dataset.get("organism"))
            if organism:
                self.graph.add_edge(dataset_node, self._entity_node("organism", organism), relation="contains")
            for stressor in _extract_stressors(metadata_text):
                self.graph.add_edge(dataset_node, self._entity_node("stressor", stressor), relation="examines")
            for pathway in _extract_pathways(metadata_text):
                self.graph.add_edge(dataset_node, self._entity_node("pathway", pathway), relation="mentions", extraction_method="lexical")
            for gene in _extract_genes(metadata_text):
                self.graph.add_edge(dataset_node, self._entity_node("gene", gene), relation="mentions", extraction_method="lexical")

        type_counts = Counter(data.get("type", "unknown") for _, data in self.graph.nodes(data=True))
        relation_counts = Counter(data.get("relation", "unknown") for _, _, data in self.graph.edges(data=True))
        self.build_metadata = {
            "backend": "networkx",
            "publications": publication_count,
            "datasets": dataset_count,
            "nodes": self.graph.number_of_nodes(),
            "edges": self.graph.number_of_edges(),
            "node_types": dict(sorted(type_counts.items())),
            "edge_types": dict(sorted(relation_counts.items())),
        }
        return dict(self.build_metadata)

    def _entity_node(self, entity_type: str, label: str) -> str:
        normalized = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        node_id = f"{entity_type}:{normalized}"
        self.graph.add_node(
            node_id,
            type=entity_type,
            name=label,
            extraction_method="source_field" if entity_type in {"organism", "stressor"} else "lexical",
        )
        return node_id

    def stats(self) -> Dict[str, Any]:
        if not self.build_metadata:
            return {"backend": "networkx", "nodes": 0, "edges": 0, "node_types": {}, "edge_types": {}}
        return dict(self.build_metadata)

    def query(self, *, entity_type: str | None = None, name: str | None = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Return graph nodes matching a typed name filter."""
        matches: List[Dict[str, Any]] = []
        normalized_name = name.lower().strip() if name else None
        for node_id, data in self.graph.nodes(data=True):
            if entity_type and data.get("type") != entity_type:
                continue
            if normalized_name and normalized_name not in str(data.get("name", node_id)).lower():
                continue
            matches.append({"id": node_id, **dict(data)})
            if len(matches) >= limit:
                break
        return matches

    def to_neo4j_payload(self) -> Dict[str, List[Dict[str, Any]]]:
        nodes = []
        for node_id, data in self.graph.nodes(data=True):
            properties = {key: value for key, value in data.items() if value is not None}
            nodes.append({"id": node_id, "type": data.get("type", "Entity"), "properties": properties})
        edges = []
        for source, target, data in self.graph.edges(data=True):
            edges.append({"source": source, "target": target, "properties": dict(data)})
        return {"nodes": nodes, "edges": edges}

    def persist_to_neo4j(self, uri: str, username: str, password: str, database: str | None = None) -> Dict[str, Any]:
        """Persist the current graph to Neo4j when explicitly requested."""
        from neo4j import GraphDatabase

        payload = self.to_neo4j_payload()
        driver = GraphDatabase.driver(uri, auth=(username, password))
        try:
            session_context = driver.session(database=database) if database else driver.session()
            with session_context as session:
                session.run(
                    """
                    UNWIND $nodes AS item
                    MERGE (n:ChimeraEntity {id: item.id})
                    SET n.type = item.type, n += item.properties
                    """,
                    nodes=payload["nodes"],
                ).consume()
                session.run(
                    """
                    UNWIND $edges AS item
                    MATCH (source:ChimeraEntity {id: item.source})
                    MATCH (target:ChimeraEntity {id: item.target})
                    MERGE (source)-[r:CHIMERA_RELATION {key: item.source + '|' + item.target + '|' + coalesce(item.properties.relation, '')}]->(target)
                    SET r += item.properties
                    """,
                    edges=payload["edges"],
                ).consume()
            return {"status": "success", "nodes": len(payload["nodes"]), "edges": len(payload["edges"])}
        finally:
            driver.close()


def _extract_datasets(text: str, publication: Mapping[str, Any]) -> List[str]:
    labels = set(re.findall(r"\bGLDS\d+\b", text, flags=re.IGNORECASE))
    lowered = text.lower()
    if "genelab" in lowered:
        labels.add("NASA GeneLab")
    if "osdr" in lowered or "open science data repository" in lowered:
        labels.add("NASA OSDR")
    if publication.get("pmcid") and not labels:
        # A PMC publication is a source record, not a dataset. Do not invent a
        # dataset node; only explicit repository references become dataset nodes.
        return []
    return sorted(label.upper() if label.upper().startswith("GLDS") else label for label in labels)


def _extract_pathways(text: str) -> List[str]:
    lowered = text.lower()
    return [pathway for pathway in _PATHWAYS if pathway in lowered]


def _extract_stressors(text: str) -> List[str]:
    lowered = text.lower()
    return [stressor.title() for stressor in _STRESSORS if stressor in lowered]


def _extract_genes(text: str) -> List[str]:
    candidates = set(re.findall(r"\b[A-Z][A-Z0-9]{2,7}\b", text))
    genes = {candidate for candidate in candidates if candidate in _KNOWN_GENES}
    # Include non-curated uppercase symbols only when the surrounding sentence
    # explicitly discusses expression, genes, proteins, or transcripts.
    for match in re.finditer(r"\b([A-Z][A-Z0-9]{2,7})\b", text):
        candidate = match.group(1)
        if candidate in _GENE_STOPWORDS or candidate in genes:
            continue
        window = text[max(0, match.start() - 80): match.end() + 80].lower()
        if any(term in window for term in ("gene", "protein", "transcript", "expression")):
            genes.add(candidate)
    return sorted(genes)
