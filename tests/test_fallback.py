"""Offline check of key/model fallback. Run: ./.venv/bin/python tests/test_fallback.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import backend
from pipeline import config

backend.CLIENTS = ["key1", "key2"]
calls = []

def fake(client, model):
    calls.append((client, model))
    if model == config.MODEL_ID:
        raise RuntimeError("503 UNAVAILABLE high demand")      # main model overloaded -> next model, skip other keys
    if client == "key1":
        raise RuntimeError("429 RESOURCE_EXHAUSTED")           # quota on key1 -> next key, same model
    return "ok"

assert backend.with_client(fake) == ("ok", config.FALLBACK_MODELS[0])
assert calls == [("key1", config.MODEL_ID), ("key1", config.FALLBACK_MODELS[0]), ("key2", config.FALLBACK_MODELS[0])]

try:
    backend.with_client(lambda c, m: (_ for _ in ()).throw(ValueError("bad request")))
    raise AssertionError("other errors must not be swallowed")
except ValueError:
    pass
calls.clear()
def retired(client, model):
    calls.append(model)
    if model != config.FALLBACK_MODELS[-1]:
        raise RuntimeError("404 NOT_FOUND model is no longer available")
    return "ok"
assert backend.with_client(retired) == ("ok", config.FALLBACK_MODELS[-1]) and len(set(calls)) == 1 + len(config.FALLBACK_MODELS)

# A reply the model did not finish, or that does not parse, is tried again on the next key with the same model.
from types import SimpleNamespace as NS
reply = lambda text, why="STOP": NS(text=text, candidates=[NS(finish_reason=NS(name=why))])
assert config.reply_json(reply('{"a": 1}')) == {"a": 1}
for bad in (reply('{"a": 1, "b"'), reply('{"a": 1}', "MAX_TOKENS"), reply(None, "SAFETY")):
    try:
        config.reply_json(bad)
        raise AssertionError("a broken reply must raise BadReply")
    except config.BadReply as e:
        assert "characters" in str(e)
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

print("ALL OK")
