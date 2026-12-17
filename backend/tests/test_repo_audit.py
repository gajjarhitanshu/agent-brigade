import shutil
import subprocess

import pytest

from app.config import ROOT
from app.repo_audit import audit_repo, scan_text

# built from pieces so this file does not itself contain a secret-looking literal
FAKE_GOOGLE = "AI" + "za" + "SyD" + "x" * 33
FAKE_GH = "gh" + "p_" + "a" * 36
FAKE_PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
FAKE_HASH = "OWNER_PASSWORD_HASH=" + "scrypt:32768:8:1:" + "ab" * 16 + ":" + "cd" * 32


def kinds(text):
    return {(f.level, f.what.split(" (")[0]) for f in scan_text(text, "x")}


@pytest.mark.parametrize("text,what", [
    (f"key = {FAKE_GOOGLE}", "Google API key pattern"),
    (f"token {FAKE_GH}", "GitHub token pattern"),
    (FAKE_PEM, "private key block pattern"),
    (FAKE_HASH, "owner password hash pattern"),
    ("SESSION_SECRET=" + "q" * 40, "session secret pattern"),
    ("see /Users/jane/Documents/project/file.txt", "a personal home-directory path"),
    ("contact jane.doe@gmail.com", "an email address"),
])
def test_real_looking_secrets_and_personal_data_are_failures(text, what):
    assert ("FAIL", what) in kinds(text)


@pytest.mark.parametrize("text", [
    "GEMINI_API_KEY=", "OWNER_PASSWORD_HASH=", "SESSION_SECRET=", "-----BEGIN:nextjs-agent-rules-----",
    "Co-Authored-By: Claude <noreply@anthropic.com>", "use you@example.com", "cd /home/runner/work/repo", "/Users/you/code",
    "security@example.org", "the value after OWNER_PASSWORD_HASH= is scrypt-based",
])
def test_placeholders_and_documentation_are_not_findings(text):
    assert not [f for f in scan_text(text, "x") if f.level == "FAIL"], text


def test_a_machine_name_email_is_a_warning_not_a_failure():
    got = kinds("by apple@Someones-MacBook-Pro.local")
    assert ("WARN", "a machine-name email") in got and not any(level == "FAIL" for level, _ in got)


@pytest.mark.skipif(shutil.which("git") is None or subprocess.run(["git", "rev-parse"], check=False, cwd=ROOT, capture_output=True).returncode != 0,
                    reason="needs a git checkout")
def test_this_repository_has_no_secrets_or_personal_data_in_files_or_history():
    fails = [f for f in audit_repo(ROOT) if f.level == "FAIL"]
    assert fails == [], "\n".join(f"{f.what} [{f.where}]" for f in fails)
