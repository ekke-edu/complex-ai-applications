import json

import pytest
from conftest import ToolCall
from fastapi.testclient import TestClient

from src.backend import api

SEEN = {"description": "Hibaüzenet", "visible_text": "Error 401",
        "search_query": "401 api kulcs"}


class FakeChatCollection:
    """A MongoDB-gyűjtemény általunk használt része, memóriában."""

    def __init__(self):
        self.docs = []

    async def insert_many(self, docs):
        self.docs.extend(docs)

    def find(self, query):
        self._found = [d for d in self.docs if d["session_id"] == query["session_id"]]
        return self

    def sort(self, key, direction):
        self._found.sort(key=lambda d: d[key], reverse=direction < 0)
        return self

    async def to_list(self, length):
        return self._found[:length]


class FakeNeo4j:
    def __init__(self):
        self.queries = []

    def session(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def run(self, query, **params):
        self.queries.append((" ".join(query.split()), params))

    async def close(self):
        pass


@pytest.fixture
def server(groq_stub, collection, embed, monkeypatch):
    monkeypatch.setattr(api, "collection", collection)
    monkeypatch.setattr(api, "embed_texts", embed)
    with TestClient(api.app) as client:
        api.app.state.groq_client = groq_stub.client
        api.app.state.chat_collection = FakeChatCollection()
        api.app.state.neo4j_driver = FakeNeo4j()
        yield client


def reply(answer, used_sources=()):
    return {"answer": answer, "used_sources": list(used_sources)}


def conversation(request):
    return [m for m in request["messages"] if m["role"] != "system"]


def upload(server, content, prompt="Mi a baj?"):
    return server.post("/chat_with_image", data={"session_id": "s1", "prompt": prompt},
                       files={"file": ("kep.png", content, "image/png")})


def test_server_starts_without_api_key_and_explains_what_is_missing(server):
    api.app.state.groq_client = None

    response = server.post("/chat", json={"session_id": "s1", "prompt": "Szia"})

    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]
    assert server.get("/list_documents").status_code == 200


def test_document_can_be_added_and_listed(server):
    added = server.post("/add_document", json={"text": "Az api kulcs titkos."})

    assert added.status_code == 200
    assert added.json()["chunks"] == 1
    listed = server.get("/list_documents").json()
    assert listed["total_documents"] == 1
    assert listed["documents"] == [{
        "id": added.json()["doc_id"], "title": "Az api kulcs titkos.",
        "text": "Az api kulcs titkos."}]


def test_document_keeps_its_title(server):
    server.post("/add_document", json={"title": " Kulcskezelés ", "text": "Az api kulcs titkos."})

    assert server.get("/list_documents").json()["documents"][0]["title"] == "Kulcskezelés"


def test_long_text_without_title_gets_a_short_one(server):
    server.post("/add_document", json={"text": "Az api kulcs titkos, ezért ne oszd meg senkivel, és ne tedd fel a GitHubra."})

    title = server.get("/list_documents").json()["documents"][0]["title"]
    assert title == "Az api kulcs titkos, ezért ne oszd meg…"


def test_split_document_is_listed_once_in_original_order(server):
    text = " ".join(f"A leves {i}. adagja kész van!" for i in range(160))
    added = server.post("/add_document", json={"text": text}).json()

    listed = server.get("/list_documents").json()

    assert added["chunks"] > 10
    assert listed["total_documents"] == 1
    assert listed["documents"][0]["text"] == text


def test_empty_document_is_rejected(server):
    assert server.post("/add_document", json={"text": "  "}).status_code == 400


def test_rag_answers_from_the_matching_document(server, groq_stub):
    server.post("/add_document", json={"title": "Kulcs", "text": "Az api kulcs titkos."})
    groq_stub.will_reply("Titkos.")

    data = server.post("/ask_rag", json={"prompt": "Milyen az api kulcs?"}).json()

    assert data["llm_response"] == "Titkos."
    assert data["retrieved_context"] == "Kulcs: Az api kulcs titkos."
    assert "Az api kulcs titkos." in json.dumps(
        groq_stub.requests[0], ensure_ascii=False)


def test_empty_rag_answer_is_an_error(server, groq_stub):
    server.post("/add_document", json={"title": "Kulcs", "text": "Az api kulcs titkos."})
    groq_stub.will_reply("  ")

    assert server.post("/ask_rag", json={"prompt": "Milyen az api kulcs?"}).status_code == 502


def test_rag_without_matching_document_does_not_call_the_model(server, groq_stub):
    data = server.post("/ask_rag", json={"prompt": "Mi az a mongodb?"}).json()

    assert "Nincs elegendő információ" in data["llm_response"]
    assert groq_stub.requests == []


