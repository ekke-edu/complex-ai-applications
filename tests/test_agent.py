import json

import groq
import pytest
from conftest import BAD_TOOL_CALL, ToolCall

from src.backend import agent, config, llm


class FakeToolbox:
    definitions = [{"type": "function", "function": {
        "name": "check_services", "description": "", "parameters": {"type": "object"}}}]

    def __init__(self):
        self.calls = []

    async def run(self, name, arguments):
        self.calls.append(name)
        return {"mongodb": {"ok": False}}


def submit(evidence=(1,), confidence="biztos"):
    return ToolCall("submit_diagnosis", {
        "cause": "Nem fut a MongoDB.", "solution": ["Indítsd el."],
        "evidence": list(evidence), "confidence": confidence})


async def run(groq_stub, toolbox=None):
    return [event async for event in agent.diagnose(
        groq_stub.client, toolbox or FakeToolbox(), "Nem megy a chat")]


async def test_agent_investigates_then_gives_a_diagnosis(groq_stub):
    groq_stub.will_reply(ToolCall("check_services", {}), submit())

    step, diagnosis = await run(groq_stub)

    assert step == {"type": "step", "number": 1, "tool": "check_services",
                    "arguments": {}, "result": {"mongodb": {"ok": False}}}
    assert diagnosis == {
        "type": "diagnosis", "cause": "Nem fut a MongoDB.", "solution": ["Indítsd el."],
        "evidence": [1], "confidence": "biztos"}
    tool_message = groq_stub.requests[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert json.loads(tool_message["content"]) == {
        "step": 1, "result": {"mongodb": {"ok": False}}}


async def test_model_knows_the_real_setting_names(groq_stub):
    groq_stub.will_reply(ToolCall("check_services", {}), submit())

    await run(groq_stub)

    instructions = groq_stub.requests[0]["messages"][0]["content"]
    assert "NEO4J_URI" in config.SETTING_NAMES
    assert all(name in instructions for name in config.SETTING_NAMES)


async def test_diagnosis_without_investigation_is_sent_back(groq_stub):
    groq_stub.will_reply(submit(), ToolCall("check_services", {}), submit())

    events = await run(groq_stub)

    assert [event["type"] for event in events] == ["step", "diagnosis"]
    assert "error" in groq_stub.requests[1]["messages"][-1]["content"]


async def test_diagnosis_without_real_evidence_is_marked_uncertain(groq_stub):
    groq_stub.will_reply(ToolCall("check_services", {}), submit(evidence=[4]))

    diagnosis = (await run(groq_stub))[-1]

    assert (diagnosis["evidence"], diagnosis["confidence"]) == ([], "bizonytalan")


async def test_malformed_diagnosis_can_be_corrected(groq_stub):
    groq_stub.will_reply(ToolCall("check_services", {}),
                         ToolCall("submit_diagnosis", {"cause": "?"}), submit())

    assert (await run(groq_stub))[-1]["type"] == "diagnosis"


@pytest.mark.parametrize("change", [{"cause": "  "}, {"solution": ["Indítsd el.", ""]}])
async def test_blank_diagnosis_is_sent_back(groq_stub, change):
    blank = ToolCall("submit_diagnosis", {**submit().arguments, **change})
    groq_stub.will_reply(ToolCall("check_services", {}), blank, submit())

    assert (await run(groq_stub))[-1]["cause"] == "Nem fut a MongoDB."
    assert len(groq_stub.requests) == 3


async def test_plain_text_reply_is_steered_back_to_the_tools(groq_stub):
    groq_stub.will_reply("Szerintem a MongoDB.", ToolCall("check_services", {}), submit())

    assert [event["type"] for event in await run(groq_stub)] == ["step", "diagnosis"]


async def test_repeated_call_is_not_run_again(groq_stub):
    groq_stub.will_reply(ToolCall("check_services", {}), ToolCall("check_services", {}), submit())
    toolbox = FakeToolbox()

    events = await run(groq_stub, toolbox)

    assert toolbox.calls == ["check_services"]
    assert [event["type"] for event in events] == ["step", "diagnosis"]
    assert "error" in groq_stub.requests[2]["messages"][-1]["content"]


async def test_nonexistent_tool_does_not_break_the_investigation(groq_stub):
    groq_stub.will_reply(ToolCall("check_services", {}), BAD_TOOL_CALL, submit())

    assert [event["type"] for event in await run(groq_stub)] == ["step", "diagnosis"]


async def test_other_rejected_requests_are_not_hidden(groq_stub):
    groq_stub.will_reply(400)

    with pytest.raises(groq.BadRequestError):
        await run(groq_stub)


async def test_last_turn_forces_a_diagnosis(groq_stub):
    looking = [ToolCall("search_knowledge", {"query": str(i)}) for i in range(agent.MAX_TURNS - 1)]
    groq_stub.will_reply(*looking, submit())

    assert (await run(groq_stub))[-1]["type"] == "diagnosis"
    assert groq_stub.requests[-1]["tool_choice"]["function"]["name"] == "submit_diagnosis"
    assert groq_stub.requests[0]["tool_choice"] == "auto"


async def test_agent_gives_up_after_the_limit(groq_stub):
    groq_stub.will_reply(*[ToolCall("check_services", {})] * agent.MAX_TURNS)
    toolbox = FakeToolbox()

    with pytest.raises(llm.InvalidModelOutput):
        await run(groq_stub, toolbox)

    assert len(groq_stub.requests) == agent.MAX_TURNS
