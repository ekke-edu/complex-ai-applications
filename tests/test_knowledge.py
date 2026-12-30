import threading

import pytest

from src.backend import knowledge


def test_short_text_stays_in_one_chunk():
    assert knowledge.split_text("  Egy rövid mondat.  ") == ["Egy rövid mondat."]


def test_long_text_is_split_at_sentence_ends():
    text = " ".join(f"Ez a(z) {i}. számú mondat a szövegben!" for i in range(40))

    chunks = knowledge.split_text(text, max_chars=200)

    assert len(chunks) > 1
    assert all(len(chunk) <= 200 for chunk in chunks)
    assert all(chunk.endswith("!") for chunk in chunks)
    assert " ".join(chunks) == text


def test_sentence_longer_than_limit_is_split_without_losing_words():
    text = " ".join(f"szó{i}" for i in range(100))

    chunks = knowledge.split_text(text, max_chars=50)

    assert all(len(chunk) <= 50 for chunk in chunks)
    assert " ".join(chunks) == text


def test_unbroken_text_is_still_limited():
    chunks = knowledge.split_text("x" * 120, max_chars=50)

    assert [len(chunk) for chunk in chunks] == [50, 50, 20]


async def test_search_returns_the_relevant_chunk_with_its_document(collection, embed):
    doc_id, _ = await knowledge.add_document(collection, embed, "", "A 401 hiba: rossz az api kulcs.")
    await knowledge.add_document(collection, embed, "", "A leves alapja a paprika.")

    hits = await knowledge.search(collection, embed, ["401 api kulcs"])

    assert [hit.text for hit in hits] == ["A 401 hiba: rossz az api kulcs."]
    assert hits[0].doc_id == doc_id


async def test_title_is_searchable_and_returned(collection, embed):
    await knowledge.add_document(collection, embed, "MongoDB hiba", "Nézd meg a naplót.")

    hits = await knowledge.search(collection, embed, ["mongodb"])

    assert [(hit.title, hit.text) for hit in hits] == [
        ("MongoDB hiba", "Nézd meg a naplót.")]


async def test_search_ignores_unrelated_chunks(collection, embed):
    await knowledge.add_document(collection, embed, "", "A leves alapja a paprika.")

    assert await knowledge.search(collection, embed, ["mongodb"]) == []


async def test_search_merges_queries_without_duplicates(collection, embed):
    await knowledge.add_document(collection, embed, "", "Az api kulcs titkos.")
    await knowledge.add_document(collection, embed, "", "A leves alapja a paprika.")

    hits = await knowledge.search(
        collection, embed, ["api kulcs", "api", "leves paprika"])

    assert sorted(hit.text for hit in hits) == [
        "A leves alapja a paprika.", "Az api kulcs titkos."]


async def test_search_limits_the_number_of_hits(collection, embed):
    for i in range(5):
        await knowledge.add_document(collection, embed, "", f"Az api kulcs {i}")

    assert len(await knowledge.search(collection, embed, ["api kulcs"], limit=3)) == 3


async def test_search_in_empty_collection(collection, embed):
    assert await knowledge.search(collection, embed, ["api"]) == []


async def test_search_without_usable_query(collection, embed):
    await knowledge.add_document(collection, embed, "", "Az api kulcs titkos.")

    assert await knowledge.search(collection, embed, ["", "  "]) == []


@pytest.mark.slow
async def test_real_model_separates_hungarian_topics(collection):
    from src.backend.llm import embed_texts
    await knowledge.add_document(collection, embed_texts, "", "A 401 Unauthorized hiba azt jelenti, hogy hiányzik vagy érvénytelen az API kulcs.")
    await knowledge.add_document(collection, embed_texts, "", "A gulyásleves marhahúsból, burgonyából és paprikából készül.")

    error_hits = await knowledge.search(
        collection, embed_texts, ["Képernyőkép: Error 401 invalid api key"])
    cat_hits = await knowledge.search(
        collection, embed_texts,
        ["Egy macska ül a kanapén.", "Röviden foglald össze, mi látható ezen a képen."])

    assert [hit.text[:9] for hit in error_hits] == ["A 401 Una"]
    assert cat_hits == []


async def test_database_work_does_not_block_other_requests(collection, embed):
    threads = []

    class Recorder:
        def __getattr__(self, name):
            def call(*args, **kwargs):
                threads.append(threading.current_thread())
                return getattr(collection, name)(*args, **kwargs)
            return call

    await knowledge.add_document(Recorder(), embed, "Kulcs", "Az api kulcs hibás.")
    await knowledge.search(Recorder(), embed, ["api kulcs"])

    assert threads and threading.main_thread() not in threads
