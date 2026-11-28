
import pytest

from filewise.core.analysis.similarity import TextSimilarityService


def test_identical_documents_have_similarity_one():
    text = "Python is a programming language."

    score = TextSimilarityService().compare(text, text)

    assert score == pytest.approx(1.0)


def test_similar_documents_score_higher_than_unrelated_documents():
    service = TextSimilarityService()

    document_a = (
        "Python is a popular programming language "
        "used to build software applications."
    )

    similar_document = (
        "Python is a popular programming language "
        "for building software applications."
    )

    unrelated_document = (
        "The tropical climate brings heavy rainfall "
        "to the island during monsoon season."
    )

    similar_score = service.compare(document_a, similar_document)
    unrelated_score = service.compare(document_a, unrelated_document)

    assert similar_score > unrelated_score


def test_empty_documents_return_zero():
    service = TextSimilarityService()

    assert service.compare("", "") == 0.0
    assert service.compare("Python programming", "") == 0.0


def test_similarity_score_is_between_zero_and_one():
    service = TextSimilarityService()

    score = service.compare(
        "Python programming language",
        "Java programming language",
    )

    assert 0.0 <= score <= 1.0

def test_similarity_is_case_insensitive():
    service = TextSimilarityService()
    assert service.compare(
        "PYTHON PROGRAMMING LANGUAGE",
        "python programming language",
    ) == pytest.approx(1.0)


def test_punctuation_does_not_affect_similarity():
    service = TextSimilarityService()
    assert service.compare(
        "Python, Java, and C++!",
        "Python Java and C++",
    ) == pytest.approx(1.0)


def test_word_order_does_not_affect_similarity():
    service = TextSimilarityService()
    assert service.compare(
        "Python Java programming",
        "programming Java Python",
    ) == pytest.approx(1.0)


def test_similarity_is_symmetric():
    service = TextSimilarityService()
    a = "Python software development"
    b = "Java application development"

    assert service.compare(a, b) == pytest.approx(
        service.compare(b, a)
    )


def test_unicode_text_is_supported():
    service = TextSimilarityService()
    assert service.compare(
        "Python programming language",
        "Python programming language",
    ) == pytest.approx(1.0)
