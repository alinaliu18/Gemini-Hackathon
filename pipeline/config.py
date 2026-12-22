"""Tunable thresholds and weights. Initial values are assumptions: calibrate them against human-rated samples (eval/)."""
import json

import fastjsonschema

MODEL_ID = "gemini-2.5-flash"
MAX_TEMPERATURE = 0.3  # every model call, the live interviewer included, stays at or below this (tests/test_temperature.py)
FALLBACK_MODELS = ["gemini-flash-latest", "gemini-3.5-flash-lite"]  # tried in order when a model is overloaded (503) or retired (404)
# Thinking tokens cost seconds. Transcription needs none; the feedback JSON needs only a little. Applies to gemini-2.5 models;
# the fallback models decide for themselves.
THINKING_BUDGET = {"transcribe": 0, "interpret": 0, "followup": 0}


def thinking(model, stage):
    """None in THINKING_BUDGET means the model's own default, which is how the split timing test (eval/split_timing.py)
    measures the report with thinking left on."""
    budget = THINKING_BUDGET[stage]
    return {"thinking_config": {"thinking_budget": budget}} if budget is not None and model.startswith("gemini-2.5") else {}


class BadReply(ValueError):
    """The model answered, but not with usable JSON. backend.with_client retries it on the next key, then the next model."""


def reply_json(resp, validate):
    """The JSON in a model reply. A reply the model did not finish, or that does not parse, raises BadReply saying why,
    never what it said (it quotes the candidate)."""
    cands = getattr(resp, "candidates", None) or []
    why = getattr(getattr(cands[0], "finish_reason", None), "name", None) if cands else None
    if getattr(getattr(resp, "prompt_feedback", None), "block_reason", None):
        raise ValueError("prompt blocked")
    if why not in (None, "STOP", "MAX_TOKENS", "MALFORMED_FUNCTION_CALL", "OTHER"):
        raise ValueError(f"reply stopped ({why})")
    text = resp.text or ""
    if why not in (None, "STOP"):
        raise BadReply(f"reply stopped early ({why}) after {len(text)} characters")
    try:
        body = text.strip()
        if body.startswith("```") and body.endswith("```"):
            body = body[3:-3].removeprefix("json")
        return validate(json.loads(body))
    except (ValueError, fastjsonschema.JsonSchemaException):
        raise BadReply(f"invalid JSON or schema, {len(text)} characters") from None


LIVE_MODEL = "gemini-3.8-live"  # realtime voice interviewer (Live API)
LIVE_SILENCE_MS = 2500     # silence before the interviewer treats an answer as finished; raise if it cuts people off while thinking

# Audio
MIN_PAUSE_S = 1.5          # silence at least this long counts as a pause
LONG_PAUSE_S = 3.0         # pauses at least this long are surfaced as feedback
SILENCE_DB = -35.0         # ffmpeg silencedetect threshold
SNR_THRESHOLD_DB = 15.0    # below this the recording is "noisy": clarity is not scored

# Speaking rate bands (words per minute) per track: (too_slow_below, too_fast_above)
WPM_BANDS = {
    "Academic": (110, 160),
    "Career": (120, 170),
    "Social": (120, 180),
    "default": (120, 170),
}

# Video (browser MediaPipe signals)
LOOK_AWAY_MIN_S = 2.0

# Overall score = weighted mean of the dimensions that could be scored (null ones are skipped).
TRACK_WEIGHTS = {
    "Career":   {"content": .30, "structure": .20, "clarity": .15, "pacing": .10, "filler_words": .05, "eye_contact": .10, "presence": .10},
    "Academic": {"content": .30, "structure": .25, "clarity": .20, "pacing": .10, "filler_words": .05, "eye_contact": .05, "presence": .05},
    "Social":   {"content": .15, "structure": .10, "clarity": .15, "pacing": .15, "filler_words": .10, "eye_contact": .20, "presence": .15},
}

TRACK_FOCUS = {
    "Academic": "Focus on clarity of research explanation, logical structure, enthusiasm for the field.",
    "Social": "Focus on friendliness, conversational flow, ability to connect.",
    "Career": "Focus on professionalism, relevant experience, problem-solving.",
}

# Follow-up decisions in the live interview (pipeline/followup.py). The interviewer waits for the decision before it speaks,
# so the timeout is also the longest extra pause a candidate can hear. Past it, the old rule applies: one follow-up per question.
FOLLOWUP_TIMEOUT_S = 2.0
MAX_FOLLOWUPS = 2
