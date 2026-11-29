
from pathlib import Path

from PIL import Image, ImageDraw

from filewise.contracts.models import ScanOptions
from filewise.core.analysis.related import RelatedGroupService
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService


def scan(root: Path):
    return ScanService(ScanPolicy(protected_roots=())).scan(
        ScanOptions((root,))
    ).catalog


def create_image(path: Path):
    image = Image.new("RGB", (128, 128), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((15, 15, 60, 60), fill="black")
    draw.ellipse((70, 20, 115, 65), fill="gray")
    draw.line((10, 110, 115, 80), fill="black", width=5)
    image.save(path)


def test_similar_text_files_are_grouped(tmp_path):
    (tmp_path / "a.txt").write_text(
        "Python is a popular programming language used for software development.",
        encoding="utf-8",
    )
    (tmp_path / "b.txt").write_text(
        "Python is a popular programming language used for building software.",
        encoding="utf-8",
    )
    (tmp_path / "unrelated.txt").write_text(
        "Tropical climate brings heavy rainfall during monsoon season.",
        encoding="utf-8",
    )

    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())

    groups = [
        group for group in result.related_groups
        if group.similarity_type == "text"
    ]

    assert len(groups) == 1
    assert {record.name for record in groups[0].members} == {"a.txt", "b.txt"}


def test_similar_images_are_grouped(tmp_path):
    create_image(tmp_path / "original.png")

    with Image.open(tmp_path / "original.png") as original:
        original.resize((64, 64)).save(tmp_path / "resized.png")

    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())

    groups = [
        group for group in result.related_groups
        if group.similarity_type == "image"
    ]

    assert len(groups) == 1
    assert {record.name for record in groups[0].members} == {
        "original.png", "resized.png"
    }


def test_unrelated_files_are_not_grouped(tmp_path):
    (tmp_path / "python.txt").write_text(
        "Python programming language software development.",
        encoding="utf-8",
    )
    (tmp_path / "weather.txt").write_text(
        "Heavy rainfall and tropical weather conditions.",
        encoding="utf-8",
    )

    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())

    assert result.related_groups == ()


def test_related_group_has_valid_similarity_scores(tmp_path):
    (tmp_path / "a.txt").write_text(
        "Python programming language is used for software development.",
        encoding="utf-8",
    )
    (tmp_path / "b.txt").write_text(
        "Python programming language is widely used for software development.",
        encoding="utf-8",
    )

    result = RelatedGroupService().analyze(scan(tmp_path).snapshot())

    assert result.related_groups
    group = result.related_groups[0]

    assert 0.0 <= group.average_similarity <= 1.0
    assert group.recommended_file_id in {
        record.file_id for record in group.members
    }
