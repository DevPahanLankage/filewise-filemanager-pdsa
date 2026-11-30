from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from io import BytesIO
from threading import Event

from PIL import Image, ImageOps, UnidentifiedImageError

from filewise.contracts.models import AnalysisOptions, FileRecord
from filewise.core.analysis.content import (
    AnalysisInputError,
    FileChangedError,
    check_cancel,
    read_content,
    validate_record,
)

ImageChangedError = FileChangedError


class ImageHashingService:
    """Generate perceptual hashes and compare images."""

    SUPPORTED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".webp"})

    HASH_SIZE = 8
    IMAGE_SIZE = 32

    def hash_image(
        self,
        record: FileRecord,
        cancel: Event | None = None,
        options: AnalysisOptions | None = None,
    ) -> str:
        """Generate a 64-bit perceptual hash for an image file."""

        if record.extension not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported image type: {record.extension}")

        content = read_content(record, cancel, options or AnalysisOptions())
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(content)) as image:
                    if image.width * image.height > 25_000_000:
                        raise AnalysisInputError(
                            "resource_limit", "Image exceeds 25 million pixels."
                        )
                    if getattr(image, "n_frames", 1) > 1:
                        raise AnalysisInputError(
                            "unsupported", "Multi-frame image similarity is not supported."
                        )
                    check_cancel(cancel)
                    image.load()
                    oriented = ImageOps.exif_transpose(image).convert("RGBA")
                    background = Image.new("RGBA", oriented.size, "white")
                    background.alpha_composite(oriented)
                    grayscale = background.convert("L")
                    resized = grayscale.resize(
                        (self.IMAGE_SIZE, self.IMAGE_SIZE),
                        Image.Resampling.LANCZOS,
                    )
                    pixels = list(resized.get_flattened_data())
        except AnalysisInputError:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
            raise AnalysisInputError(
                "resource_limit", "Image exceeds safe decoding limits."
            ) from error
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as error:
            raise ValueError("Could not read image file.") from error

        coefficients = self._calculate_dct(pixels, cancel)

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
                bits = (bits << 1) | (coefficients[row][column] > median)

        validate_record(record)
        check_cancel(cancel)
        return f"{bits:016x}"

    @classmethod
    def _calculate_dct(
        cls,
        pixels: Sequence[int],
        cancel: Event | None = None,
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
            check_cancel(cancel)
            row = []

            for horizontal in range(hash_size):
                total = 0.0

                for y in range(size):
                    for x in range(size):
                        pixel = pixels[y * size + x]

                        total += pixel * cosine[vertical][y] * cosine[horizontal][x]

                row.append(total)

            result.append(row)

        return result

    @staticmethod
    def _median(values: Sequence[float]) -> float:
        ordered = sorted(values)
        middle = len(ordered) // 2

        return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2

    @staticmethod
    def similarity(hash_a: str, hash_b: str) -> float:
        """Return normalized similarity using Hamming distance."""

        if (
            len(hash_a) != 16
            or len(hash_b) != 16
            or any(character not in "0123456789abcdefABCDEF" for character in hash_a + hash_b)
        ):
            raise ValueError("Both hashes must be 64-bit hexadecimal strings.")

        value_a = int(hash_a, 16)
        value_b = int(hash_b, 16)

        distance = (value_a ^ value_b).bit_count()

        return 1.0 - distance / 64
