"""Generate a standalone guardrail from a validated local config."""

from pathlib import Path

from runtime.governor import validate


def generate(config, output):
    validate(config)
    template = Path(__file__).resolve().parents[1] / "runtime" / "governor.py"
    token = "CONFIG = None  # Replaced by the generator in application-specific modules."
    source = template.read_text(encoding="utf-8").replace(token, "CONFIG = " + repr(config), 1)
    compile(source, "<generated governor>", "exec")
    with Path(output).open("x", encoding="utf-8") as target:
        target.write(source)
