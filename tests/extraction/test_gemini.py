from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors

from image_to_cash.errors import StepFailed
from image_to_cash.extraction.gemini import MODELS, PROMPT, read_image
from image_to_cash.extraction.raw import RawOrder

SAMPLE = Path(__file__).parents[2] / "samples" / "sample_order.png"
RECORDED = (Path(__file__).parents[1] / "fixtures" / "sample_raw.json").read_text(encoding="utf-8")


class FakeGemini:
    """Stands in for genai.Client: returns a fixed answer or raises a fixed error."""

    def __init__(self, *answers):
        self.answers = list(answers)  # one per call; the last one repeats
        self.calls = []
        self.models = self

    def generate_content(self, **request):
        self.calls.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=answer, candidates=[], prompt_feedback=None)


def test_answer_is_parsed_into_a_raw_order(raw, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    gemini = FakeGemini(RECORDED)

    assert read_image(SAMPLE, gemini) == raw
    request = gemini.calls[0]
    assert request["model"] == MODELS[0]
    assert request["config"].system_instruction == PROMPT
    assert request["config"].temperature is None
    assert request["config"].response_json_schema == RawOrder.model_json_schema()


UNAVAILABLE = errors.ServerError(503, {"error": {"message": "high demand"}})


def test_an_overloaded_model_hands_over_to_the_next(raw, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    gemini = FakeGemini(UNAVAILABLE, RECORDED)

    assert read_image(SAMPLE, gemini) == raw
    assert [call["model"] for call in gemini.calls] == list(MODELS)


def test_every_model_overloaded_fails_the_step(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    gemini = FakeGemini(UNAVAILABLE)

    with pytest.raises(StepFailed, match="Gemini failed"):
        read_image(SAMPLE, gemini)
    assert len(gemini.calls) == len(MODELS)


def test_a_wrong_key_is_not_tried_on_another_model(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    gemini = FakeGemini(errors.ClientError(400, {"error": {"message": "API key not valid"}}))

    with pytest.raises(StepFailed, match="API key not valid"):
        read_image(SAMPLE, gemini)
    assert len(gemini.calls) == 1


def test_dropped_connection_fails_the_step():
    with pytest.raises(StepFailed, match="Gemini failed: ConnectError"):
        read_image(SAMPLE, FakeGemini(httpx2.ConnectError("refused")))


def test_empty_answer_fails_the_step():
    with pytest.raises(StepFailed, match="Gemini gave no answer"):
        read_image(SAMPLE, FakeGemini(None))


def test_answer_outside_the_schema_fails_the_step():
    with pytest.raises(StepFailed, match="does not fit the schema"):
        read_image(SAMPLE, FakeGemini('{"reference": "WEB-1"}'))


def test_missing_api_key_fails_before_any_call(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(StepFailed, match="GEMINI_API_KEY is not set"):
        read_image(SAMPLE)


def test_file_that_is_not_an_image_fails(tmp_path):
    with pytest.raises(StepFailed, match="not a PNG, JPEG or WebP image"):
        read_image(tmp_path / "order.pdf", FakeGemini(RECORDED))
