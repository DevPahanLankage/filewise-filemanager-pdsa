
from __future__ import annotations

import math
import re
from collections import Counter


class TextSimilarityService:
    """Compare two documents using TF-IDF and cosine similarity."""

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """Convert text into normalized word tokens."""
        return re.findall(r"\b\w+\b", text.casefold())

    @staticmethod
    def _calculate_tf_idf(
        documents: list[list[str]],
    ) -> list[dict[str, float]]:
        """Calculate TF-IDF vectors for the supplied documents."""
        document_count = len(documents)

        document_frequency: Counter[str] = Counter()

        for tokens in documents:
            document_frequency.update(set(tokens))

        vectors: list[dict[str, float]] = []

        for tokens in documents:
            frequencies = Counter(tokens)
            total_words = len(tokens)

            vector: dict[str, float] = {}

            if total_words == 0:
                vectors.append(vector)
                continue

            for word, frequency in frequencies.items():
                tf = frequency / total_words

                idf = math.log(
                    (document_count + 1)
                    / (document_frequency[word] + 1)
                ) + 1

                vector[word] = tf * idf

            vectors.append(vector)

        return vectors

    @staticmethod
    def _cosine_similarity(
        vector_a: dict[str, float],
        vector_b: dict[str, float],
    ) -> float:
        """Calculate cosine similarity between two vectors."""
        if not vector_a or not vector_b:
            return 0.0

        common_words = vector_a.keys() & vector_b.keys()

        dot_product = sum(
            vector_a[word] * vector_b[word]
            for word in common_words
        )

        magnitude_a = math.sqrt(
            sum(value * value for value in vector_a.values())
        )

        magnitude_b = math.sqrt(
            sum(value * value for value in vector_b.values())
        )

        if magnitude_a == 0 or magnitude_b == 0:
            return 0.0

        return dot_product / (magnitude_a * magnitude_b)

    def compare(self, text_a: str, text_b: str) -> float:
        """Return similarity between 0.0 and 1.0."""
        if not text_a.strip() or not text_b.strip():
            return 0.0

        if text_a == text_b:
            return 1.0

        documents = [
            self._tokenize(text_a),
            self._tokenize(text_b),
        ]

        vectors = self._calculate_tf_idf(documents)

        score = self._cosine_similarity(vectors[0], vectors[1])

        return max(0.0, min(1.0, score))
