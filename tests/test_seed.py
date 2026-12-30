from src.backend import seed


def test_sections_become_titled_documents():
    text = "# Cím\n\n## Első\nEgy sor.\nMásik sor.\n\n## Második\nVége.\n"

    assert seed.parse(text) == [("Első", "Egy sor.\nMásik sor."), ("Második", "Vége.")]


def test_bundled_knowledge_base_is_complete_and_unique():
    documents = seed.parse(seed.KNOWLEDGE_FILE.read_text(encoding="utf-8"))

    titles = [title for title, _ in documents]
    assert len(documents) >= 30
    assert len(set(titles)) == len(titles)
    assert all(text for _, text in documents)


def test_only_missing_documents_are_uploaded():
    documents = [("Első", "a"), ("Második", "b")]
    existing = [{"id": "1", "title": "Első", "text": "a"}]

    assert seed.missing(documents, existing) == [("Második", "b")]
