"""Fast, deterministic tests for the production safety contracts."""

import json
import csv
import sqlite3
from pathlib import Path

import pytest

from backend.agents.analyst import AnalystAgent
from backend.agents.auditor import AuditorAgent
from backend.agents.communicator import CommunicatorAgent
from backend.agent_registry import AGENT_COUNT, AGENT_ROSTER
from backend.knowledge_graph import BiologicalKnowledgeGraph
from backend.main import QueryRequest, UserRegister


def test_query_request_strips_and_supports_both_field_names():
    assert QueryRequest(question="  microgravity  ").get_query_text() == "microgravity"
    assert QueryRequest(query="radiation").get_query_text() == "radiation"


def test_registration_requires_strong_password():
    with pytest.raises(ValueError):
        UserRegister(email="research@example.org", password="weakpassword")

    user = UserRegister(email=" Research@Example.org ", password="StrongPassword9!")
    assert user.email == "research@example.org"


def test_metadata_fallback_is_explicitly_unverified_and_plain_text():
    analyst = AnalystAgent(type("Graph", (), {"graph": {"subjects": {}, "stressors": {}}})(), None)
    result = analyst.analyze_query_fallback(
        "effects of microgravity on Arabidopsis",
        [{"title": "Arabidopsis response to spaceflight", "url": "https://example.org/paper"}],
    )
    assert result["confidence"] == "Unverified (metadata only)"
    assert result["analysis_method"] == "Deterministic metadata fallback"
    assert "<" not in result["consensus"]


def test_metadata_without_abstract_cannot_pass_audit():
    audit = AuditorAgent().audit_and_reflect(
        query="microgravity",
        brief={"consensus": "A claim", "contradictions": [], "knowledge_gaps": []},
        publications=[{"title": "A title", "abstract": "", "url": "https://example.org"}],
    )
    assert audit["audit_status"] == "UNVERIFIED"
    assert audit["is_grounded"] is False
    assert audit["grounding_score"] == 0.0


def test_local_corpus_has_abstract_coverage_and_explicit_gaps():
    records = json.loads((Path(__file__).parents[1] / "nasa_osdr_publications.json").read_text())
    with_abstracts = [record for record in records if str(record.get("abstract", "")).strip()]
    assert len(records) == 607
    assert len(with_abstracts) >= 0.95 * len(records)
    assert all(record.get("enrichment_status") in {"enriched", "no_abstract"} for record in records)


def test_expanded_corpus_has_provenance_and_full_text_status():
    expanded_path = Path(__file__).parents[1] / "data" / "SB_publication_expanded.csv"
    manifest_path = Path(__file__).parents[1] / "data" / "publication_corpus_manifest.json"
    with expanded_path.open() as handle:
        records = list(csv.DictReader(handle))
    manifest = json.loads(manifest_path.read_text())
    assert len(records) >= 1700
    assert manifest["source"] == "NCBI PubMed"
    assert manifest["merged_unique_records"] == len(records)
    assert manifest["full_text_available"] >= 800
    assert all(record.get("Source") or record.get("PMID") for record in records)
    db = Path(__file__).parents[1] / "data" / "evidence.sqlite3"
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as connection:
        assert connection.execute("SELECT COUNT(*) FROM full_text").fetchone()[0] >= 800


def test_osdr_dataset_snapshot_is_separate_and_populated():
    datasets = json.loads((Path(__file__).parents[1] / "data" / "osdr_datasets.json").read_text())
    assert len(datasets) >= 600
    assert all(item.get("source") == "NASA OSDR/GeneLab" for item in datasets)
    assert all(item.get("accession", "").startswith("OSD-") for item in datasets)


def test_provider_fallback_is_distinguished_from_metadata_fallback():
    analyst = AnalystAgent(type("Graph", (), {"graph": {"subjects": {}, "stressors": {}}})(), None)
    result = analyst.analyze_query_fallback(
        "DNA repair in space radiation",
        [{"title": "DNA repair response", "abstract": "A real abstract.", "url": "https://example.org/paper"}],
    )
    assert result["confidence"] == "Unverified (provider unavailable)"
    assert "Abstract evidence is available" in result["consensus"]


def test_communicator_does_not_emit_executable_html_or_fake_counts():
    communicator = CommunicatorAgent()
    result = communicator.communicate(
        {
            "consensus": "Only a metadata statement.",
            "contradictions": [],
            "knowledge_gaps": ["Import abstracts."],
            "confidence": "Unverified (metadata only)",
            "publication_count": 1,
            "evidence": [{"title": "Paper", "url": "https://example.org/paper", "year": ""}],
            "highlighted_concepts": [],
            "audit": {"audit_status": "UNVERIFIED"},
        },
        "Research Scientist",
        "metadata",
    )
    consensus = result["brief"]["consensus"]
    assert "<a" not in consensus
    assert "<strong" not in consensus
    assert "608" not in consensus
    assert result["audit"]["audit_status"] == "UNVERIFIED"


def test_runtime_roster_explicitly_contains_all_eight_roles():
    assert AGENT_COUNT == 8
    assert {agent["id"] for agent in AGENT_ROSTER} == {
        "orchestrator", "librarian", "cartographer", "nasa_data",
        "analyst", "reviewer", "auditor", "communicator",
    }


def test_typed_knowledge_graph_contains_biological_entity_types():
    graph = BiologicalKnowledgeGraph()
    stats = graph.build([
        {
            "id": 1,
            "title": "GeneLab study of oxidative stress and apoptosis in mice",
            "abstract": "NASA OSDR GLDS-123 investigates TP53 gene expression and mitochondrial function during microgravity.",
            "subjects": ["Mice"],
            "stressors": ["Microgravity"],
            "pmid": "123",
        }
    ])
    assert stats["backend"] == "networkx"
    assert {"publication", "dataset", "organism", "gene", "pathway", "stressor"}.issubset(stats["node_types"])
    assert stats["edges"] >= 6
