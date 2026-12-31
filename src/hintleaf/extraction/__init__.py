"""Read bounded source bytes and isolate expensive parsers."""

import json
import subprocess
import sys
from dataclasses import asdict
from threading import Event
from time import monotonic

from .models import DEFAULT_LIMITS, Document, Limits, Passage
from .readers import plaintext

FORMATS = {
    ".txt": "text",
    ".md": "text",
    ".markdown": "text",
    ".docx": "docx",
    ".pdf": "pdf",
}


def extract(
    data: bytes, kind: str, limits: Limits = DEFAULT_LIMITS, cancel: Event | None = None
) -> Document:
    if len(data) > limits.size:
        return Document("limit", warning="Document size limit exceeded")
    if kind == "text":
        return plaintext(data, limits)
    if kind not in ("pdf", "docx"):
        return Document("unsupported")
    command = [
        sys.executable,
        "-I",
        "-m",
        "hintleaf.extraction.worker",
        kind,
        json.dumps(asdict(limits)),
    ]
    deadline = monotonic() + limits.seconds
    with subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as worker:
        payload: bytes | None = data
        while True:
            if cancel and cancel.is_set():
                worker.kill()
                raise InterruptedError("Extraction cancelled")
            remaining = deadline - monotonic()
            if remaining <= 0:
                worker.kill()
                return Document("limit", warning="Extraction timed out")
            try:
                output, _ = worker.communicate(payload, timeout=min(0.2, remaining))
                break
            except subprocess.TimeoutExpired:
                payload = None
        if worker.returncode:
            return Document("error", warning="Document worker stopped unexpectedly")
        try:
            result = json.loads(output)
            return Document(
                result["status"],
                [Passage(**p) for p in result["passages"]],
                result["warning"],
            )
        except (ValueError, KeyError, TypeError):
            return Document("error", warning="Invalid document worker response")
