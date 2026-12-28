"""Shared browsing rules for literature domains and NASA dataset metadata.

One definition serves both the domain counts and the domain listings, and one
search serves both the dataset browser and the NASA source agent, so the
numbers and records a user sees always agree with each other.
"""
from __future__ import annotations

import ast
import re
from typing import Any, Iterable

# Terms match at the start of a word: "plant" finds "plants" but not "implant".
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Microgravity Effects": ("microgravity", "weightless", "zero-g", "zero gravity", "space flight", "spaceflight"),
    "Radiation Biology": ("radiation", "cosmic ray", "solar particle", "ionizing", "dosimetry"),
    "Plant Biology": ("plant", "arabidopsis", "photosynthesis", "crop", "agriculture", "botany", "seed", "root", "shoot"),
    "Cell Biology": ("cell", "membrane", "protein", "gene expression", "molecular", "proliferation", "apoptosis"),
    "Bone & Muscle": ("bone", "muscle", "osteo", "skeletal", "calcium", "myocyte"),
    "Cardiovascular": ("cardiovascular", "heart", "blood", "circulation", "vascular"),
    "Immune System": ("immune", "immunity", "lymphocyte", "antibody", "cytokine", "infection"),
    "Neuroscience": ("brain", "neural", "neuro", "cognitive", "nervous"),
    "Metabolism": ("metabol", "nutrition", "nutrient", "diet", "energy", "glucose"),
    "Microbiology": ("bacteria", "microbe", "microbial", "microorganism", "pathogen", "microbiome"),
    "Development": ("development", "embryo", "growth", "differentiation", "morphology", "stem cell"),
    "Countermeasures": ("countermeasure", "prevention", "exercise", "pharmaceutical", "therapy"),
}

_CATEGORY_PATTERNS = {
    name: re.compile(r"\b(?:" + "|".join(re.escape(term) for term in terms) + ")", re.IGNORECASE)
    for name, terms in CATEGORY_KEYWORDS.items()
}

_STOP_WORDS = frozenset(
    "a an and are as at be been between by can could did do does during for from had has have how in into is it its "
    "of on or that the their there these this to under was were what when where which who why will with would "
    "affect affects affected effect effects study studies research find findings show give me about".split()
)

# Common names used in questions, mapped to the names used in OSDR metadata.
_ORGANISM_ALIASES = {
    "mouse": ("mouse", "mice", "mus musculus", "murine"),
    "mice": ("mouse", "mice", "mus musculus", "murine"),
    "rat": ("rat", "rats", "rattus"),
    "rats": ("rat", "rats", "rattus"),
    "human": ("human", "homo sapiens"),
    "humans": ("human", "homo sapiens"),
    "fly": ("fly", "flies", "drosophila"),
    "flies": ("fly", "flies", "drosophila"),
    "yeast": ("yeast", "saccharomyces"),
    "worm": ("worm", "caenorhabditis"),
    "worms": ("worm", "caenorhabditis"),
    "zebrafish": ("zebrafish", "danio rerio"),
}

_DATASET_FIELDS = (
    ("title", 4), ("accession", 4), ("identifiers", 4), ("organism", 3), ("factor_names", 2),
    ("assay_types", 2), ("mission", 2), ("material_type", 2), ("project_type", 1), ("description", 1),
)


def metadata_values(value: Any) -> list[str]:
    """Split an OSDR field, including lists the source API returned as text."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = ast.literal_eval(value.strip())
        except (ValueError, SyntaxError):
            value = value.strip().strip("[]")
    parts = value if isinstance(value, (list, tuple)) else re.split(r"[;,]", str(value or ""))
    names = [str(part).strip() for part in parts]
    return list(dict.fromkeys(name for name in names if name and name.lower() not in {"not applicable", "n/a", "none"}))


def matches_category(title: Any, category: str) -> bool:
    pattern = _CATEGORY_PATTERNS.get(category)
    return bool(pattern and pattern.search(str(title or "")))


def query_terms(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", query.lower())
    return list(dict.fromkeys(word for word in words if len(word) > 1 and word not in _STOP_WORDS))


def _term_pattern(term: str) -> re.Pattern[str]:
    aliases = _ORGANISM_ALIASES.get(term)
    if aliases:
        return re.compile(r"\b(?:" + "|".join(map(re.escape, aliases)) + r")\b")
    # Accession numbers are exact; OSD-1 must not match OSD-10.
    ending = r"\b" if any(char.isdigit() for char in term) else ""
    return re.compile(r"\b" + re.escape(term) + ending)


def search_datasets(records: Iterable[dict[str, Any]], query: str, *, minimum_terms: int | None = None) -> list[dict[str, Any]]:
    """Rank metadata records; by default every meaningful query term must match.

    ``minimum_terms`` relaxes that for full research questions, where demanding
    every word would discard relevant datasets.
    """
    terms = query_terms(query)
    if not terms:
        return []
    required = len(terms) if minimum_terms is None else min(minimum_terms, len(terms))
    patterns = [_term_pattern(term) for term in terms]
    ranked = []
    for position, record in enumerate(records):
        fields = []
        for name, weight in _DATASET_FIELDS:
            value = record.get(name)
            text = " ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value or "")
            if text:
                fields.append((text.lower(), weight))
        weights = [max((weight for text, weight in fields if pattern.search(text)), default=0) for pattern in patterns]
        matched = sum(1 for weight in weights if weight)
        if matched >= required:
            ranked.append((-matched, -sum(weights), position, record))
    ranked.sort(key=lambda item: item[:3])
    return [{**record, "relevance": -score} for _, score, _, record in ranked]
