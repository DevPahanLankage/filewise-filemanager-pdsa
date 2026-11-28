
from __future__ import annotations

import math
import os
import stat
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from filewise.contracts.models import FileRecord
from filewise.core.scanning.policy import is_link_or_reparse


class ImageChangedError(OSError):
    """Raised when an image changes during hashing."""


class ImageHashingService:
    """Generate perceptual hashes and compare images."""

    SUPPORTED_EXTENSIONS = frozenset(
        {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".webp"}
    )

    HASH_SIZE = 8
    IMAGE_SIZE = 32

    def hash_image(self, record: FileRecord) -> str:
        """Generate a 64-bit perceptual hash for an image file."""

        if record.extension not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported image type: {record.extension}"
            )

        if not record.comparison_allowed:
            raise ValueError("This file cannot be compared.")

        before = record.path.lstat()

        if is_link_or_reparse(record.path, before):
            raise ImageChangedError("Links cannot be hashed.")

        self._check_state(record, before)

        with record.path.open("rb") as source:
            opened = os.fstat(source.fileno())
            self._check_state(record, opened)

            content = source.read()

            finished = os.fstat(source.fileno())
            self._check_state(record, finished)

        after = record.path.lstat()

        if is_link_or_reparse(record.path, after):
            raise ImageChangedError("The file was replaced with a link.")

        self._check_state(record, after)

        try:
            with Image.open(BytesIO(content)) as image:
                image.load()
                grayscale = image.convert("L")
                resized = grayscale.resize(
                    (self.IMAGE_SIZE, self.IMAGE_SIZE),
                    Image.Resampling.LANCZOS,
                )
                pixels = list(resized.get_flattened_data())

        except (UnidentifiedImageError, OSError, ValueError) as error:
            raise ValueError("Could not read image file.") from error

        coefficients = self._calculate_dct(pixels)

        # Exclude the DC coefficient when calculating the median.
        values = [
            coefficients[row][column]
            for row in range(self.HASH_SIZE)
            for column in range(self.HASH_SIZE)
            if row != 0 or column != 0
        ]

        median = self._median(values)

        bits = 0

        for row in range(self.HASH_SIZE):
            for column in range(self.HASH_SIZE):
                bits = (bits << 1) | (
                    coefficients[row][column] > median
                )

        return f"{bits:016x}"

    @classmethod
    def _calculate_dct(
        cls,
        pixels: Sequence[int],
    ) -> list[list[float]]:
        """Calculate the top-left 8x8 coefficients of a 2D DCT."""

        size = cls.IMAGE_SIZE
        hash_size = cls.HASH_SIZE

        cosine = [
            [
                math.cos((2 * position + 1) * frequency * math.pi / (2 * size))
                for position in range(size)
            ]
            for frequency in range(hash_size)
        ]

        result = []

        for vertical in range(hash_size):
            row = []

            for horizontal in range(hash_size):
                total = 0.0

                for y in range(size):
                    for x in range(size):
                        pixel = pixels[y * size + x]

                        total += (
                            pixel
                            * cosine[vertical][y]
                            * cosine[horizontal][x]
                        )

                row.append(total)

            result.append(row)

        return result

    @staticmethod
    def _median(values: Sequence[float]) -> float:
        ordered = sorted(values)
        middle = len(ordered) // 2

        return (
            ordered[middle]
            if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / 2
        )

    @staticmethod
    def similarity(hash_a: str, hash_b: str) -> float:
        """Return normalized similarity using Hamming distance."""

        if (
            len(hash_a) != 16
            or len(hash_b) != 16
            or any(character not in "0123456789abcdefABCDEF"
                   for character in hash_a + hash_b)
        ):
            raise ValueError("Both hashes must be 64-bit hexadecimal strings.")

        value_a = int(hash_a, 16)
        value_b = int(hash_b, 16)

        distance = (value_a ^ value_b).bit_count()

        return 1.0 - distance / 64

    @staticmethod
    def _check_state(record: FileRecord, info: os.stat_result) -> None:
        state = (
            info.st_size,
            info.st_mtime_ns,
            info.st_dev,
            info.st_ino,
        )

        if state != record.state or not stat.S_ISREG(info.st_mode):
            raise ImageChangedError(
                "File changed since scanning. Scan again before hashing."
            )
