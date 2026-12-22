"""Offline check of key/model fallback. Run: ./.venv/bin/python tests/test_fallback.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import backend
from pipeline import config, followup, interpret, transcribe
from google.genai.errors import APIError

backend.CLIENTS = ["key1", "key2"]
calls = []

def fake(client, model):
    calls.append((client, model))
    if model == config.MODEL_ID:
        raise APIError(503, {})      # main model overloaded -> next model, skip other keys
    if client == "key1":
        raise APIError(429, {})           # quota on key1 -> next key, same model
    return "ok"

assert backend.with_client(fake) == ("ok", config.FALLBACK_MODELS[0])
assert calls == [("key1", config.MODEL_ID), ("key1", config.FALLBACK_MODELS[0]), ("key2", config.FALLBACK_MODELS[0])]

try:
    backend.with_client(lambda c, m: (_ for _ in ()).throw(ValueError("bad request at offset 429")))
    raise AssertionError("other errors must not be swallowed")
except ValueError:
    pass
calls.clear()
def retired(client, model):
    calls.append(model)
    if model != config.FALLBACK_MODELS[-1]:
        raise APIError(404, {})
    return "ok"
assert backend.with_client(retired) == ("ok", config.FALLBACK_MODELS[-1]) and len(set(calls)) == 1 + len(config.FALLBACK_MODELS)

# A reply the model did not finish, or that does not parse, is tried again on the next key with the same model.
from types import SimpleNamespace as NS
reply = lambda text, why="STOP": NS(text=text, candidates=[NS(finish_reason=NS(name=why))])
valid = reply('{"missing": [], "ask":""}')
assert config.reply_json(valid, followup._validate_decision)["missing"] == []
assert config.reply_json(reply('[]'), transcribe._validate_segments) == []
for bad, check in [(reply('{"a": 1, "b"'), followup._validate_decision),
                   (reply('[]', "MAX_TOKENS"), transcribe._validate_segments),
                   (reply('{"dimensions":[1]}'), interpret._validate_feedback),
                   (reply('[{"start":"00:00"}]'), transcribe._validate_segments)]:
    try:
        config.reply_json(bad, check)
        raise AssertionError("a broken reply must raise BadReply")
    except config.BadReply as e:
        assert "characters" in str(e)
calls.clear()
def blocked(client, model):
    calls.append(client)
    return config.reply_json(reply(None, "SAFETY"), followup._validate_decision)
try:
    backend.with_client(blocked)
    raise AssertionError("blocked replies must not be retried")
except ValueError:
    assert calls == ["key1"]
calls.clear()
def broken_once(client, model):
    calls.append((client, model))
    if client == "key1":
        raise config.BadReply("reply is not valid JSON")
    return "ok"
import logging
seen = []
class Keep(logging.Handler):
    def emit(self, record): seen.append(record.getMessage())
backend.MODEL_LOG.addHandler(Keep())
assert backend.with_client(broken_once) == ("ok", config.MODEL_ID)
assert calls == [("key1", config.MODEL_ID), ("key2", config.MODEL_ID)]
assert "key 1: bad reply" in seen[0] and "key 2: answered" in seen[1], seen

def overloaded(client, model):
    if model == config.MODEL_ID:
        raise APIError(503, {"message": "private text"})
    return "ok"
assert backend.with_client(overloaded)[0] == "ok"
assert "overloaded" in seen[-2] and "private text" not in str(seen)

# A 10s attempt and a 5s retry must not appear as one 15s attempt.
from unittest.mock import patch
from eval import split_timing
def report(call, *args, **kwargs):
    call(overloaded)
    return {"answers": []}
with patch.object(split_timing, "build_session", return_value=("unused", [])), \
     patch("pipeline.audio_metrics.analyze_audio", return_value={}), \
     patch("pipeline.session.session_report", report), patch.object(split_timing, "time") as clock:
    clock.monotonic.side_effect = [0, 10, 10, 15]
    clock.time.side_effect = [0, 15]
    row = split_timing.run_once("all")
assert row["slowest_call_s"] == 10 and row["total_s"] == 15
assert "overloaded" in row["fallbacks"] and "private text" not in row["fallbacks"]

print("ALL OK")
