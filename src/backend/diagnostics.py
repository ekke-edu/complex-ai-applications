"""A diagnosztikai ügynök eszközei. Mindegyik csak olvas, semmit nem módosít."""
import asyncio
import math
import os
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.backend import config
from src.backend.knowledge import Embedder, search
from src.backend.llm import EMBEDDING_MODEL, TEXT_MODEL, VISION_MODEL

PROBE_TIMEOUT = 5
MAX_ERROR_CHARS = 180  # A modell percenkénti kerete szűk, a hiba lényege az elején van.


class ErrorLog:
    """A backend utolsó hibái, memóriában."""

    def __init__(self):
        self._entries = deque(maxlen=5)

    def add(self, endpoint: str, status: int, message: str):
        """Az egymás utáni azonos hibák egy bejegyzésbe kerülnek."""
        error = {"endpoint": endpoint, "status": status, "message": message[:MAX_ERROR_CHARS]}

        if self._entries and self._entries[0]["error"] == error:
            self._entries[0]["count"] += 1
            self._entries[0]["time"] = time.time()
        else:
            self._entries.appendleft({"error": error, "count": 1, "time": time.time()})

    def recent(self) -> list[dict]:
        """A legfrissebb hiba van elöl."""
        result = []
        for entry in self._entries:
            seconds_ago = round(time.time() - entry["time"])
            result.append({"seconds_ago": seconds_ago, "count": entry["count"], **entry["error"]})
        return result


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MetricsArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minutes: int = Field(ge=1, le=1440, description="Hány percre visszamenőleg")


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(description="Hibaüzenet vagy rövid keresőkifejezés")


# Név: (paraméterek, leírás a modellnek). A név egyben a Toolbox metódusa.
TOOLS: dict[str, tuple[type[BaseModel], str]] = {
    "check_services": (
        NoArguments, "A MOSTANI állapot: elérhető-e a MongoDB, a Neo4j, a ChromaDB, a Prometheus és a Grafana."),
    "read_errors": (
        NoArguments, "A backend KORÁBBI hibái: hány másodperce, végpont, HTTP státusz, üzenet. Lehet, hogy azóta megoldódtak."),
    "read_metrics": (
        MetricsArguments, "Kérések száma státuszonként és átlagos válaszidő végpontonként, a Prometheusból."),
    "read_config": (
        NoArguments, "Beállítások: van-e Groq kulcs, modellek, adatbáziscímek, konténerben fut-e a backend."),
    "read_endpoints": (
        NoArguments, "A backend valódi végpontjai, kötelező és elhagyható mezőikkel."),
    "search_knowledge": (
        SearchArguments, "Keresés a projekt hibaelhárító leírásaiban."),
}


