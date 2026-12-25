"""Optional local Poppler checks for the synthetic R2 fixture, no production file inputs."""

import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from app.services.report_exports import codec, generate
from tests.unit.test_report_exports import long_export


def main() -> None:
    data = long_export()
    with TemporaryDirectory() as work:
        pdf = Path(work) / "fixture.pdf"
        pdf.write_bytes(generate(data)["pdf"])
        text = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"]).decode()
        assert "canary" not in text.lower() and "96 groups" in text
        for group in codec.validate_json(data).groups:
            assert group.id in text
            for record in group.records:
                assert str(record.reference) in text
        subprocess.run(
            ["pdftoppm", "-gray", "-r", "72", str(pdf), str(Path(work) / "page")], check=True
        )
        pages = sorted(Path(work).glob("*.pgm"))
        assert len(pages) > 1
        for page in pages:
            header = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\n", page.read_bytes())
            assert header
            width, height = map(int, header.groups())
            pixels = page.read_bytes()[header.end() :]
            assert len(pixels) == width * height
            # Every raster must have visible content and a clear 10 mm perimeter.
            assert min(pixels) < 128
            for y in range(height):
                line = pixels[y * width : (y + 1) * width]
                assert min(line if y < 28 or y >= height - 28 else line[:28] + line[-28:]) == 255
        print(f"PASS {len(pages)} pages, 96 group IDs and references, margins, no canary")


if __name__ == "__main__":
    main()
