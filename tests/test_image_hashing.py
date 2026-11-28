
from pathlib import Path

from PIL import Image, ImageDraw

from filewise.contracts.models import ScanOptions
from filewise.core.scanning.policy import ScanPolicy
from filewise.core.scanning.scanner import ScanService
from filewise.core.analysis.image_hashing import ImageHashingService


def scan(root: Path):
    return ScanService(ScanPolicy(protected_roots=())).scan(
        ScanOptions((root,))
    ).catalog


def create_test_image(path: Path):
    image = Image.new("RGB", (128, 128), "white")
    draw = ImageDraw.Draw(image)

    draw.rectangle((15, 15, 60, 60), fill="black")
    draw.ellipse((70, 20, 115, 65), fill="gray")
    draw.line((10, 110, 115, 80), fill="black", width=5)

    image.save(path)


def test_identical_images_have_same_hash(tmp_path):
    image_a = tmp_path / "a.png"
    image_b = tmp_path / "b.png"

    create_test_image(image_a)
    create_test_image(image_b)

    records = scan(tmp_path).snapshot().records
    service = ImageHashingService()

    hash_a = service.hash_image(next(r for r in records if r.name == "a.png"))
    hash_b = service.hash_image(next(r for r in records if r.name == "b.png"))

    assert hash_a == hash_b


def test_resized_images_have_high_similarity(tmp_path):
    image_a = tmp_path / "original.png"
    image_b = tmp_path / "resized.png"

    create_test_image(image_a)

    with Image.open(image_a) as original:
        resized = original.resize((64, 64))
        resized.save(image_b)

    records = scan(tmp_path).snapshot().records
    service = ImageHashingService()

    hash_a = service.hash_image(next(r for r in records if r.name == "original.png"))
    hash_b = service.hash_image(next(r for r in records if r.name == "resized.png"))

    assert service.similarity(hash_a, hash_b) >= 0.85


def test_identical_hashes_have_similarity_one():
    service = ImageHashingService()

    image_hash = "a" * 16

    assert service.similarity(image_hash, image_hash) == 1.0


def test_invalid_file_type_is_rejected(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("This is not an image.", encoding="utf-8")

    record = scan(tmp_path).snapshot().records[0]

    service = ImageHashingService()

    import pytest

    with pytest.raises(ValueError):
        service.hash_image(record)