def test_chat_remembers_previous_messages(server, groq_stub):
    groq_stub.will_reply(reply("Szia Kata!"), reply("Kata vagy."))

    server.post("/chat", json={"session_id": "s1", "prompt": "Kata vagyok."})
    second = server.post("/chat", json={"session_id": "s1", "prompt": "Ki vagyok?"})

    assert second.json()["response"] == "Kata vagy."
    assert conversation(groq_stub.requests[1]) == [
        {"role": "user", "content": "Kata vagyok."},
        {"role": "assistant", "content": "Szia Kata!"},
        {"role": "user", "content": "Ki vagyok?"},
    ]


def test_chat_uses_matching_documents(server, groq_stub):
    server.post("/add_document", json={"title": "Kulcs", "text": "Az api kulcs 24 óráig él."})
    server.post("/add_document", json={"title": "Recept", "text": "A leves alapja a paprika."})
    groq_stub.will_reply(reply("24 óráig.", [1]))

    data = server.post("/chat", json={"session_id": "s1", "prompt": "Meddig él az api kulcs?"}).json()

    assert data["sources"] == ["Kulcs"]
    system = groq_stub.requests[0]["messages"][0]
    assert system["role"] == "system"
    assert "[1] Kulcs: Az api kulcs 24 óráig él." in system["content"]
    assert "paprika" not in system["content"]


def test_chat_follow_up_finds_documents_through_the_previous_answer(server, groq_stub):
    server.post("/add_document", json={"title": "Kulcs", "text": "Az api kulcs 24 óráig él."})
    groq_stub.will_reply(reply("Rossz az api kulcs."), reply("24 óráig.", [1]))

    server.post("/chat", json={"session_id": "s1", "prompt": "Mi a baj?"})
    data = server.post("/chat", json={"session_id": "s1", "prompt": "És meddig él?"}).json()

    assert data["sources"] == ["Kulcs"]


def test_chat_lists_only_the_documents_it_used(server, groq_stub):
    server.post("/add_document", json={"title": "Kulcs", "text": "Az api kulcs 24 óráig él."})
    groq_stub.will_reply(reply("Nem tudom.", [5]))

    data = server.post("/chat", json={"session_id": "s1", "prompt": "Ki kérte az api kulcsot?"}).json()

    assert data["sources"] == []


def test_chat_without_matching_document_has_no_sources(server, groq_stub):
    groq_stub.will_reply(reply("Szia!"))

    data = server.post("/chat", json={"session_id": "s1", "prompt": "Szia"}).json()

    assert data["sources"] == []


def test_image_answer_shows_its_sources_and_enters_the_chat_history(
        server, groq_stub, png_bytes):
    doc_id = server.post(
        "/add_document", json={"title": "Rossz kulcs", "text": "A 401 hiba: rossz az api kulcs."}).json()["doc_id"]
    groq_stub.will_reply(SEEN, {"answer": "Rossz a kulcs [1].", "used_sources": [1]},
                         reply("A kulcsról."))

    data = upload(server, png_bytes).json()
    server.post("/chat", json={"session_id": "s1", "prompt": "Miről volt szó?"})

    assert data["response"] == "Rossz a kulcs [1]."
    assert data["image_description"] == "Hibaüzenet"
    assert data["search_query"] == "401 api kulcs"
    source = data["sources"][0]
    assert (source["doc_id"], source["title"], source["text"], source["used"]) == (
        doc_id, "Rossz kulcs", "A 401 hiba: rossz az api kulcs.", True)
    history = [m["content"] for m in conversation(groq_stub.requests[2])]
    assert history == ["[Kép feltöltve: kep.png] - Mi a baj?", "Rossz a kulcs [1].",
                       "Miről volt szó?"]


def test_broken_image_is_a_client_error(server, groq_stub):
    response = upload(server, b"nem kep")

    assert response.status_code == 400
    assert groq_stub.requests == []


def test_too_large_image_is_refused(server, groq_stub, monkeypatch):
    monkeypatch.setattr(api, "MAX_UPLOAD_BYTES", 10)

    assert upload(server, b"x" * 11).status_code == 413
    assert groq_stub.requests == []


@pytest.mark.parametrize("groq_status, expected", [(429, 429), (503, 503), (401, 502)])
def test_groq_errors_get_a_meaningful_status(server, groq_stub, png_bytes, groq_status, expected):
    groq_stub.will_reply(groq_status)

    assert upload(server, png_bytes).status_code == expected


def test_malformed_model_output_is_not_saved(server, groq_stub, png_bytes):
    groq_stub.will_reply("nem json")

    assert upload(server, png_bytes).status_code == 502
    assert api.app.state.chat_collection.docs == []


