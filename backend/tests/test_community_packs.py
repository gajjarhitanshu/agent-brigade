import pytest
import yaml

from app.config import ROOT
from app.llm.config import load_models_config
from app.packs.loader import PackError, load_all, load_pack, pack_files

ENV = {"LOCAL_CHAT_MODEL": "ollama_chat/q", "LOCAL_EMBED_MODEL": "e"}
MODELS = load_models_config(env=ENV)
PACKS = ROOT / "packs"


def test_shipped_packs_are_found_and_the_template_is_not():
    names = {p.name for p in pack_files(PACKS)}
    assert {"demo_research.yaml", "contract_qa.yaml"} <= names and "_template.yaml" not in names
    assert set(load_all(MODELS)) >= {"demo_research", "contract_qa"}


def test_the_community_template_is_itself_a_valid_pack_so_it_cannot_rot():
    p = load_pack(PACKS / "community" / "_template.yaml", models=MODELS)
    assert p.id == "my_pack" and p.require_citations and all(r.token_budget > 0 for r in p.roles)


def test_a_pack_dropped_into_community_appears_and_duplicates_are_refused(tmp_path):
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "answer.md").write_text("{{ answer }}")
    (tmp_path / "community").mkdir()
    base = yaml.safe_load((PACKS / "demo_research.yaml").read_text())
    (tmp_path / "demo_research.yaml").write_text(yaml.safe_dump(base))
    (tmp_path / "community" / "mine.yaml").write_text(yaml.safe_dump({**base, "id": "mine", "name": "Mine"}))
    packs = load_all(MODELS, tmp_path, templates_dir=tmp_path / "templates")
    assert set(packs) == {"demo_research", "mine"}
    (tmp_path / "community" / "copy.yaml").write_text(yaml.safe_dump(base))          # same id as another file
    with pytest.raises(PackError, match="already used"):
        load_all(MODELS, tmp_path, templates_dir=tmp_path / "templates")
