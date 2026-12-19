"""Every model call stays at or below config.MAX_TEMPERATURE (0.3). Run: ./.venv/bin/python tests/test_temperature.py"""
import re, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import config, live

assert config.MAX_TEMPERATURE <= 0.3
found = []
for path in [ROOT / "backend.py", *sorted((ROOT / "pipeline").glob("*.py")), *sorted((ROOT / "eval").glob("*.py"))]:
    for m in re.finditer(r"""["']temperature["']\s*:\s*([0-9.]+)""", path.read_text()):
        found.append((path.name, float(m.group(1))))
assert found, "no temperature settings found: the pattern is out of date"
too_hot = [f for f in found if f[1] > config.MAX_TEMPERATURE]
assert not too_hot, f"temperature above {config.MAX_TEMPERATURE}: {too_hot}"
assert live.live_config("x")["temperature"] <= config.MAX_TEMPERATURE
print("ALL OK")
