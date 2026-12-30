import httpx
import pytest

from src.backend import config, knowledge
from src.backend.diagnostics import ErrorLog, Toolbox


class FakeMongo:
    def __init__(self, error=None):
        self.error = error
        self.admin = self

    async def command(self, name):
        if self.error:
            raise self.error
        return {"ok": 1}


class FakeNeo4j:
    async def verify_connectivity(self):
        pass


def prometheus(request):
    """A Prometheus és a Grafana HTTP-válaszai."""
    if request.url.path != "/api/v1/query":
        return httpx.Response(200, text="ok")
    query = request.url.params["query"]
    if query.startswith("up"):
        result = [{"metric": {}, "value": [0, "1"]}]
    elif "duration" in query:
        result = [{"metric": {"handler": "/chat"}, "value": [0, "1.234"]},
                  {"metric": {"handler": "/ask_rag"}, "value": [0, "NaN"]}]
    else:
        result = [
            {"metric": {"handler": "/chat", "status": "2xx"}, "value": [0, "3.02"]},
            {"metric": {"handler": "/chat", "status": "5xx"}, "value": [0, "2"]},
            {"metric": {"handler": "/ask_rag", "status": "2xx"}, "value": [0, "0"]},
            {"metric": {"handler": "/metrics", "status": "2xx"}, "value": [0, "60"]}]
    return httpx.Response(200, json={"status": "success", "data": {"result": result}})


@pytest.fixture
def toolbox(collection, embed):
    return Toolbox(
        mongo_client=FakeMongo(), neo4j_driver=FakeNeo4j(), collection=collection,
        embed=embed, errors=ErrorLog(), openapi=lambda: {"paths": {}},
        http=httpx.AsyncClient(transport=httpx.MockTransport(prometheus)))


async def test_healthy_services_are_reported(toolbox):
    result = await toolbox.run("check_services", "{}")

    assert {name: service["ok"] for name, service in result.items()} == {
        "mongodb": True, "neo4j": True, "chromadb": True, "prometheus": True, "grafana": True}
    assert result["chromadb"]["documents"] == 0


async def test_one_broken_service_does_not_hide_the_others(toolbox):
    toolbox.mongo_client = FakeMongo(ConnectionError("mongo:27017: getaddrinfo failed"))

    result = await toolbox.run("check_services", "{}")

    assert result["mongodb"] == {
        "ok": False, "error": "ConnectionError: mongo:27017: getaddrinfo failed"}
    assert result["neo4j"]["ok"] is True


async def test_metrics_are_summarised_per_endpoint(toolbox):
    result = await toolbox.run("read_metrics", '{"minutes": 30}')

    assert result == {"backend_scraped": True, "endpoints": {
        "/chat": {"2xx": 3, "5xx": 2, "average_seconds": 1.23}}}


async def test_unreachable_prometheus_is_a_result_not_a_crash(toolbox):
    def refuse(request):
        raise httpx.ConnectError("connection refused")
    toolbox.http = httpx.AsyncClient(transport=httpx.MockTransport(refuse))

    result = await toolbox.run("read_metrics", '{"minutes": 30}')

    assert result == {"error": "ConnectError: connection refused"}


async def test_recent_errors_are_listed_newest_first(toolbox):
    toolbox.errors.add("/chat", 500, "első")
    toolbox.errors.add("/ask_rag", 429, "második")

    errors = (await toolbox.run("read_errors", "{}"))["errors"]

    assert [(e["endpoint"], e["status"], e["message"]) for e in errors] == [
        ("/ask_rag", 429, "második"), ("/chat", 500, "első")]


async def test_repeated_errors_are_merged(toolbox):
    for _ in range(3):
        toolbox.errors.add("/chat", 422, "session_id hiányzik")
    toolbox.errors.add("/chat", 500, "más hiba")

    errors = (await toolbox.run("read_errors", "{}"))["errors"]

    assert [(e["message"], e["count"]) for e in errors] == [
        ("más hiba", 1), ("session_id hiányzik", 3)]


async def test_config_never_reveals_secrets(toolbox, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_nagyontitkos")
    monkeypatch.setattr(
        "src.backend.config.MONGO_URI", "mongodb://kata:jelszo@mongo:27017")

    result = await toolbox.run("read_config", "{}")

    assert result["GROQ_API_KEY"] == "beállítva"
    assert result["MONGO_URI"] == "mongodb://mongo:27017"
    assert result["NEO4J_URI"] == "bolt://neo4j:7687"
    assert "titkos" not in str(result) and "jelszo" not in str(result)


async def test_config_uses_the_real_setting_names(toolbox):
    result = await toolbox.run("read_config", "{}")

    assert set(config.SETTING_NAMES) <= set(result)


async def test_missing_key_is_visible_in_config(toolbox, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")

    assert (await toolbox.run("read_config", "{}"))["GROQ_API_KEY"] == "hiányzik"


async def test_knowledge_search_returns_matching_guides(toolbox, embed):
    await knowledge.add_document(toolbox.collection, embed, "Kulcs", "Az api kulcs hibás.")
    await knowledge.add_document(toolbox.collection, embed, "Recept", "Leves paprika.")

    result = await toolbox.run("search_knowledge", '{"query": "api kulcs"}')

    assert result == {"guides": [{"title": "Kulcs", "text": "Az api kulcs hibás."}]}


@pytest.mark.parametrize("name, arguments", [
    ("delete_everything", "{}"),
    ("search_knowledge", "{}"),
    ("read_metrics", '{"minutes": 0}'),
    ("read_metrics", "nem json"),
])
async def test_invalid_calls_are_answered_with_an_error(toolbox, name, arguments):
    assert "error" in await toolbox.run(name, arguments)
