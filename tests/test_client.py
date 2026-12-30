"""A Streamlit felület a valódi app.py futtatásával, helyettesített backenddel."""
import json

import pytest
import requests
from streamlit.testing.v1 import AppTest

STEP = {"type": "step", "number": 1, "tool": "check_services", "arguments": {},
        "result": {"mongodb": {"ok": False}}}
DIAGNOSIS = {"type": "diagnosis", "cause": "Nem fut a MongoDB.", "solution": ["Indítsd el."],
             "evidence": [1], "confidence": "biztos"}


class FakeResponse:
    def __init__(self, status_code=200, data=None, events=()):
        self.status_code = status_code
        self.data = data
        self.events = events

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def json(self):
        return self.data

    def iter_lines(self):
        return [json.dumps(event).encode() for event in self.events]


def diagnose(monkeypatch, response):
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(data={"documents": []}))
    monkeypatch.setattr(requests, "post", lambda *a, **k: response)
    app = AppTest.from_file("../src/client/app.py", default_timeout=20).run()
    next(t for t in app.text_area if t.label == "Mi a probléma?").input("Nem megy a chat")
    next(b for b in app.button if b.label == "Vizsgálat").click()
    app.run()
    assert not app.exception
    return app


def test_diagnosis_shows_steps_and_evidence(monkeypatch):
    app = diagnose(monkeypatch, FakeResponse(events=[STEP, DIAGNOSIS]))

    assert any("1. Szolgáltatások ellenőrzése" in m.value for m in app.markdown)
    assert "Nem fut a MongoDB." in app.info[0].value
    assert "1. Indítsd el." in app.info[0].value
    assert any("biztos" in c.value and "1. lépés" in c.value for c in app.caption)


@pytest.mark.parametrize("response, message", [
    (FakeResponse(status_code=503, data={"detail": "Hiányzik a kulcs"}), "Hiányzik a kulcs"),
    (FakeResponse(events=[STEP, {"type": "error", "detail": "Elfogyott a keret"}]), "Elfogyott a keret"),
])
def test_failed_diagnosis_shows_the_reason(monkeypatch, response, message):
    app = diagnose(monkeypatch, response)

    assert [e.value for e in app.error] == [message]
    assert len(app.info) == 0


def test_graph_without_relations_is_not_shown_as_success(monkeypatch):
    message = "Nem találtam kapcsolatot a szövegben."
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(data={"documents": []}))
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(
        data={"message": message, "extracted_data": []}))
    app = AppTest.from_file("../src/client/app.py", default_timeout=20).run()
    next(t for t in app.text_area if t.label == "Szöveg" and "Streamlit" in t.placeholder).input("Szia!")
    next(b for b in app.button if b.label == "Gráf rajzolása").click()
    app.run()

    assert not app.exception
    assert len(app.success) == 0
    assert message in [i.value for i in app.info]
