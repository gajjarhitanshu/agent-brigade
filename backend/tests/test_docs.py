"""The documentation must not drift from the project: links resolve, commands exist, settings are real."""
import re
import stat

import pytest

from app.config import ROOT

MD_FILES = ["README.md", "SECURITY.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "docs/ARCHITECTURE.md"]


def read(p):
    return (ROOT / p).read_text()


@pytest.mark.parametrize("doc", MD_FILES)
def test_relative_links_point_at_files_that_exist(doc):
    base = (ROOT / doc).parent
    for target in re.findall(r"\]\(([^)#\s]+)\)", read(doc)):
        if re.match(r"[a-z]+://", target):
            continue
        assert (base / target).exists(), f"{doc} links to missing {target}"


def test_every_make_target_the_docs_mention_exists():
    targets = set(re.findall(r"^([a-z]+):", read("Makefile"), re.MULTILINE))
    mentioned = set()
    for doc in MD_FILES + [".github/PULL_REQUEST_TEMPLATE.md", ".github/ISSUE_TEMPLATE/bug_report.md"]:
        mentioned |= set(re.findall(r"`make ([a-z]+)", read(doc)))
        mentioned |= set(re.findall(r"^make ([a-z]+)", read(doc), re.MULTILINE))
    assert mentioned and mentioned <= targets, mentioned - targets


def test_every_script_the_docs_mention_exists_and_is_executable():
    for name in set(re.findall(r"scripts/([\w.]+\.(?:sh|py))", " ".join(read(d) for d in MD_FILES))):
        p = ROOT / "scripts" / name
        assert p.exists(), name
        if name.endswith(".sh") and not name.startswith("lib"):
            assert p.stat().st_mode & stat.S_IXUSR, f"{name} is not executable"


def test_every_setting_in_the_readme_table_is_in_env_example_and_read_by_the_code():
    example = read(".env.example")
    code = "\n".join(p.read_text() for p in (ROOT / "backend" / "app").rglob("*.py")) + read("scripts/lib.sh") + read("docker-compose.yml")
    table = re.split(r"^## .*Configuration", read("README.md"), flags=re.MULTILINE)[1]
    table = re.split(r"^## .*How it works", table, flags=re.MULTILINE)[0]
    for key in set(re.findall(r"`([A-Z][A-Z_]{3,})`", table)):
        reads = key.lower() in code.lower() or key in read("scripts/setup.sh")      # pydantic reads DATABASE_URL as `database_url`
        if key in ("ALLOW_CLOUD_TRACING", "OWNER_PASSWORD_HASH", "SESSION_SECRET"):
            assert reads, key       # opt-in, or written by `make password`: intentionally absent from the example
            continue
        assert re.search(rf"^#?\s*{key}=", example, re.MULTILINE), f"{key} documented but missing from .env.example"
        assert reads, f"{key} documented but nothing reads it"


def test_env_example_has_no_unused_active_setting():
    code = "\n".join(p.read_text() for p in (ROOT / "backend" / "app").rglob("*.py")) + "".join(
        read(f"scripts/{n}") for n in ("lib.sh", "setup.sh", "dev.sh", "check_setup.sh")) + read("docker-compose.yml")
    for key in re.findall(r"^([A-Z][A-Z_]+)=", read(".env.example"), re.MULTILINE):
        assert key.lower() in code.lower() or key.startswith("LANGFUSE"), f"{key} is an active setting in .env.example but nothing reads it"


def test_the_quick_start_commands_in_the_readme_are_real():
    readme = read("README.md")
    assert "./scripts/setup.sh" in readme and "make dev" in readme and (ROOT / "scripts" / "setup.sh").exists()


def test_community_files_exist():
    for p in ("LICENSE", "SECURITY.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", ".github/PULL_REQUEST_TEMPLATE.md",
              ".github/ISSUE_TEMPLATE/bug_report.md", ".github/ISSUE_TEMPLATE/feature_request.md", "docs/ARCHITECTURE.md"):
        assert (ROOT / p).exists(), p


def test_the_ci_workflow_only_runs_make_targets_that_exist_and_keeps_full_history():
    ci = read(".github/workflows/ci.yml")
    targets = set(re.findall(r"^([a-z]+):", read("Makefile"), re.MULTILINE))
    called = set(re.findall(r"run: make ([a-z]+)", ci))
    assert {"lint", "test", "licenses", "audit"} <= called <= targets
    assert "fetch-depth: 0" in ci                      # the audit needs the whole history
    assert "pgvector/pgvector" in ci                   # the tests need a real Postgres with pgvector


def test_lint_typechecks_from_a_clean_checkout_by_generating_next_types_first():
    """CI failed once because `tsc` ran before Next had generated its `LayoutProps` types (they live in the git-ignored .next folder)."""
    import json
    assert json.loads(read("web/package.json"))["scripts"]["typecheck"] == "next typegen && tsc --noEmit"
    assert "pnpm typecheck" in read("Makefile")


def test_the_readme_demo_gif_is_a_real_gif_of_a_sensible_size():
    gif = (ROOT / "docs" / "demo.gif").read_bytes()
    assert gif[:6] in (b"GIF87a", b"GIF89a") and 200_000 < len(gif) < 8_000_000      # GitHub renders large GIFs badly; keep it light
    assert "docs/demo.gif" in read("README.md")
