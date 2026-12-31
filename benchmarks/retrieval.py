"""Run each synthetic collection in its own process on Linux."""

import argparse
import os
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from hintleaf.core.scanner import scan
from hintleaf.extraction import extract
from hintleaf.search import Results, search
from hintleaf.storage.content import content_search
from hintleaf.storage.database import location
from hintleaf.storage.indexer import indexed_search, refresh


def latency(label: str, operation: Callable[[], Results]) -> None:
    samples = []
    for _ in range(20):
        start = perf_counter()
        result = operation()
        samples.append((perf_counter() - start) * 1000)
        assert result.total == 1
    print(f"{label} median/p95 ms {median(samples):.3f} / {sorted(samples)[18]:.3f}")


def names(root: Path, count: int) -> None:
    for n in range(count):
        folder = root / f"unit-{n // 100}"
        if not n % 100:
            folder.mkdir()
        (folder / f"Cloud Computing {n}.txt").write_text(f"Example {n}")
    query = f"cloud {count - 1}"
    start = perf_counter()
    result = scan([root])
    print(f"scan ms {(perf_counter() - start) * 1000:.2f}")
    assert not result.errors and len(result.files) == count
    latency("memory", lambda files=result.files: search(files, query))
    del result
    start = perf_counter()
    refresh(root)
    print(f"index ms {(perf_counter() - start) * 1000:.2f}")
    start = perf_counter()
    refresh()
    print(f"unchanged ms {(perf_counter() - start) * 1000:.2f}")
    for n in range(count // 100):
        (root / f"unit-{n // 100}" / f"Cloud Computing {n}.txt").write_text(
            "revised notes"
        )
    start = perf_counter()
    refresh()
    print(f"1% changed ms {(perf_counter() - start) * 1000:.2f}")
    latency("indexed", lambda: indexed_search(query))


def documents(root: Path) -> None:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    for i in range(25):
        page = writer.add_blank_page(500, 800)
        font = DictionaryObject(
            {
                NameObject(k): NameObject(v)
                for k, v in (
                    ("/Type", "/Font"),
                    ("/Subtype", "/Type1"),
                    ("/BaseFont", "/Helvetica"),
                )
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        lines = " ".join(
            f"(Cloud storage design on page {i + 1} line {n}) Tj T*" for n in range(40)
        )
        stream.set_data(f"BT /F1 12 Tf 16 TL 20 750 Td {lines} ET".encode())
        page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    data = output.getvalue()
    (root / "notes.pdf").write_bytes(data)
    start = perf_counter()
    doc = extract(data, "pdf")
    print(f"25-page PDF ms {(perf_counter() - start) * 1000:.2f}")
    assert len(doc.passages) == 25 and doc.status == "ok"
    for i in range(50):
        text = f"# Unit {i}\n" + (
            "Distributed systems and replication. ಕನ್ನಡ\n" * (100 if i < 45 else 5000)
        )
        (root / f"{i}.md").write_text(text, encoding="utf-8")
    start = perf_counter()
    refresh(root, content=True)
    print(f"content indexing ms {(perf_counter() - start) * 1000:.2f}")
    latency("content", lambda: content_search("cloud storage design"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("size", choices=["100", "1000", "10000", "documents"])
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        root = Path(folder) / "collection"
        root.mkdir()
        os.environ["HINTLEAF_INDEX"] = str(root.parent / "index.db")
        if args.size == "documents":
            documents(root)
        else:
            names(root, int(args.size))
        print("database bytes", location().stat().st_size)
        status = Path("/proc/self/status").read_text().splitlines()
        print(next(line for line in status if line.startswith("VmHWM:")))


if __name__ == "__main__":
    main()
