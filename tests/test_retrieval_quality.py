"""Mennyire találja meg a kereső a mellékelt tudásbázisban a jó leírást?"""
import pytest

from src.backend import knowledge, seed
from src.backend.llm import embed_texts

EXPECTED = [
    ("requests.exceptions.ConnectionError: HTTPConnectionPool(host='127.0.0.1', port=8000): Max retries exceeded",
     'A felület nem éri el a backendet'),
    ('Bind for 0.0.0.0:3000 failed: port is already allocated',
     'Foglalt port'),
    ('pymongo.errors.ServerSelectionTimeoutError: mongo:27017: [Errno 11001] getaddrinfo failed',
     'MongoDB nem elérhető'),
    ("neo4j.exceptions.ServiceUnavailable: Couldn't connect to neo4j:7687",
     'Neo4j nem elérhető'),
    ('Mi a Neo4j jelszava?',
     'Neo4j bejelentkezés'),
    ('groq.AuthenticationError: Error code: 401 Invalid API Key',
     'Hibás Groq kulcs'),
    ('Error code: 429 Rate limit reached for model',
     'Groq kéréskorlát'),
    ("ModuleNotFoundError: No module named 'fastembed'",
     'Hiányzó Python csomag'),
    ("make : The term 'make' is not recognized",
     'Nincs make parancs'),
    ('Cannot connect to the Docker daemon at unix:///var/run/docker.sock',
     'Nem fut a Docker'),
    ('no space left on device',
     'Betelt lemez'),
    ('Exited (137) OOMKilled',
     'Kevés memória'),
    ('422 Unprocessable Entity Field required session_id',
     '422-es válasz'),
    ('InvalidArgumentError: Collection expecting embedding with dimension of 3072, got 384',
     'Vektorméret hiba'),
    ('json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)',
     'JSON hiba'),
    ('IndentationError: unexpected indent',
     'Behúzási hiba'),
    ("AttributeError: 'NoneType' object has no attribute 'text'",
     'None érték'),
    ("RuntimeWarning: coroutine 'embed_texts' was never awaited",
     'Elfelejtett await'),
    ('CONFLICT (content): Merge conflict in README.md',
     'Git ütközés'),
    ('! [rejected] main -> main (fetch first)',
     'Elutasított git push'),
    ('Grafana panel No data',
     'Üres Grafana'),
    ('Prometheus targets fastapi-backend DOWN',
     'Prometheus target DOWN'),
    ('Hová tűnt a beszélgetésem frissítés után?',
     'Eltűnt beszélgetés'),
    ('Miért ilyen lassú az első indítás?',
     'Lassú első indulás'),
    ('Véletlenül feltöltöttem a kulcsomat a GitHubra',
     'Kulcs került a gitbe'),
    ('Milyen képet tölthetek fel?',
     'Nem elfogadott kép'),
]

UNRELATED = [
    'Mi ez?',
    'Mi látható a képen?',
    'Röviden foglald össze, mi látható ezen a képen.',
    'Mi a baj, és hogyan javítsam?',
    'Egy macska ül a kanapén.',
    'Budapest látképe naplementében',
    'egyszerűsített házi rajz geometriai formákkal',
    'Ki nyerte a 2014-es foci vb-t?',
    'gulyásleves recept',
    'piros sportautó',
    'esküvői csoportkép',
    'gitár akkordok',
    'Szia!',
    'Köszönöm!',
    'Mesélj egy viccet',
]


@pytest.mark.slow
async def test_retrieval_quality(collection):
    for title, text in seed.parse(seed.KNOWLEDGE_FILE.read_text(encoding="utf-8")):
        await knowledge.add_document(collection, embed_texts, title, text)

    missed = [
        query for query, title in EXPECTED
        if title not in [
            hit.title for hit in await knowledge.search(collection, embed_texts, [query])]
    ]
    false_hits = [
        query for query in UNRELATED
        if await knowledge.search(collection, embed_texts, [query])
    ]

    # Méréskor 26-ból 24 találat volt, téves nélkül; ennél rosszabb ne legyen.
    assert len(missed) <= 2, missed
    assert false_hits == []
