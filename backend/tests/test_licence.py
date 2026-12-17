import json
import re

from app.config import ROOT


def test_licence_file_is_the_complete_agpl_3_text():
    text = (ROOT / "LICENSE").read_text()
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in text and "Version 3, 19 November 2007" in text
    assert "END OF TERMS AND CONDITIONS" in text and "13. Remote Network Interaction" in text
    assert len(text) > 30_000                                   # the whole text, not a stub


def test_both_packages_declare_the_same_licence():
    assert 'license = "AGPL-3.0-only"' in (ROOT / "backend" / "pyproject.toml").read_text()
    assert json.loads((ROOT / "web" / "package.json").read_text())["license"] == "AGPL-3.0-only"


def test_readme_states_the_licence_and_its_consequence():
    readme = (ROOT / "README.md").read_text()
    assert "GNU Affero General Public License v3.0" in readme and "offer them your source" in readme


def test_third_party_table_exists_and_names_the_agpl_dependency():
    t = (ROOT / "THIRD_PARTY_LICENSES.md").read_text()
    assert re.search(r"\| pymupdf \| 1\.\d+\.\d+ \|", t) and "UNKNOWN" not in t and "INCOMPATIBLE" not in t


def test_pymupdf_stays_on_the_1_x_line_without_the_unlicensed_extras():
    """PyMuPDF 2.x pulls in pymupdf4llm and pymupdf_layout, which carry no licence metadata."""
    assert re.search(r'"pymupdf>=1\.\d+,<2"', (ROOT / "backend" / "pyproject.toml").read_text())
    assert "pymupdf4llm" not in (ROOT / "backend" / "uv.lock").read_text()
