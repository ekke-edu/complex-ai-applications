import base64
import io
import json
import threading

import pytest
from PIL import Image

from src.backend import knowledge, llm, vision_rag

SEEN = {"description": "Hibaüzenet egy terminálban",
        "visible_text": "Error 401", "search_query": "401 api kulcs hiba"}


def decode(data_url):
    header, data = data_url.split(",", 1)
    assert header == "data:image/jpeg;base64"
    return Image.open(io.BytesIO(base64.b64decode(data)))


def text_sent(request):
    return "\n".join(
        part["text"] for message in request["messages"]
        for part in (message["content"] if isinstance(message["content"], list)
                     else [{"type": "text", "text": message["content"]}])
        if part["type"] == "text")


def images_sent(request):
    return [part for message in request["messages"]
            if isinstance(message["content"], list)
            for part in message["content"] if part["type"] == "image_url"]


def test_image_becomes_jpeg_data_url(png_bytes):
    assert decode(vision_rag.to_data_url(png_bytes)).size == (60, 40)


def test_large_image_is_scaled_down_keeping_its_ratio():
    buffer = io.BytesIO()
    Image.new("RGB", (4000, 2000)).save(buffer, "PNG")

    assert decode(vision_rag.to_data_url(buffer.getvalue())).size == (2048, 1024)


def test_transparent_background_becomes_white():
    buffer = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(buffer, "PNG")

    pixel = decode(vision_rag.to_data_url(buffer.getvalue())).getpixel((5, 5))
    assert min(pixel) > 250


def test_non_image_is_rejected():
    with pytest.raises(vision_rag.InvalidImage):
        vision_rag.to_data_url(b"ez nem kep")


async def test_answer_is_built_from_matching_knowledge(
        groq_stub, collection, embed, png_bytes):
    await knowledge.add_document(collection, embed, "Rossz kulcs", "A 401 hiba: rossz az api kulcs.")
    await knowledge.add_document(collection, embed, "Recept", "A leves alapja a paprika.")
    groq_stub.will_reply(SEEN, {"answer": "Rossz a kulcs [1].", "used_sources": [1]})

    result = await vision_rag.analyze_image(
        groq_stub.client, collection, embed, png_bytes, "Mi a baj?")

    assert result.answer == "Rossz a kulcs [1]."
    assert result.description == "Hibaüzenet egy terminálban"
    assert result.search_query == "401 api kulcs hiba"
    assert [(s.title, s.text, s.used) for s in result.sources] == [
        ("Rossz kulcs", "A 401 hiba: rossz az api kulcs.", True)]
    final_request = groq_stub.requests[1]
    assert "[1] Rossz kulcs: A 401 hiba: rossz az api kulcs." in text_sent(final_request)
    assert "Mi a baj?" in text_sent(final_request)
    assert "leves" not in text_sent(final_request)
    assert len(images_sent(final_request)) == 1


async def test_structured_answers_are_requested_without_randomness(
        groq_stub, collection, embed, png_bytes):
    groq_stub.will_reply(SEEN, {"answer": "Egy hibaüzenet.", "used_sources": []})

    await vision_rag.analyze_image(
        groq_stub.client, collection, embed, png_bytes, "Mi ez?")

    assert [request["temperature"] for request in groq_stub.requests] == [0, 0]


async def test_without_matching_knowledge_the_image_is_still_answered(
        groq_stub, collection, embed, png_bytes):
    await knowledge.add_document(collection, embed, "Recept", "A leves alapja a paprika.")
    groq_stub.will_reply(SEEN, {"answer": "Egy hibaüzenet.", "used_sources": []})

    result = await vision_rag.analyze_image(
        groq_stub.client, collection, embed, png_bytes, "Mi ez?")

    assert result.answer == "Egy hibaüzenet."
    assert result.sources == []


async def test_invented_source_numbers_are_dropped(
        groq_stub, collection, embed, png_bytes):
    await knowledge.add_document(collection, embed, "Rossz kulcs", "A 401 hiba: rossz az api kulcs.")
    groq_stub.will_reply(SEEN, {"answer": "Valami [7].", "used_sources": [0, 7, -1]})

    result = await vision_rag.analyze_image(
        groq_stub.client, collection, embed, png_bytes, "Mi a baj?")

    assert [s.used for s in result.sources] == [False]


@pytest.mark.parametrize("reply", ["nem json", {"description": "csak ennyi"}])
async def test_malformed_model_output_is_an_error(
        groq_stub, collection, embed, png_bytes, reply):
    groq_stub.will_reply(reply)

    with pytest.raises(llm.InvalidModelOutput):
        await vision_rag.analyze_image(
            groq_stub.client, collection, embed, png_bytes, "Mi ez?")


async def test_empty_answer_is_an_error(groq_stub, collection, embed, png_bytes):
    groq_stub.will_reply(SEEN, {"answer": "  ", "used_sources": []})

    with pytest.raises(llm.InvalidModelOutput):
        await vision_rag.analyze_image(
            groq_stub.client, collection, embed, png_bytes, "Mi ez?")


async def test_image_processing_does_not_block_other_requests(
        groq_stub, collection, embed, png_bytes, monkeypatch):
    threads = []
    original = vision_rag.to_data_url

    def recorder(image_bytes):
        threads.append(threading.current_thread())
        return original(image_bytes)

    monkeypatch.setattr(vision_rag, "to_data_url", recorder)
    groq_stub.will_reply(SEEN, {"answer": "Rossz a kulcs.", "used_sources": []})

    await vision_rag.analyze_image(groq_stub.client, collection, embed, png_bytes, "Mi a baj?")

    assert threads and threading.main_thread() not in threads
