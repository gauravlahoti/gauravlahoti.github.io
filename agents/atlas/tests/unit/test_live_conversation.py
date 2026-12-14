"""Hands-free avatar conversation (spec 71): the state machine and the route.

The conversation is where the avatar is least supervised: it listens
continuously, takes turns by itself and can be interrupted. What must hold:
the visitor sees an honest state (listening, thinking, speaking), every turn
is recorded once with its real outcome, and the route enforces the same
origin, limits and budget as a typed question. No network: the Live session
is faked.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import api, live_brain
from app.app_utils import avatar_speak
from app.rate_limit import limiter


def _msg(heard=None, said=None, interrupted=False, complete=False, tool=None):
    sc = SimpleNamespace(
        input_transcription=SimpleNamespace(text=heard) if heard else None,
        output_transcription=SimpleNamespace(text=said) if said else None,
        model_turn=None, interrupted=interrupted, turn_complete=complete,
    )
    return SimpleNamespace(tool_call=tool, server_content=sc)


class FakeSession:
    def __init__(self, script):
        self.script = list(script)
        self.audio: list[bytes] = []

    async def receive(self):
        while self.script:
            item = self.script.pop(0)
            if item == "pause":
                await asyncio.sleep(0.5)
                continue
            yield item
        await asyncio.sleep(3600)

    async def send_realtime_input(self, audio=None, audio_stream_end=None):
        if audio is not None:
            self.audio.append(audio.data)

    async def send_tool_response(self, function_responses=None):
        self.tool_responses = function_responses

    async def send_client_content(self, turns=None, turn_complete=None):
        self.client_content = getattr(self, "client_content", []) + [turns]


async def _run_convo(script, seconds=1.5):
    convo = live_brain.LiveConversation(live_brain.ToolDispatcher("c1"))
    convo._session = FakeSession(script)
    convo._tasks = [asyncio.ensure_future(convo._read()), asyncio.ensure_future(convo._tick())]
    out = []

    async def collect():
        async for kind, value in convo.events():
            out.append((kind, value))

    task = asyncio.ensure_future(collect())
    await asyncio.sleep(seconds)
    task.cancel()
    for t in convo._tasks:
        t.cancel()
    return out


async def _run_convo_keep(script, seconds=1.5):
    convo = live_brain.LiveConversation(live_brain.ToolDispatcher("c1"))
    convo._session = FakeSession(script)
    convo._tasks = [asyncio.ensure_future(convo._read()), asyncio.ensure_future(convo._tick())]
    out = []

    async def collect():
        async for kind, value in convo.events():
            out.append((kind, value))

    task = asyncio.ensure_future(collect())
    await asyncio.sleep(seconds)
    task.cancel()
    for t in convo._tasks:
        t.cancel()
    return convo, out


class TestConversationStates:
    @pytest.mark.asyncio
    async def test_a_spoken_turn_goes_listening_thinking_speaking_listening(self) -> None:
        out = await _run_convo([
            _msg(heard="Which AWS certs"), _msg(heard=" does he hold?"), "pause",
            _msg(said="He holds three."), _msg(complete=True),
        ])
        states = [v for k, v in out if k == "state"]
        assert states == ["thinking", "speaking", "listening"]
        turn = next(v for k, v in out if k == "turn_end")
        assert turn["question"] == "Which AWS certs does he hold?"
        assert turn["answer"] == "He holds three."
        assert turn["status"] == "ok"
        assert [v for k, v in out if k == "user_words"] == ["Which AWS certs", " does he hold?"]

    @pytest.mark.asyncio
    async def test_talking_over_the_avatar_ends_its_turn_as_interrupted(self) -> None:
        out = await _run_convo([
            _msg(heard="Where does he work?"), _msg(said="He works at"),
            _msg(interrupted=True), _msg(heard="Actually, his certs?"),
        ])
        kinds = [k for k, _ in out]
        assert "interrupted" in kinds
        turn = next(v for k, v in out if k == "turn_end")
        assert turn["status"] == "interrupted" and turn["answer"] == "He works at"
        # the next question starts a fresh turn
        assert [v for k, v in out if k == "user_words"][-1] == "Actually, his certs?"

    @pytest.mark.asyncio
    async def test_a_quiet_call_is_checked_in_on_then_ends(self, monkeypatch) -> None:
        # Spec 79: silence gets one "anything else?" before the call ends.
        monkeypatch.setattr(live_brain, "CONVO_CHECK_IN_S", 0.3)
        monkeypatch.setattr(live_brain, "CONVO_AFTER_CHECK_IN_S", 0.4)
        convo, out = await _run_convo_keep([], seconds=1.4)
        sent = convo._session.client_content
        assert len(sent) == 1 and "gone quiet" in sent[0][0].parts[0].text
        assert out[-1] == ("end", "idle")

    @pytest.mark.asyncio
    async def test_speaking_after_the_check_in_keeps_the_call_open(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "CONVO_CHECK_IN_S", 0.3)
        monkeypatch.setattr(live_brain, "CONVO_AFTER_CHECK_IN_S", 0.6)
        convo, out = await _run_convo_keep([
            "pause", _msg(said="Anything else, or shall we wrap up?"), _msg(complete=True),
            _msg(heard="Yes, where does he work?"), _msg(said="At Deloitte."), _msg(complete=True),
        ], seconds=1.2)
        assert ("end", "idle") not in out
        assert [v["question"] for k, v in out if k == "turn_end"] == ["", "Yes, where does he work?"]


class TestEndingTheCall:
    """Spec 79: a goodbye ends the call. end_conversation is never answered
    (an answer made the model talk on, or read the result aloud); the
    goodbye said before it plays out, then the call ends."""

    @pytest.mark.asyncio
    async def test_goodbye_then_the_call_ends(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "END_TAIL_S", 0.2)
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="end_conversation", args={})])
        convo, out = await _run_convo_keep([
            _msg(heard="That's all, thanks. Bye!"),
            _msg(said="Thanks for stopping by, "), _msg(tool=call), _msg(complete=True),
            _msg(said="take care."),  # the transcript trails the audio
        ], seconds=1.0)
        assert out[-1] == ("end", "goodbye")
        turns = [v for k, v in out if k == "turn_end"]
        assert len(turns) == 1 and turns[0]["answer"] == "Thanks for stopping by, take care."
        assert turns[0]["tools"] == ["end_conversation"]
        assert not hasattr(convo._session, "tool_responses")  # never answered

    @pytest.mark.asyncio
    async def test_it_ends_even_without_a_turn_complete(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "END_MAX_S", 0.4)
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="end_conversation", args={})])
        out = await _run_convo([_msg(heard="Bye."), _msg(said="Goodbye!"), _msg(tool=call)], seconds=1.0)
        assert out[-1] == ("end", "goodbye")

    @pytest.mark.asyncio
    async def test_a_single_typed_turn_has_no_call_to_end(self) -> None:
        resp = await live_brain.ToolDispatcher("s").run(
            SimpleNamespace(id="t1", name="end_conversation", args={}))
        assert resp.response["status"] == "unavailable"

    @pytest.mark.asyncio
    async def test_a_real_tool_batched_with_end_conversation_is_still_answered(self, monkeypatch) -> None:
        """Spec 81: end_conversation used to make the whole message a no-op,
        dropping any other tool call batched alongside it. Only
        end_conversation itself should go unanswered."""
        monkeypatch.setattr(live_brain, "END_TAIL_S", 0.2)

        async def get_certifications():
            return [{"name": "AWS Certified AI Practitioner"}]
        monkeypatch.setattr(live_brain, "READ_TOOLS", [get_certifications])
        batch = SimpleNamespace(function_calls=[
            SimpleNamespace(id="t1", name="get_certifications", args={}),
            SimpleNamespace(id="t2", name="end_conversation", args={}),
        ])
        convo, out = await _run_convo_keep([
            _msg(heard="Thanks, bye!"),
            _msg(tool=batch), "pause",
            _msg(complete=True),   # closes the (silent) tool-call generation
            _msg(said="Goodbye!"), _msg(complete=True),  # the spoken goodbye
        ], seconds=1.0)
        assert out[-1] == ("end", "goodbye")
        assert convo._session.tool_responses is not None  # get_certifications WAS answered
        assert {c["name"] for c in convo.dispatcher.calls} == {"get_certifications", "end_conversation"}


class TestEndingWithoutTheCall:
    """Atlas fix plan, 2026-12-14: Gemini Live spoke the call ("Goodbye, and
    have a great day. call end_conversation()") instead of making it, so no
    tool call came and the call stayed open."""

    @pytest.mark.asyncio
    async def test_a_spoken_end_conversation_is_hidden_and_ends_the_call(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "END_TAIL_S", 0.2)
        _, out = await _run_convo_keep([
            _msg(heard="Thanks, that was useful."),
            _msg(said="Goodbye, and have a great day."), _msg(said=" call end"), _msg(said="_conversation()"),
            _msg(complete=True),
        ], seconds=1.0)
        assert out[-1] == ("end", "goodbye")
        words = "".join(v for k, v in out if k == "words")
        assert words == "Goodbye, and have a great day."
        turns = [v for k, v in out if k == "turn_end"]
        assert len(turns) == 1 and turns[0]["answer"] == "Goodbye, and have a great day."
        assert turns[0]["tools"] == ["end_conversation"]

    @pytest.mark.asyncio
    async def test_asked_to_close_and_a_goodbye_with_no_call_ends(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "END_TAIL_S", 0.2)
        _, out = await _run_convo_keep([
            _msg(heard="No, no, close the conversation."),
            _msg(said="Of course. Goodbye!"), _msg(complete=True),
        ], seconds=1.0)
        assert out[-1] == ("end", "goodbye")

    @pytest.mark.asyncio
    async def test_a_follow_up_question_keeps_the_call_open(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "END_TAIL_S", 0.2)
        _, out = await _run_convo_keep([
            _msg(heard="Thanks, what about his certifications?"),
            _msg(said="He holds several cloud certifications."), _msg(complete=True),
        ], seconds=1.0)
        assert not any(k == "end" for k, _ in out)
        assert [v["status"] for k, v in out if k == "turn_end"] == ["ok"]

    @pytest.mark.asyncio
    async def test_a_real_call_after_a_spoken_one_is_recorded_once(self, monkeypatch) -> None:
        monkeypatch.setattr(live_brain, "END_TAIL_S", 0.2)
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="end_conversation", args={})])
        convo, out = await _run_convo_keep([
            _msg(heard="Bye!"),
            _msg(said="Goodbye! call end_conversation()"), _msg(tool=call), _msg(complete=True),
        ], seconds=1.0)
        assert out[-1] == ("end", "goodbye")
        assert [c["name"] for c in convo.dispatcher.calls] == ["end_conversation"]


@pytest.mark.parametrize("heard", [
    "No, no, close the conversation", "End the call please.", "That's all, thanks. Bye!",
    "okay I'm done", "Goodbye", "can you close the conversation?",
])
def test_close_intent(heard) -> None:
    assert live_brain.wants_to_end(heard)


@pytest.mark.parametrize("heard", [
    "Thanks, tell me more", "Don't close it", "Thanks, what about his certifications?",
    "Before you go, send me his resume", "Maybe later", "How does the call end?",
    "Close the conversation gap between sales and engineering, how did he do that in his last role?",
    "",
])
def test_not_close_intent(heard) -> None:
    assert not live_brain.wants_to_end(heard)


# --- the route ------------------------------------------------------------------

ORIGIN = "https://gauravlahoti.dev"


class FakeConvo:
    instances: ClassVar[list[FakeConvo]] = []

    def __init__(self, dispatcher) -> None:
        self.dispatcher = dispatcher
        self.clock = SimpleNamespace(edge=1.0)
        self.audio: list[bytes] = []
        self.texts: list[str] = []
        self.history = None
        self.closed = False
        self.go = asyncio.Event()
        FakeConvo.instances.append(self)

    async def open(self) -> None:
        pass

    async def seed(self, history) -> None:
        self.history = history

    async def send_audio(self, pcm) -> None:
        self.audio.append(pcm)
        self.go.set()

    async def send_text(self, text) -> None:
        self.texts.append(text)
        self.go.set()

    async def mute(self) -> None:
        pass

    async def events(self):
        yield ("video", b"face")
        await self.go.wait()
        yield ("user_words", "Hi")
        yield ("state", "speaking")
        yield ("words", "Hello there.")
        yield ("turn_end", {"question": "Hi", "answer": "Hello there.", "tools": [], "calls": [],
                            "first_word_ms": 900, "spoken_seconds": 2.0, "status": "ok"})
        yield ("end", "idle")

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALLOW_ORIGINS", ORIGIN)
    monkeypatch.setenv("ATLAS_LIVE_CONVO", "1")
    FakeConvo.instances = []
    monkeypatch.setattr(live_brain, "LiveConversation", FakeConvo)
    monkeypatch.setattr(avatar_speak, "budget", avatar_speak.AvatarBudget(daily_seconds=600))
    monkeypatch.setattr(limiter, "check_and_record", lambda *a, **k: (True, None))
    logged = []

    async def fake_log(geo_task, payload):
        logged.append(payload)

    monkeypatch.setattr(api, "_log_turn", fake_log)
    app = FastAPI()
    api.register_routes(app)
    c = TestClient(app)
    c.logged = logged
    return c


def _start(sid="convo-sess-1"):
    return {"start": {"sessionId": sid}}


def test_route_is_off_unless_switched_on(client, monkeypatch) -> None:
    monkeypatch.setenv("ATLAS_LIVE_CONVO", "0")
    with pytest.raises(WebSocketDisconnect) as err:
        with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
            ws.receive_json()
    assert err.value.code == 1008


def test_other_origins_are_refused(client) -> None:
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/agent-live", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_a_conversation_streams_the_face_the_words_and_the_turn(client) -> None:
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json(_start())
        assert ws.receive_json() == {"state": "listening"}
        assert ws.receive_bytes() == b"face"
        ws.send_bytes(b"\x00\x01" * 640)  # 80 ms of mic audio
        got = [ws.receive_json() for _ in range(5)]
    assert got[0] == {"userWords": "Hi"}
    assert got[1] == {"state": "speaking"}
    assert got[2]["words"]["text"] == "Hello there."
    assert got[3]["turnEnd"]["answer"] == "Hello there."
    assert got[4]["end"]["capped"] is False
    convo = FakeConvo.instances[0]
    assert convo.audio == [b"\x00\x01" * 640] and convo.closed
    assert client.logged[0]["question"] == "Hi" and client.logged[0]["model"] == avatar_speak.AVATAR_MODEL


def test_oversized_audio_frames_are_dropped(client) -> None:
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json(_start("convo-sess-2"))
        ws.receive_json()
        ws.receive_bytes()
        ws.send_bytes(bytes(10_000))  # far more than 100 ms
        ws.send_json({"text": "Hi"})
        ws.receive_json()
    assert FakeConvo.instances[0].audio == []
    assert FakeConvo.instances[0].texts == ["Hi"]


def test_the_turn_joins_the_shared_chat(client) -> None:
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json(_start("convo-sess-3"))
        ws.receive_json()
        ws.receive_bytes()
        ws.send_json({"text": "Hi"})
        for _ in range(5):
            ws.receive_json()

    async def history():
        return await api._chat_history("convo-sess-3")

    turns = asyncio.run(history())
    assert [(c.role, c.parts[0].text) for c in turns] == [("user", "Hi"), ("model", "Hello there.")]


def test_a_malformed_start_is_answered_and_closed(client) -> None:
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json({"hello": 1})
        assert ws.receive_json() == {"end": {"reason": "bad request", "capped": False}}


def _limiter_spent(monkeypatch, spent: str) -> list[str]:
    """Every bucket open except `spent`; returns the buckets charged."""
    charged: list[str] = []

    def check(session_id, ip_hash, bucket="chat"):
        charged.append(bucket)
        return (bucket != spent, None)

    monkeypatch.setattr(limiter, "check_and_record", check)
    return charged


def test_a_spent_chat_budget_doesnt_stop_a_conversation(client, monkeypatch) -> None:
    # Spec 72: a conversation spends only the avatar's budget, so the 10
    # chat questions stay for Voice mode and never gate the avatar.
    charged = _limiter_spent(monkeypatch, "chat")
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json(_start("convo-sess-5"))
        assert ws.receive_json() == {"state": "listening"}
    assert "chat" not in charged and "avatar" in charged


def test_a_spent_avatar_budget_refuses_with_its_kind(client, monkeypatch) -> None:
    _limiter_spent(monkeypatch, "avatar")
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json(_start("convo-sess-6"))
        end = ws.receive_json()["end"]
    assert end == {"reason": api.AVATAR_VISITOR_CAP_REPLY, "capped": True, "kind": "avatar"}
    assert FakeConvo.instances == []


def test_a_spent_site_budget_refuses_as_site(client, monkeypatch) -> None:
    monkeypatch.setattr(avatar_speak, "budget", avatar_speak.AvatarBudget(daily_seconds=0))
    with client.websocket_connect("/api/agent-live", headers={"origin": ORIGIN}) as ws:
        ws.send_json(_start("convo-sess-7"))
        end = ws.receive_json()["end"]
    assert end["kind"] == "site" and end["capped"] is True


class TestFillerBeforeTools:
    @pytest.mark.asyncio
    async def test_filler_and_answer_after_a_tool_are_one_reply(self, monkeypatch) -> None:
        async def get_work_history(role_filter=None):
            return [{"company": "EY"}]
        monkeypatch.setattr(live_brain, "READ_TOOLS", [get_work_history])
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="get_work_history", args={})])
        out = await _run_convo([
            _msg(heard="Tell me about EY."),
            _msg(said="Let me look into that."), _msg(tool=call), _msg(complete=True),
            "pause",
            _msg(said="He was a Consultant at EY."), _msg(complete=True),
        ], seconds=1.5)
        turns = [v for k, v in out if k == "turn_end"]
        assert len(turns) == 1
        assert turns[0]["answer"] == "Let me look into that. He was a Consultant at EY."
        assert turns[0]["question"] == "Tell me about EY."


    # Spec 75: the order the Live server really sends. Every generation that
    # ends in a tool call closes with its own turn_complete, and a filler's
    # transcript trails its audio, so it often lands after the tool has
    # already answered. That used to end the reply at the filler.
    @pytest.mark.asyncio
    async def test_a_late_filler_transcript_does_not_split_the_reply(self, monkeypatch) -> None:
        async def get_certifications():
            return [{"name": "AWS Certified AI Practitioner"}]
        monkeypatch.setattr(live_brain, "READ_TOOLS", [get_certifications])
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="get_certifications", args={})])
        out = await _run_convo([
            _msg(heard="What certifications does he hold?"),
            _msg(tool=call), "pause",
            _msg(said="Let me check his certifications for you."), _msg(complete=True),
            "pause",
            _msg(said="Gaurav holds "), _msg(said="several AI certifications."), _msg(complete=True),
        ], seconds=2.0)
        turns = [v for k, v in out if k == "turn_end"]
        assert len(turns) == 1
        assert turns[0]["question"] == "What certifications does he hold?"
        assert turns[0]["answer"] == "Let me check his certifications for you. Gaurav holds several AI certifications."

    @pytest.mark.asyncio
    async def test_a_tool_call_with_no_filler_is_one_reply(self, monkeypatch) -> None:
        async def get_work_history(role_filter=None):
            return [{"company": "Deloitte"}]
        monkeypatch.setattr(live_brain, "READ_TOOLS", [get_work_history])
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="get_work_history", args={})])
        out = await _run_convo([
            _msg(heard="Where does he work now?"),
            _msg(tool=call), _msg(complete=True), "pause",
            _msg(said="Gaurav works at Deloitte."), _msg(complete=True),
        ], seconds=1.5)
        turns = [v for k, v in out if k == "turn_end"]
        assert [t["answer"] for t in turns] == ["Gaurav works at Deloitte."]
        assert turns[0]["question"] == "Where does he work now?"

    @pytest.mark.asyncio
    async def test_two_rounds_of_tools_are_still_one_reply(self, monkeypatch) -> None:
        async def get_projects(domain=None):
            return [{"name": "fabric"}]
        async def get_live_agents(agent_name=None):
            return [{"name": "ErrorLens"}]
        monkeypatch.setattr(live_brain, "READ_TOOLS", [get_projects, get_live_agents])
        first = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="get_projects", args={})])
        second = SimpleNamespace(function_calls=[SimpleNamespace(id="t2", name="get_live_agents", args={})])
        out = await _run_convo([
            _msg(heard="What has he shipped?"),
            _msg(said="One moment."), _msg(tool=first), _msg(complete=True), "pause",
            _msg(tool=second), _msg(complete=True), "pause",
            _msg(said="He shipped a fabric and ErrorLens."), _msg(complete=True),
            _msg(heard="Nice."),
        ], seconds=2.5)
        turns = [v for k, v in out if k == "turn_end"]
        assert len(turns) == 1
        assert turns[0]["answer"] == "One moment. He shipped a fabric and ErrorLens."


    @pytest.mark.asyncio
    async def test_showing_a_page_mid_answer_is_still_one_reply(self) -> None:
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="show_on_site", args={"target": "mcp-lab"})])
        out = await _run_convo([
            _msg(heard="Show me the MCP lab."),
            _msg(tool=call), _msg(complete=True), "pause",
            _msg(said="That's his MCP lab, open beside me."), _msg(complete=True),
        ], seconds=1.5)
        assert [v for k, v in out if k == "show"] == ["mcp-lab"]
        assert [v["answer"] for k, v in out if k == "turn_end"] == ["That's his MCP lab, open beside me."]


class TestInterruptDuringATool:
    """Spec 81: a tool call in flight when the visitor barges in used to have
    its "still owed" count wiped by the interrupt (_reset_turn cleared it).
    When that tool's own turn_complete arrived late, it either split the next
    real reply in two or was silently swallowed and ate a later, unrelated
    turn_complete instead — read as the avatar going quiet or replying late."""

    @pytest.mark.asyncio
    async def test_a_late_tool_completion_after_a_barge_in_does_not_split_the_next_reply(self) -> None:
        call = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="show_on_site", args={"target": "labs"})])
        out = await _run_convo([
            _msg(heard="Show me the labs."),
            _msg(tool=call), "pause",             # a tool call starts; its turn_complete is still owed
            _msg(interrupted=True),               # barge-in before the tool answers
            _msg(heard="Actually, where does he work?"),
            _msg(said="He works at Deloitte."),
            "pause",
            _msg(complete=True),                  # the stale tool call's own turn_complete, arriving late
            _msg(said=" Full time."),
            _msg(complete=True),                  # the real end of THIS reply
        ], seconds=1.5)
        turns = [v for k, v in out if k == "turn_end"]
        assert [t["status"] for t in turns] == ["interrupted", "ok"]
        assert turns[1]["question"] == "Actually, where does he work?"
        assert turns[1]["answer"] == "He works at Deloitte. Full time."

    @pytest.mark.asyncio
    async def test_two_tools_interrupted_between_them_both_get_skipped(self) -> None:
        """Two tool calls can end up "still owed" at once: one from before the
        barge-in (never closed), one from the new question after it. Both
        turn_completes must be swallowed before the real reply ends."""
        first = SimpleNamespace(function_calls=[SimpleNamespace(id="t1", name="get_projects", args={})])
        second = SimpleNamespace(function_calls=[SimpleNamespace(id="t2", name="get_live_agents", args={})])
        out = await _run_convo([
            _msg(heard="What has he shipped?"),
            _msg(tool=first), "pause",
            _msg(interrupted=True),
            _msg(heard="Never mind, his certifications?"),
            _msg(tool=second), "pause",
            _msg(said="He holds several."), "pause",
            _msg(complete=True),   # first (stale) tool's completion
            _msg(complete=True),   # second tool's completion
            _msg(said=" certifications."),
            _msg(complete=True),   # the real end of this reply
        ], seconds=2.5)
        turns = [v for k, v in out if k == "turn_end"]
        assert [t["status"] for t in turns] == ["interrupted", "ok"]
        assert turns[1]["question"] == "Never mind, his certifications?"
        assert turns[1]["answer"] == "He holds several. certifications."


class TestToolCallsStayServerSide:
    """Spec 74: the avatar just answers. Which tools it used, and with what,
    never reaches the page."""

    @pytest.mark.asyncio
    async def test_a_tool_call_sends_nothing_about_the_tool(self) -> None:
        call = SimpleNamespace(function_calls=[
            SimpleNamespace(id="t1", name="send_resume", args={"email": "visitor@example.com"}),
        ])
        out = await _run_convo([_msg(heard="Send me the resume."), _msg(tool=call)], seconds=0.3)
        assert all(k != "tool" for k, _ in out)
        assert "send_resume" not in repr(out)
        assert "visitor@example.com" not in repr(out)
