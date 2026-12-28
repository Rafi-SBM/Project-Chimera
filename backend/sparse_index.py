"""Compact Okapi BM25 index: the same scores as rank_bm25 without scanning every document."""
from __future__ import annotations

from typing import Sequence

import numpy as np
from rank_bm25 import BM25Okapi


class SparseBM25:
    """Precomputed postings for a corpus that does not change after startup.

    rank_bm25 keeps one dictionary per document and visits all of them for every
    query word. Here a query reads only the postings of its own words, from three
    flat arrays that replace those dictionaries.
    """

    def __init__(self, tokenized_corpus: Sequence[Sequence[str]]):
        model = BM25Okapi(tokenized_corpus)
        self.corpus_size = model.corpus_size
        lengths = np.asarray(model.doc_len, dtype=np.float64)
        length_norm = model.k1 * (1 - model.b + model.b * lengths / model.avgdl)
        self.vocabulary = {term: index for index, term in enumerate(model.idf)}
        idf = np.fromiter(model.idf.values(), dtype=np.float64, count=len(model.idf))
        total = sum(len(frequencies) for frequencies in model.doc_freqs)
        terms = np.empty(total, dtype=np.int32)
        documents = np.empty(total, dtype=np.int32)
        counts = np.empty(total, dtype=np.float64)
        position = 0
        for document, frequencies in enumerate(model.doc_freqs):
            for term, count in frequencies.items():
                terms[position] = self.vocabulary[term]
                documents[position] = document
                counts[position] = count
                position += 1
        order = np.argsort(terms, kind="stable")
        terms, self._documents, counts = terms[order], documents[order], counts[order]
        self._scores = idf[terms] * (counts * (model.k1 + 1) / (counts + length_norm[self._documents]))
        self._offsets = np.searchsorted(terms, np.arange(len(idf) + 1))

    def get_scores(self, query: Sequence[str]) -> np.ndarray:
        scores = np.zeros(self.corpus_size)
        for term in query:
            index = self.vocabulary.get(term)
            if index is not None:
                span = slice(self._offsets[index], self._offsets[index + 1])
                scores[self._documents[span]] += self._scores[span]
        return scores
