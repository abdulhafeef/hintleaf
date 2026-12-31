"""Short-lived worker for container formats. Communicate through pipes only."""

import json
import logging
import sys
from dataclasses import asdict

from .models import Document, Limits
from .readers import docx, pdf


def main() -> None:
    if sys.platform.startswith("linux"):
        import resource

        cap = 512 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
    logging.disable(logging.CRITICAL)
    limits = Limits(**json.loads(sys.argv[2]))
    data = sys.stdin.buffer.read(min(limits.size + 1, sys.maxsize))
    try:
        result = {"pdf": pdf, "docx": docx}[sys.argv[1]](data, limits)
    except ImportError:
        result = Document("unavailable", warning="Install the documents extra")
    except MemoryError:
        result = Document("limit", warning="Worker memory limit reached")
    except Exception as exc:
        # Preserve an error category without leaking source text or parser logs.
        result = Document(
            "invalid", warning=f"Document parsing failed ({type(exc).__name__})"
        )
    sys.stdout.buffer.write(json.dumps(asdict(result), ensure_ascii=False).encode())


if __name__ == "__main__":
    main()
