from types import SimpleNamespace

from app import models
from app.schemas import QuizDraft


class FakeModel:
    def __init__(self, name, text, finish_reason="stop"):
        self.name = name
        self.reply = SimpleNamespace(
            text=text, response_metadata={"finish_reason": finish_reason}
        )
        self.calls = 0

    def with_structured_output(self, *args, **kwargs):
        return self

    def invoke(self, messages):
        self.calls += 1
        return {"raw": self.reply}


def use_models(monkeypatch, main, other):
    monkeypatch.setattr(models, "get_chat_model", lambda: main)
    monkeypatch.setattr(models, "build_model", lambda *args: other)


def test_named_models_are_used_when_given(monkeypatch):
    main, other = FakeModel("main", '{"from": "main"}'), FakeModel("o", '{"from": "o"}')
    use_models(monkeypatch, main, other)

    assert models.structured_call(QuizDraft, [], "some/model") == {"from": "o"}
    assert models.structured_call(QuizDraft, []) == {"from": "main"}


def test_filtered_reply_falls_back_to_the_main_model(monkeypatch):
    main = FakeModel("main", '{"from": "main"}')
    other = FakeModel("o", '{"cut', "content_filter")
    use_models(monkeypatch, main, other)

    assert models.structured_call(QuizDraft, [], "some/model") == {"from": "main"}


def test_long_generations_get_time_and_never_restart(monkeypatch):
    built = []
    other = FakeModel("o", "{}")
    monkeypatch.setattr(models, "build_model", lambda *args: built.append(args) or other)

    models.structured_call(QuizDraft, [], "some/model")

    assert built == [("some/model", models.SPECIALIST_TIMEOUT_SECONDS, 0)]


def test_visual_and_quiz_models_have_separate_settings(monkeypatch):
    monkeypatch.delenv("OPENROUTER_VISUAL_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_QUIZ_MODEL", raising=False)
    assert models.visual_model_name() == models.DEFAULT_VISUAL_MODEL
    assert models.quiz_model_name() == models.DEFAULT_QUIZ_MODEL
    monkeypatch.setenv("OPENROUTER_VISUAL_MODEL", "fast/model")
    assert models.visual_model_name() == "fast/model"
    assert models.quiz_model_name() == models.DEFAULT_QUIZ_MODEL
