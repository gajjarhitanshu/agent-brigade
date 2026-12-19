"""Pre-publication audit: secrets and personal data, in the current files AND in the whole git history.
FAIL findings block a release. WARN findings are things the owner should decide about (e.g. identity in commit metadata)."""
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

SECRET_PATTERNS = {
    "Google API key": r"AIza[0-9A-Za-z_\-]{30,}",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    "OpenAI-style key": r"\bsk-[A-Za-z0-9]{32,}",
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "Slack token": r"\bxox[baprs]-[A-Za-z0-9-]{20,}",
    "private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "owner password hash": r"OWNER_PASSWORD_HASH\s*=\s*scrypt:\d+:\d+:\d+:[0-9a-f]{16,}",
    "session secret": r"SESSION_SECRET\s*=\s*[A-Za-z0-9_\-]{24,}",
    "Langfuse secret": r"LANGFUSE_SECRET_KEY\s*=\s*(?:sk-lf-)?[A-Za-z0-9\-]{16,}",
}
HOME_PATH = re.compile(r"(?:/Users|/home)/(?!runner\b|user\b|you\b|name\b|me\b|example\b)[A-Za-z][\w.\-]*/")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
EMAIL_OK = re.compile(r"noreply|no-reply|@example\.|@users\.noreply\.github\.com|@anthropic\.com$|@localhost", re.IGNORECASE)
# the audit and its tests must contain example secrets, paths and emails to prove they are detected
SELF_EXEMPT = re.compile(r"(^|/)(test_repo_audit|repo_audit)\.py$")
SKIP_FILES = re.compile(r"(^|/)(pnpm-lock\.yaml|uv\.lock|THIRD_PARTY_LICENSES\.md|LICENSE|.*\.(pdf|jpg|png|ico|svg|woff2?))$")
MACHINE_EMAIL = re.compile(r"\.(?:local|lan|home|localdomain)$", re.IGNORECASE)
DOC_EMAILS_OK = re.compile(r"^(?:security|conduct|maintainers)@")


@dataclass(frozen=True)
class Finding:
    level: str        # FAIL | WARN
    what: str
    where: str


def scan_text(text: str, where: str) -> list[Finding]:
    out = []
    for name, pat in SECRET_PATTERNS.items():
        if re.search(pat, text):
            out.append(Finding("FAIL", f"{name} pattern", where))
    if HOME_PATH.search(text):
        out.append(Finding("FAIL", "a personal home-directory path", where))
    for m in EMAIL.findall(text):
        if EMAIL_OK.search(m) or DOC_EMAILS_OK.match(m):
            continue
        masked = f"{m.split('@')[0][:2]}…@{m.split('@')[1]}"
        if MACHINE_EMAIL.search(m):
            out.append(Finding("WARN", f"a machine-name email ({masked}) exposes your computer's name", where))
        else:
            out.append(Finding("FAIL", f"an email address ({masked})", where))
    return out


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


def audit_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    tracked = [f for f in _git(root, "ls-files").splitlines() if f]
    for f in tracked:
        if re.search(r"(^|/)\.env($|\.(?!example))", f):
            findings.append(Finding("FAIL", "an environment file is tracked", f))
        if SKIP_FILES.search(f) or SELF_EXEMPT.search(f):
            continue
        try:
            raw = (root / f).read_bytes()
        except (OSError, IsADirectoryError):
            continue
        if b"\0" in raw:        # binary (GIF, MP4, fonts...): random bytes can look like an email address, so do not read them as text
            continue
        findings += scan_text(raw.decode("utf-8", errors="ignore"), f"file {f}")
    # the whole history: every added line of every commit
    log = _git(root, "log", "--all", "-p", "--no-color", "--format=commit %h", "-U0")
    sha, current, seen = "?", "", set()
    for line in log.splitlines():
        if line.startswith("commit "):
            sha = line.split()[1]
        elif line.startswith("diff --git "):
            current = line.rsplit(" b/", 1)[-1]
        elif line.startswith("+") and not line.startswith("+++") and not SELF_EXEMPT.search(current):
            for f in scan_text(line[1:], f"history, commit {sha}"):
                key = (f.what, f.where)
                if key not in seen:
                    seen.add(key)
                    findings.append(f)
    # commit metadata (identity that becomes public with the repo)
    idents = {i for i in _git(root, "log", "--all", "--format=%an <%ae>%n%cn <%ce>").splitlines() if i}
    for ident in sorted(idents):
        email = re.search(r"<(.*)>", ident)
        addr = email.group(1) if email else ""
        if MACHINE_EMAIL.search(addr):
            findings.append(Finding("WARN", f"commit author '{ident}' exposes a machine name (rewrite to a GitHub no-reply address before publishing?)", "git history"))
        elif addr and not EMAIL_OK.search(addr):
            findings.append(Finding("WARN", f"commit author '{ident}' is a real email address", "git history"))
    return findings
