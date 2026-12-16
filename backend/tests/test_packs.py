
import pytest
import yaml

from app.config import ROOT
from app.llm.config import load_models_config
from app.packs.loader import PackError, load_all, load_pack

ENV = {"GEMINI_MODEL": "gemini/x", "LOCAL_CHAT_MODEL": "ollama_chat/q", "LOCAL_EMBED_MODEL": "emb"}
DEMO = ROOT / "packs" / "demo_research.yaml"


@pytest.fixture
def models():
    return load_models_config(env=ENV)


@pytest.fixture
def variant(tmp_path):
    """Write a modified copy of the demo pack and return its path."""
    def make(**changes):
        data = yaml.safe_load(DEMO.read_text())
        data.update(changes)
        p = tmp_path / "p.yaml"
        p.write_text(yaml.safe_dump(data))
        return p
    return make


def test_demo_pack_loads(models):
    pack = load_pack(DEMO, models=models)
    assert pack.id == "demo_research" and pack.max_waiters == 4
    assert [r.id for r in pack.roles] == ["reader", "researcher", "writer", "checker"]
    assert pack.role("researcher").tools == ["kb_search"]


def test_load_all(models):
    assert "demo_research" in load_all(models)


def test_unknown_tool_rejected(models, variant):
    data = yaml.safe_load(DEMO.read_text())
    data["roles"][0]["tools"] = ["rm_rf"]
    with pytest.raises(PackError, match="unknown tool 'rm_rf'"):
        load_pack(variant(roles=data["roles"]), models=models)


def test_unknown_model_role_rejected(models, variant):
    data = yaml.safe_load(DEMO.read_text())
    data["roles"][0]["model"] = "gpt-9"
    with pytest.raises(PackError, match="model role 'gpt-9'"):
        load_pack(variant(roles=data["roles"]), models=models)


def test_max_waiters_over_hard_cap(models, variant):
    with pytest.raises(PackError, match="hard cap"):
        load_pack(variant(max_waiters=8), models=models)


def test_duplicate_role_ids(models, variant):
    data = yaml.safe_load(DEMO.read_text())
    with pytest.raises(PackError, match="duplicate role ids"):
        load_pack(variant(roles=data["roles"] + [data["roles"][0]]), models=models)


def test_missing_field_message_is_readable(models, variant):
    data = yaml.safe_load(DEMO.read_text())
    del data["roles"][0]["token_budget"]
    with pytest.raises(PackError, match=r"roles\.0\.token_budget"):
        load_pack(variant(roles=data["roles"]), models=models)


def test_missing_template(models, variant):
    with pytest.raises(PackError, match="output_template"):
        load_pack(variant(output_template="nope.md"), models=models)


def test_bad_yaml(models, tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("id: [unclosed")
    with pytest.raises(PackError, match="not valid YAML"):
        load_pack(p, models=models)


def test_empty_checklist(models, variant):
    with pytest.raises(PackError, match="review_checklist"):
        load_pack(variant(review_checklist=[]), models=models)


def test_custom_tool_registry(models):
    with pytest.raises(PackError, match="unknown tool"):
        load_pack(DEMO, models=models, known_tools={"calculator"})