def test_graph_relations_are_saved(server, groq_stub):
    relation = {"source": "Kata", "source_label": "Person", "target": "Python",
                "target_label": "Technology", "relationship": "HASZNÁLJA"}
    groq_stub.will_reply({"relations": [relation]})

    data = server.post("/extract_graph", json={"text": "Kata Pythont használ."}).json()

    assert data["extracted_data"] == [relation]
    query, params = api.app.state.neo4j_driver.queries[0]
    assert "(a:`Person`" in query and "[r:`HASZNÁLJA`]" in query
    assert params == {"source_name": "Kata", "target_name": "Python"}


@pytest.mark.parametrize("field, value", [
    ("source", ""), ("target", "  "), ("source_label", ""), ("relationship", ""),
    ("target_label", "Technology`) DETACH DELETE a //"),
])
def test_incomplete_or_unsafe_relation_is_not_saved(server, groq_stub, field, value):
    good = {"source": "Kata", "source_label": "Person", "target": "Python",
            "target_label": "Technology", "relationship": "HASZNÁLJA"}
    groq_stub.will_reply({"relations": [good, {**good, field: value}]})

    response = server.post("/extract_graph", json={"text": "Kata Pythont használ."})

    assert response.status_code == 502
    assert api.app.state.neo4j_driver.queries == []


def test_text_without_relations_is_not_reported_as_a_find(server, groq_stub):
    groq_stub.will_reply({"relations": []})

    data = server.post("/extract_graph", json={"text": "Szia!"}).json()

    assert data["extracted_data"] == []
    assert data["message"] == "Nem találtam kapcsolatot a szövegben."


def diagnose(server):
    response = server.post("/diagnose", json={"session_id": "s1", "problem": "Nem megy a chat"})
    return response, [json.loads(line) for line in response.text.splitlines()]


DIAGNOSIS = ToolCall("submit_diagnosis", {
    "cause": "Elfogyott a keret.", "solution": ["Várj egy percet."],
    "evidence": [1], "confidence": "biztos"})


def test_agent_sees_the_real_backend_errors(server, groq_stub):
    groq_stub.will_reply(429, ToolCall("read_errors", {}), DIAGNOSIS)
    server.post("/chat", json={"session_id": "s1", "prompt": "Szia"})

    response, (step, diagnosis) = diagnose(server)

    assert response.status_code == 200
    error = step["result"]["errors"][0]
    assert (error["endpoint"], error["status"]) == ("/chat", 429)
    assert "RateLimitError" in error["message"]
    assert diagnosis["cause"] == "Elfogyott a keret."


def test_invalid_requests_are_logged_for_the_agent(server, groq_stub):
    groq_stub.will_reply(ToolCall("read_errors", {}), DIAGNOSIS)
    server.post("/chat", json={"prompt": "Szia"})

    _, (step, _) = diagnose(server)

    error = step["result"]["errors"][0]
    assert (error["endpoint"], error["status"]) == ("/chat", 422)
    assert "session_id" in error["message"]


def test_diagnosis_enters_the_chat_history(server, groq_stub):
    groq_stub.will_reply(ToolCall("read_errors", {}), DIAGNOSIS)

    diagnose(server)

    contents = [doc["content"] for doc in api.app.state.chat_collection.docs]
    assert contents == ["[Diagnosztika] Nem megy a chat",
                        "Elfogyott a keret.\n1. Várj egy percet."]


def test_diagnosis_works_while_mongodb_is_down(server, groq_stub, monkeypatch):
    async def fail(docs):
        raise ConnectionError("mongo")
    monkeypatch.setattr(api.app.state.chat_collection, "insert_many", fail)
    groq_stub.will_reply(ToolCall("read_errors", {}), DIAGNOSIS)

    _, events = diagnose(server)

    assert [event["type"] for event in events] == ["step", "diagnosis"]


def test_groq_failure_during_diagnosis_is_reported_in_the_stream(server, groq_stub):
    groq_stub.will_reply(ToolCall("read_errors", {}), 503)

    _, events = diagnose(server)

    assert events[-1]["type"] == "error"
    assert "Groq" in events[-1]["detail"]


def test_agent_can_look_up_the_real_endpoints(server, groq_stub):
    groq_stub.will_reply(ToolCall("read_endpoints", {}), DIAGNOSIS)

    _, (step, _) = diagnose(server)

    assert step["result"]["POST /chat"] == {"required": ["session_id", "prompt"]}
    assert step["result"]["POST /add_document"] == {"required": ["text"], "optional": ["title"]}
    assert step["result"]["POST /chat_with_image"] == {"required": ["session_id", "prompt", "file"]}
    assert step["result"]["GET /list_documents"] == {}