def tool_definition(name: str, arguments: type[BaseModel], description: str) -> dict:
    """Az eszköz leírása abban a formában, ahogy a Groq várja."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": arguments.model_json_schema(),
        },
    }


def describe(error: Exception) -> str:
    """Rövid hibaszöveg a típussal együtt, pl. „ConnectError: connection refused”."""
    return f"{type(error).__name__}: {error}"[:MAX_ERROR_CHARS]


def without_password(url: str) -> str:
    """A cím a benne lévő felhasználónév és jelszó nélkül."""
    parts = urlsplit(url)
    host = parts.netloc.split("@")[-1]
    return f"{parts.scheme}://{host}"


def request_fields(operation: dict, schemas: dict) -> dict:
    """Egy végpont kötelező és elhagyható mezői az OpenAPI leírásból."""
    if "requestBody" not in operation:
        return {}

    # Egy végpont vagy JSON-t, vagy űrlapot vár, ezért az első (egyetlen) elem kell.
    content = list(operation["requestBody"]["content"].values())[0]
    # A mezőkre hivatkozás mutat, pl. "#/components/schemas/ChatInput".
    schema_name = content["schema"]["$ref"].split("/")[-1]
    schema = schemas[schema_name]

    required = schema.get("required", [])
    optional = [field for field in schema["properties"] if field not in required]
    fields = {"required": required}
    if optional:
        fields["optional"] = optional
    return fields


async def probe(check: Awaitable) -> dict:
    """Lefuttat egy ellenőrzést, és a hibát is eredményként adja vissza."""
    try:
        await asyncio.wait_for(check, PROBE_TIMEOUT)
        return {"ok": True}
    except asyncio.TimeoutError:
        return {"ok": False, "error": f"{PROBE_TIMEOUT} másodpercen belül nem válaszolt"}
    except Exception as error:
        return {"ok": False, "error": describe(error)}


@dataclass
class Toolbox:
    mongo_client: Any
    neo4j_driver: Any
    collection: Any
    embed: Embedder
    errors: ErrorLog
    openapi: Callable[[], dict]
    http: httpx.AsyncClient

    definitions = [tool_definition(name, *tool) for name, tool in TOOLS.items()]

    async def run(self, name: str, arguments: str) -> dict:
        """Az eszköz hibája is eredmény: a modell abból is következtethet."""
        if name not in TOOLS:
            return {"error": f"Nincs ilyen eszköz: {name}"}

        arguments_model, _ = TOOLS[name]
        tool = getattr(self, name)  # pl. "read_errors" -> self.read_errors
        try:
            parsed = arguments_model.model_validate_json(arguments or "{}")
            return await tool(**parsed.model_dump())
        except ValidationError as error:
            return {"error": f"Hibás paraméter: {error.errors()[0]['msg']}"}
        except Exception as error:
            return {"error": describe(error)}

    async def _get(self, url: str, **params) -> httpx.Response:
        response = await self.http.get(url, params=params, timeout=PROBE_TIMEOUT)
        return response.raise_for_status()

    async def check_services(self) -> dict:
        # Egyszerre indulnak, így egy leállt szolgáltatás nem tartja fel a többit.
        mongodb, neo4j, prometheus, grafana = await asyncio.gather(
            probe(self.mongo_client.admin.command("ping")),
            probe(self.neo4j_driver.verify_connectivity()),
            probe(self._get(f"{config.PROMETHEUS_URL}/-/healthy")),
            probe(self._get(f"{config.GRAFANA_URL}/api/health")),
        )
        documents = await asyncio.to_thread(self.collection.count)
        return {
            "mongodb": mongodb,
            "neo4j": neo4j,
            "chromadb": {"ok": True, "documents": documents},
            "prometheus": prometheus,
            "grafana": grafana,
        }

    async def read_errors(self) -> dict:
        return {"errors": self.errors.recent()}

    async def _query(self, promql: str) -> list[tuple[dict, float]]:
        """Prometheus lekérdezés; (címkék, érték) párokat ad vissza."""
        response = await self._get(f"{config.PROMETHEUS_URL}/api/v1/query", query=promql)
        pairs = []
        for series in response.json()["data"]["result"]:
            _timestamp, value = series["value"]
            pairs.append((series["metric"], float(value)))
        return pairs

    async def read_metrics(self, minutes: int) -> dict:
        # increase(...[30m]): mennyivel nőtt a számláló az elmúlt 30 percben.
        request_count = f"sum by (handler, status) (increase(http_requests_total[{minutes}m]))"
        total_time = f"sum by (handler) (increase(http_request_duration_seconds_sum[{minutes}m]))"
        total_count = f"sum by (handler) (increase(http_request_duration_seconds_count[{minutes}m]))"

        up, counts, averages = await asyncio.gather(
            self._query('up{job="fastapi-backend"}'),
            self._query(request_count),
            self._query(f"{total_time} / {total_count}"),
        )

        endpoints: dict[str, dict] = {}
        for labels, value in counts:
            handler = labels["handler"]
            count = round(value)
            # A /metrics-et maga a Prometheus hívja, az nem érdekes.
            if count == 0 or handler == "/metrics":
                continue
            if handler not in endpoints:
                endpoints[handler] = {}
            endpoints[handler][labels["status"]] = count

        for labels, value in averages:
            handler = labels["handler"]
            # Ha nem volt kérés, a 0/0 osztás eredménye NaN.
            if handler in endpoints and not math.isnan(value):
                endpoints[handler]["average_seconds"] = round(value, 2)

        backend_scraped = any(value == 1 for _, value in up)
        return {"backend_scraped": backend_scraped, "endpoints": endpoints}

    async def read_config(self) -> dict:
        """A kulcsnak csak a megléte, a címek pedig jelszó nélkül kerülnek a modellhez."""
        return {
            "GROQ_API_KEY": "beállítva" if os.getenv("GROQ_API_KEY") else "hiányzik",
            "GROQ_TEXT_MODEL": TEXT_MODEL,
            "GROQ_VISION_MODEL": VISION_MODEL,
            "MONGO_URI": without_password(config.MONGO_URI),
            "NEO4J_URI": without_password(config.NEO4J_URI),
            "PROMETHEUS_URL": without_password(config.PROMETHEUS_URL),
            "GRAFANA_URL": without_password(config.GRAFANA_URL),
            "embedding_model": EMBEDDING_MODEL,
            "backend_in_container": os.path.exists("/.dockerenv"),
        }

    async def read_endpoints(self) -> dict:
        """A FastAPI saját OpenAPI leírásából, ugyanebből készül a /docs oldal is."""
        spec = self.openapi()
        schemas = spec["components"]["schemas"]
        endpoints = {}
        for path, methods in spec["paths"].items():
            for method, operation in methods.items():
                endpoints[f"{method.upper()} {path}"] = request_fields(operation, schemas)
        return endpoints

    async def search_knowledge(self, query: str) -> dict:
        hits = await search(self.collection, self.embed, [query])
        return {"guides": [{"title": hit.title, "text": hit.text} for hit in hits]}
