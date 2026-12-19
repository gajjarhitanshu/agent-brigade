from pathlib import Path

import yaml
from pydantic import ValidationError

from app.config import ROOT
from app.llm.config import ModelsConfig
from app.packs.schema import Pack
from app.tools.registry import ALL_TOOL_NAMES as BUILTIN_TOOLS

PACKS_DIR = ROOT / "packs"


class PackError(Exception):
    """Pack file is invalid. Message is readable by a human."""


def validate_pack(pack: Pack, *, models: ModelsConfig, known_tools: set[str] = BUILTIN_TOOLS,
                  templates_dir: Path = PACKS_DIR / "templates") -> list[str]:
    problems = []
    for r in pack.roles:
        for t in r.tools:
            if t not in known_tools:
                problems.append(f"role '{r.id}': unknown tool '{t}'")
        if r.model not in models.roles:
            problems.append(f"role '{r.id}': model role '{r.model}' not in models.yaml")
    cap = models.limits.max_waiters_hard_cap
    if pack.max_waiters > cap:
        problems.append(f"max_waiters {pack.max_waiters} exceeds hard cap {cap}")
    if not (templates_dir / pack.output_template).is_file():
        problems.append(f"output_template '{pack.output_template}' not found in {templates_dir}")
    return problems


def load_pack(path: Path, *, models: ModelsConfig, known_tools: set[str] = BUILTIN_TOOLS,
              templates_dir: Path = PACKS_DIR / "templates") -> Pack:
    try:
        pack = Pack.model_validate(yaml.safe_load(Path(path).read_text()))
    except yaml.YAMLError as e:
        raise PackError(f"{Path(path).name}: not valid YAML: {e}") from e
    except ValidationError as e:
        msgs = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
        raise PackError(f"{Path(path).name}: {msgs}") from e
    problems = validate_pack(pack, models=models, known_tools=known_tools, templates_dir=templates_dir)
    if problems:
        raise PackError(f"{Path(path).name}: " + "; ".join(problems))
    return pack


def pack_files(packs_dir: Path = PACKS_DIR) -> list[Path]:
    """packs/*.yaml and packs/community/*.yaml. Files starting with "_" (templates) are ignored."""
    root = Path(packs_dir)
    found = sorted([*root.glob("*.yaml"), *(root / "community").glob("*.yaml")])
    return [p for p in found if not p.name.startswith("_")]


def load_all(models: ModelsConfig, packs_dir: Path = PACKS_DIR, **kw) -> dict[str, Pack]:
    packs: dict[str, Pack] = {}
    for path in pack_files(packs_dir):
        pack = load_pack(path, models=models, **kw)
        if pack.id in packs:
            raise PackError(f"{path.name}: pack id '{pack.id}' is already used by another pack file")
        packs[pack.id] = pack
    return packs
