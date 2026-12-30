"""A data/tudasbazis.md betöltése a futó backendbe: make seed"""
import os
import re
from pathlib import Path

import requests

KNOWLEDGE_FILE = Path(__file__).parents[2] / "data" / "tudasbazis.md"
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")


def parse(markdown: str) -> list[tuple[str, str]]:
    """Minden "## Cím" szakaszból egy (cím, szöveg) pár lesz."""
    sections = re.split(r"^## ", markdown, flags=re.MULTILINE)[1:]
    return [
        (title.strip(), text.strip())
        for title, text in (section.split("\n", 1) for section in sections)
    ]


def missing(documents: list[tuple[str, str]], existing: list[dict]) -> list[tuple[str, str]]:
    titles = {document["title"] for document in existing}
    return [document for document in documents if document[0] not in titles]


def main():
    existing = requests.get(f"{API_BASE_URL}/list_documents", timeout=30).json()["documents"]
    documents = missing(parse(KNOWLEDGE_FILE.read_text(encoding="utf-8")), existing)
    for title, text in documents:
        # Az első kérésnél töltődik le az embedding modell, ezért hosszú az időkorlát.
        requests.post(f"{API_BASE_URL}/add_document",
                      json={"title": title, "text": text}, timeout=600).raise_for_status()
    print(f"{len(documents)} új dokumentum betöltve.")


if __name__ == "__main__":
    main()
