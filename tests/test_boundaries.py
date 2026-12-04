"""Each subsystem can be built and run without the others' dependencies."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")
MODEL_STACK = ["torch", "sentence_transformers", "chromadb"]


@pytest.mark.parametrize("module, forbidden", [
    ("melodai.ingest", MODEL_STACK + ["numpy", "fastapi", "httpx", "groq", "dotenv"]),
    ("melodai.services.retrieval_api", ["httpx", "groq", "dotenv", "melodai.ranking"]),
    ("melodai.services.ranking_api", MODEL_STACK + ["groq"]),
    ("melodai.services.web", MODEL_STACK + ["groq"]),
])
def test_importing_a_service_does_not_load_what_it_does_not_need(module, forbidden):
    code = f"import sys, {module}; print([m for m in {forbidden!r} if m in sys.modules])"
    env = {**os.environ, "PYTHONPATH": SRC}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"
