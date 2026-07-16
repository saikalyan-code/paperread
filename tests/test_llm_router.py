from paperread.config import settings
from paperread.llm.router import get_model_for_task


def test_light_tasks_use_light_model():
    assert get_model_for_task("intro_summary") == settings.llm_light_model


def test_heavy_tasks_use_heavy_model():
    assert get_model_for_task("lit_review") == settings.llm_heavy_model
