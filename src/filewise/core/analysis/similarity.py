from __future__ import annotations

import math
import unicodedata
from collections import Counter


class TextSimilarityService:
    """Compare two documents using TF-IDF and cosine similarity."""

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """Convert text into normalized word tokens."""
        normalized = unicodedata.normalize("NFKC", text).casefold()
        # Preserve combining marks in scripts such as Sinhala instead of
        # splitting a written word into disconnected consonant fragments.
        words: list[str] = []
        current: list[str] = []
        for character in normalized:
            category = unicodedata.category(character)[0]
            if category in {"L", "N"} or (category == "M" and current) or character == "_":
                current.append(character)
            elif current:
                words.append("".join(current))
                current.clear()
        if current:
            words.append("".join(current))
        return words

    @staticmethod
    def _calculate_tf_idf(
        documents: list[Counter[str]],
    ) -> list[dict[str, float]]:
        """Calculate TF-IDF vectors for the supplied documents."""
        document_count = len(documents)

        document_frequency: Counter[str] = Counter()

        for tokens in documents:
            document_frequency.update(set(tokens))

        vectors: list[dict[str, float]] = []

        for tokens in documents:
            frequencies = tokens
            total_words = sum(tokens.values())

            vector: dict[str, float] = {}

            if total_words == 0:
                vectors.append(vector)
                continue

            for word, frequency in frequencies.items():
                tf = frequency / total_words

                idf = math.log((document_count + 1) / (document_frequency[word] + 1)) + 1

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

        dot_product = sum(vector_a[word] * vector_b[word] for word in common_words)

        magnitude_a = math.sqrt(sum(value * value for value in vector_a.values()))

        magnitude_b = math.sqrt(sum(value * value for value in vector_b.values()))

        if magnitude_a == 0 or magnitude_b == 0:
            return 0.0

        return dot_product / (magnitude_a * magnitude_b)

    def compare(self, text_a: str, text_b: str) -> float:
        """Return similarity between 0.0 and 1.0."""
        return self.compare_prepared(self.prepare(text_a), self.prepare(text_b))

    def prepare(self, text: str) -> Counter[str]:
        """Tokenize each file once for the many-pair analysis path."""
        return Counter(self._tokenize(text))

    def compare_prepared(self, left: Counter[str], right: Counter[str]) -> float:
        documents = [left, right]
        if not documents[0] or not documents[1]:
            return 0.0
        if documents[0] == documents[1]:
            return 1.0

        vectors = self._calculate_tf_idf(documents)

        score = self._cosine_similarity(vectors[0], vectors[1])

        return max(0.0, min(1.0, score))
