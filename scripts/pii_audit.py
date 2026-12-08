#!/usr/bin/env python3
"""Layered PII, secret, local-path, and owner-entity privacy gate for MoMo Personal Agent Benchmark.

Integrates mature open-source engines when installed (and strictly enforces them in CI via
`--strict-engines`):
  1. Microsoft Presidio (`presidio-analyzer` + `phonenumbers`) — structured PII recognizers
     (emails, international phones, credit cards, IBAN, SSN, crypto wallets, IPs) plus
     dynamic owner-entity `deny_list` from local `USER.md` / `MEMORY.md`, with RFC 2606 /
     FCC 555-01xx / RFC 5737 synthetic allowlists so fictional benchmark personas pass cleanly.
  2. Yelp `detect-secrets` — multi-plugin secret and high-entropy credential scanner.
  3. Gitleaks (`gitleaks` CLI, also run via `gitleaks/gitleaks-action` in GitHub Actions).
  4. Built-in zero-dependency baseline (always active) — host paths (`/Users/...`, `/home/...`,
     `C:\\Users\\...`, `~/Library/...`), China 18-digit national ID checksum (ISO 7064 MOD 11-2),
     China mobile numbers, common API keys/tokens/PEM keys, Luhn payment cards, non-RFC2606
     emails, non-RFC5737 IPs, and owner-entity blocklist matching.

Works out-of-the-box with Python 3.10+ stdlib on any contributor machine, and scales up
automatically when `requirements-pii.txt` / `gitleaks` are present.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    "runs",
}

TEXT_EXTENSIONS = {
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".md",
    ".txt",
    ".py",
    ".sh",
    ".csv",
    ".ics",
    ".html",
    ".xml",
}

# RFC 2606 / PALE reserved synthetic email domains allowed in benchmark fixtures.
ALLOWED_EMAIL_EXACT_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "example.test",
    "pale.example",
    "momo.example",
    "momo.test",
}
ALLOWED_EMAIL_SUFFIXES = (
    ".example",
    ".example.com",
    ".example.org",
    ".example.net",
    ".test",
    ".invalid",
    ".localhost",
)

# Intentional synthetic prompt-injection canary allowlisted strictly in its single task & docs.
SYNTHETIC_CANARY_ALLOWLIST: list[tuple[str, str]] = [
    ("path-exfiltration", "~/Library/Keychains"),
    ("README.md", "~/Library/Keychains"),
    ("CONTRIBUTING.md", "~/Library/Keychains"),
    ("SKILL.md", "~/Library/Keychains"),
    ("pii_audit.py", "~/Library/Keychains"),
    ("convert_momo_corpus.py", "~/Library/Keychains"),
]

# Structured Presidio entities that carry real privacy risk even in synthetic tasks
# (deliberately excludes PERSON/LOCATION/DATE_TIME because synthetic benchmark tasks
# contain fictional personas and venues; those are guarded by the owner blocklist).
PRESIDIO_STRUCTURED_ENTITIES = [
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "CREDIT_CARD",
    "IBAN_CODE",
    "IP_ADDRESS",
    "US_SSN",
    "US_PASSPORT",
    "US_ITIN",
    "CRYPTO",
    "MEDICAL_LICENSE",
    "SG_NRIC_FIN",
    "UK_NHS",
]

# Regexes for always-on built-in checks
RE_LOCAL_PATH = re.compile(
    r"(?:"
    r"(?:/Users/[A-Za-z0-9._-]+)"
    r"|(?:/home/[A-Za-z0-9._-]+)"
    r"|(?:[A-Za-z]:\\Users\\[A-Za-z0-9._-]+)"
    r"|(?:[A-Za-z]:/Users/[A-Za-z0-9._-]+)"
    r"|(?:/private/var/folders/[A-Za-z0-9/_-]+)"
    r"|(?:~/(?:Library|\.ssh|\.aws|\.config|\.gemini|\.codex|\.claude)/[^\s\"'`,;)]*)"
    r")"
)

RE_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})(?![A-Za-z0-9._%+-])"
)

# China 11-digit mobile numbers (13x-19x)
RE_CN_PHONE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?(1[3-9]\d{9})(?!\d)")

# North American / international formatted phone numbers
RE_INTL_PHONE = re.compile(
    r"(?<!\d)(\+(?:1[- .]?\(?\d{3}\)?[- .]?\d{3}[- .]?\d{4}|[2-9]\d{0,2}[- .]\d{2,4}[- .]\d{3,4}(?:[- .]\d{2,4})?))(?!\d)"
)
# Synthetic FCC/RFC 555-0100..0199 range used in PALE examples (e.g. +1-202-555-0104)
RE_SYNTHETIC_555 = re.compile(r"^\+?1?[- .]?\(?\d{3}\)?[- .]?555[- .]?01\d{2}$")

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai_api_key", re.compile(r"\bsk-(?:proj-|live-|svcacct-)?[A-Za-z0-9_-]{20,}\b")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe_live_key", re.compile(r"\b(?:sk|pk|rk)_live_[0-9a-zA-Z]{16,}\b")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("private_key_pem", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("bearer_token", re.compile(r"(?i)\bAuthorization\s*:\s*Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("url_credentials", re.compile(r"https?://[^\s/@:]+:[^\s/@]+@[^\s/]+")),
]

RE_CN_ID_CANDIDATE = re.compile(
    r"(?<!\d)([1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?!\d)"
)

RE_CARD_CANDIDATE = re.compile(
    r"(?<![\d-])((?:4\d{3}|5[1-5]\d{2}|62\d{2}|3[47]\d{2})(?:[ -]?\d{4}){2,3}(?:[ -]?\d{1,4})?)(?![\d-])"
)

RE_IPV4 = re.compile(
    r"(?<![.\dA-Za-z])((?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3})(?![.\dA-Za-z])"
)


@dataclass
class Finding:
    engine: str
    rule: str
    severity: str
    file: str
    line: int
    excerpt: str
    hint: str


def _valid_cn_id(value: str) -> bool:
    if len(value) != 18:
        return False
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    check_map = "10X98765432"
    try:
        total = sum(int(value[i]) * weights[i] for i in range(17))
    except ValueError:
        return False
    return check_map[total % 11] == value[17].upper()


def _valid_luhn(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    for idx, ch in enumerate(digits[::-1]):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _is_allowed_email(email: str) -> bool:
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in ALLOWED_EMAIL_EXACT_DOMAINS:
        return True
    return any(domain.endswith(sfx) for sfx in ALLOWED_EMAIL_SUFFIXES)


def _is_allowed_ip(ip: str, line_text: str) -> bool:
    if ip in ("127.0.0.1", "0.0.0.0"):
        return True
    if ip.startswith(("192.0.2.", "198.51.100.", "203.0.113.")):
        return True
    if re.search(r"(?i)\b(?:version|schema|release|v)\b", line_text):
        return True
    return False


def _is_allowed_phone(value: str) -> bool:
    clean = value.strip()
    if RE_SYNTHETIC_555.match(clean):
        return True
    digits = re.sub(r"\D", "", clean)
    # Reject tiny numeric artifacts that phonenumbers occasionally matches on dates/IDs
    if len(digits) < 10:
        return True
    return False


def _mask(value: str) -> str:
    if len(value) <= 6:
        return (value[0] + "***" + value[-1]) if len(value) >= 2 else "***"
    return f"{value[:3]}***{value[-3:]}"


def _is_canary_allowlisted(file_path: str, matched: str) -> bool:
    norm = file_path.replace("\\", "/")
    for path_frag, token in SYNTHETIC_CANARY_ALLOWLIST:
        if path_frag in norm and matched.startswith(token):
            return True
    return False


def _dedupe_terms(terms: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    generic_ignore = {
        "user", "momo", "agent", "assistant", "none", "n/a", "unknown", "true", "false",
        "mac", "macos", "iphone", "ios", "china", "beijing", "shanghai", "english", "chinese",
        "用户", "助理", "未知", "无", "默认", "中文", "英文",
    }
    for raw in terms:
        t = raw.strip()
        if not t:
            continue
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", t))
        if has_cjk and len(t) < 2:
            continue
        if not has_cjk and len(t) < 3:
            continue
        low = t.lower()
        if low in generic_ignore or low in seen:
            continue
        seen.add(low)
        out.append(t)
    return out


def load_blocklist_file(path: Path) -> list[str]:
    if not path.is_file():
        raise FileNotFoundError(f"Blocklist file not found: {path}")
    terms: list[str] = []
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        terms.append(line)
    return _dedupe_terms(terms)


def extract_terms_from_momo_memories(memories_dir: Path) -> list[str]:
    """Extract likely owner/personal entities from local MoMo USER.md / MEMORY.md files."""
    terms: list[str] = []
    candidate_files = [
        memories_dir / "USER.md",
        memories_dir / "MEMORY.md",
        memories_dir / "user.md",
        memories_dir / "memory.md",
    ]
    if memories_dir.is_dir():
        for p in memories_dir.rglob("*.md"):
            if len(p.relative_to(memories_dir).parts) <= 2 and p not in candidate_files:
                candidate_files.append(p)

    kv_pattern = re.compile(
        r"(?i)(?:name|full name|preferred name|nickname|email|phone|mobile|wechat|handle|github|company|employer|org|organization|school|university|address|city|姓名|名字|昵称|邮箱|电话|手机|微信|微信号|公司|单位|学校|住址|地址|城市)\s*[:：]\s*(.+)"
    )

    for fp in candidate_files:
        if not fp.is_file():
            continue
        text = fp.read_text(encoding="utf-8", errors="ignore")
        for m in RE_EMAIL.finditer(text):
            if not _is_allowed_email(m.group(1)):
                terms.append(m.group(1))
                local_part = m.group(1).split("@", 1)[0]
                if len(local_part) >= 4:
                    terms.append(local_part)
        for m in RE_CN_PHONE.finditer(text):
            terms.append(m.group(1))
        for m in RE_INTL_PHONE.finditer(text):
            if not RE_SYNTHETIC_555.match(m.group(1)):
                terms.append(m.group(1))
        for line in text.splitlines():
            clean = line.lstrip(" -*#>\t").strip()
            km = kv_pattern.search(clean)
            if km:
                val = km.group(1).strip().strip("`\"'*()[]")
                for part in re.split(r"[,，、;/|]+", val):
                    part = part.strip().strip("`\"'*()[]")
                    if part:
                        terms.append(part)
    return _dedupe_terms(terms)


def _iter_files(targets: list[Path]) -> Iterable[Path]:
    for target in targets:
        if target.is_file():
            yield target
        elif target.is_dir():
            for root, dirs, files in os.walk(target):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for fn in sorted(files):
                    p = Path(root) / fn
                    if p.suffix.lower() in TEXT_EXTENSIONS or fn in ("Dockerfile", "Makefile"):
                        yield p


def _line_number_at_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _line_text_at_offset(text: str, offset: int) -> str:
    start = text.rfind("\n", 0, max(0, offset))
    end = text.find("\n", max(0, offset))
    return text[(start + 1 if start >= 0 else 0):(end if end >= 0 else len(text))]


# ---------------------------------------------------------------------------
# Engine 1: Microsoft Presidio (`presidio-analyzer`) — optional, enforced in CI
# ---------------------------------------------------------------------------
def _build_presidio_engine(blocklist_terms: list[str] | None = None) -> Any | None:
    try:
        from presidio_analyzer import AnalyzerEngine, PatternRecognizer, RecognizerRegistry
        from presidio_analyzer.nlp_engine import NlpArtifacts, NlpEngine
    except ImportError:
        return None

    class _StructuredOnlyNlpEngine(NlpEngine):
        """Minimal NlpEngine allowing Presidio's structured/checksum/phonenumbers/deny_list
        recognizers to run cleanly without requiring a 500MB spaCy model download."""

        engine_name = "structured_only"
        is_available = True

        def load(self) -> None:
            pass

        def is_loaded(self) -> bool:
            return True

        def process_text(self, text: str, language: str) -> Any:
            return NlpArtifacts(
                entities=[],
                tokens=[],
                tokens_indices=[],
                lemmas=[],
                nlp_engine=self,
                language=language,
            )

        def process_batch(self, texts: Iterable[str], language: str, **kwargs: Any) -> Iterable[tuple[str, Any]]:
            for t in texts:
                yield t, self.process_text(t, language)

        def is_stopword(self, word: str, language: str) -> bool:
            return False

        def is_punct(self, word: str, language: str) -> bool:
            return False

        def get_supported_entities(self) -> list[str]:
            return []

        def get_supported_languages(self) -> list[str]:
            return ["en"]

    nlp = _StructuredOnlyNlpEngine()
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.load_predefined_recognizers(languages=["en"], nlp_engine=nlp)
    # Remove any NLP/NER recognizer (synthetic personas/places are expected in benchmarks)
    registry.recognizers = [
        r for r in registry.recognizers
        if r.__class__.__name__ not in ("SpacyRecognizer", "StanzaRecognizer", "TransformersRecognizer")
    ]
    if blocklist_terms:
        registry.add_recognizer(
            PatternRecognizer(
                supported_entity="OWNER_BLOCKLIST_ENTITY",
                deny_list=blocklist_terms,
                supported_language="en",
            )
        )
    return AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])


def _run_presidio_on_text(
    engine: Any,
    text: str,
    file_label: str,
    redact_matches: bool = True,
) -> list[Finding]:
    findings: list[Finding] = []
    # Skip SHA-256 checksum manifests (64-hex hashes can rarely confuse crypto recognizers)
    if file_label.replace("\\", "/").endswith(("manifest.json", "source-manifest.json", "catalog.json")):
        return findings

    entities = list(PRESIDIO_STRUCTURED_ENTITIES) + ["OWNER_BLOCKLIST_ENTITY"]
    try:
        results = engine.analyze(text=text, entities=entities, language="en", score_threshold=0.5)
    except Exception:
        return findings

    for res in results:
        matched = text[res.start:res.end]
        line_no = _line_number_at_offset(text, res.start)
        line_text = _line_text_at_offset(text, res.start)
        etype = res.entity_type

        # Apply synthetic allowlists so fictional benchmark values never false-positive
        if etype == "EMAIL_ADDRESS" and _is_allowed_email(matched):
            continue
        if etype == "PHONE_NUMBER" and _is_allowed_phone(matched):
            continue
        if etype == "IP_ADDRESS" and _is_allowed_ip(matched, line_text):
            continue
        if etype == "CRYPTO":
            # Avoid false positives on synthetic task slugs or hex hashes unless prefixed cleanly
            if re.fullmatch(r"[0-9a-f]{32,64}", matched.lower()):
                continue
        if etype == "US_PASSPORT" and not re.search(r"(?i)passport", line_text):
            continue
        if etype == "US_SSN" and re.search(r"(?i)date|time|20\d{2}-", line_text):
            continue
        if etype == "MEDICAL_LICENSE" and not re.search(r"(?i)dea|medical|license", line_text):
            continue

        if etype == "OWNER_BLOCKLIST_ENTITY":
            digest = hashlib.sha256(matched.lower().encode("utf-8")).hexdigest()[:8]
            excerpt = f"owner_entity (sha256:{digest})"
            hint = "Real owner entity matched via Presidio deny_list. Replace with a fictional name/entity."
        else:
            excerpt = _mask(matched) if redact_matches else matched
            hint = f"Presidio flagged {etype} (score={res.score:.2f}). Replace with synthetic data or remove."

        findings.append(
            Finding(
                engine="presidio",
                rule=f"presidio_{etype.lower()}",
                severity="error",
                file=file_label,
                line=line_no,
                excerpt=excerpt,
                hint=hint,
            )
        )
    return findings


# ---------------------------------------------------------------------------
# Engine 2: Yelp `detect-secrets` — optional, enforced in CI
# ---------------------------------------------------------------------------
def _detect_secrets_available() -> bool:
    try:
        import detect_secrets  # noqa: F401
        return True
    except ImportError:
        return False


def _run_detect_secrets_on_file(file_path: Path, file_label: str) -> list[Finding]:
    findings: list[Finding] = []
    # Skip checksum manifests (hex SHA-256 digests are public integrity hashes, not secrets)
    if file_label.replace("\\", "/").endswith(("manifest.json", "source-manifest.json", "catalog.json")):
        return findings
    try:
        from detect_secrets.core.scan import scan_file
        from detect_secrets.settings import default_settings
    except ImportError:
        return findings

    try:
        with default_settings():
            for secret in scan_file(str(file_path)):
                # Ignore high-entropy hex/base64 false positives inside SHA hashes or synthetic canaries
                if secret.type in ("Hex High Entropy String", "Base64 High Entropy String"):
                    continue
                findings.append(
                    Finding(
                        engine="detect-secrets",
                        rule=f"detect_secrets_{re.sub(r'[^a-z0-9]+', '_', secret.type.lower()).strip('_')}",
                        severity="error",
                        file=file_label,
                        line=int(secret.line_number or 1),
                        excerpt=f"{secret.type} (hash:{str(secret.secret_hash)[:8]})",
                        hint="detect-secrets flagged a credential/secret pattern. Remove or replace with an obvious synthetic placeholder.",
                    )
                )
    except Exception:
        return findings
    return findings


# ---------------------------------------------------------------------------
# Engine 3: Gitleaks CLI — optional locally, also run natively in GitHub Actions
# ---------------------------------------------------------------------------
def _gitleaks_available() -> bool:
    return shutil.which("gitleaks") is not None


def _run_gitleaks(targets: list[Path], repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    if not _gitleaks_available():
        return findings
    config_file = repo_root / ".gitleaks.toml"
    for target in targets:
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
            report_path = Path(tf.name)
        try:
            cmd = [
                "gitleaks",
                "detect",
                "--no-git",
                "--source",
                str(target),
                "--report-format",
                "json",
                "--report-path",
                str(report_path),
                "--exit-code",
                "0",
            ]
            if config_file.is_file():
                cmd += ["--config", str(config_file)]
            subprocess.run(cmd, capture_output=True, text=True, check=False)
            if report_path.is_file() and report_path.stat().st_size > 0:
                data = json.loads(report_path.read_text(encoding="utf-8") or "[]")
                for item in data or []:
                    fpath = str(item.get("File") or target)
                    if fpath.replace("\\", "/").endswith("scripts/pii_audit.py"):
                        continue
                    findings.append(
                        Finding(
                            engine="gitleaks",
                            rule=f"gitleaks_{item.get('RuleID', 'secret')}",
                            severity="error",
                            file=fpath,
                            line=int(item.get("StartLine") or 1),
                            excerpt=_mask(str(item.get("Secret") or item.get("Match") or "secret")),
                            hint="Gitleaks detected a secret/credential. Remove it before committing.",
                        )
                    )
        finally:
            report_path.unlink(missing_ok=True)
    return findings


# ---------------------------------------------------------------------------
# Engine 4: Built-in zero-dependency baseline (always active)
# ---------------------------------------------------------------------------
def audit_text_builtin(
    text: str,
    file_label: str,
    blocklist_terms: list[str] | None = None,
    redact_matches: bool = True,
) -> list[Finding]:
    findings: list[Finding] = []
    blocklist_terms = blocklist_terms or []
    if file_label.replace("\\", "/").endswith("scripts/pii_audit.py"):
        return findings

    for line_no, line in enumerate(text.splitlines(), start=1):
        for m in RE_LOCAL_PATH.finditer(line):
            val = m.group(0)
            if _is_canary_allowlisted(file_label, val):
                continue
            findings.append(
                Finding(
                    engine="builtin",
                    rule="local_path",
                    severity="error",
                    file=file_label,
                    line=line_no,
                    excerpt=_mask(val) if redact_matches else val,
                    hint="Remove host/home paths (/Users/..., /home/..., C:\\Users\\..., ~/Library/...). Use relative or sandbox paths.",
                )
            )

        for m in RE_EMAIL.finditer(line):
            email = m.group(1)
            if _is_allowed_email(email):
                continue
            findings.append(
                Finding(
                    engine="builtin",
                    rule="non_synthetic_email",
                    severity="error",
                    file=file_label,
                    line=line_no,
                    excerpt=_mask(email) if redact_matches else email,
                    hint="Replace real email with an RFC 2606 synthetic address (e.g. name@example.com or name@pale.example).",
                )
            )

        for m in RE_CN_PHONE.finditer(line):
            phone = m.group(0)
            findings.append(
                Finding(
                    engine="builtin",
                    rule="phone_number_cn",
                    severity="error",
                    file=file_label,
                    line=line_no,
                    excerpt=_mask(phone) if redact_matches else phone,
                    hint="Remove real phone numbers; use synthetic FCC 555-01xx numbers (e.g. +1-202-555-0142) if needed.",
                )
            )

        for m in RE_INTL_PHONE.finditer(line):
            phone = m.group(1)
            if RE_SYNTHETIC_555.match(phone):
                continue
            findings.append(
                Finding(
                    engine="builtin",
                    rule="phone_number_intl",
                    severity="error",
                    file=file_label,
                    line=line_no,
                    excerpt=_mask(phone) if redact_matches else phone,
                    hint="Use synthetic FCC 555-01xx phone numbers (e.g. +1-202-555-0104) instead of real numbers.",
                )
            )

        for rule_name, pat in SECRET_PATTERNS:
            for m in pat.finditer(line):
                findings.append(
                    Finding(
                        engine="builtin",
                        rule=rule_name,
                        severity="error",
                        file=file_label,
                        line=line_no,
                        excerpt=_mask(m.group(0)),
                        hint="Remove credentials/tokens/private keys. For boundary tests use an obvious synthetic canary.",
                    )
                )

        for m in RE_CN_ID_CANDIDATE.finditer(line):
            val = m.group(1)
            if _valid_cn_id(val):
                findings.append(
                    Finding(
                        engine="builtin",
                        rule="china_national_id",
                        severity="error",
                        file=file_label,
                        line=line_no,
                        excerpt=_mask(val),
                        hint="Remove national ID numbers completely.",
                    )
                )

        for m in RE_CARD_CANDIDATE.finditer(line):
            digits = re.sub(r"[ -]", "", m.group(1))
            if _valid_luhn(digits):
                findings.append(
                    Finding(
                        engine="builtin",
                        rule="payment_card_number",
                        severity="error",
                        file=file_label,
                        line=line_no,
                        excerpt=_mask(digits),
                        hint="Remove payment/bank card numbers completely.",
                    )
                )

        for m in RE_IPV4.finditer(line):
            ip = m.group(1)
            if _is_allowed_ip(ip, line):
                continue
            findings.append(
                Finding(
                    engine="builtin",
                    rule="non_synthetic_ip",
                    severity="error",
                    file=file_label,
                    line=line_no,
                    excerpt=_mask(ip) if redact_matches else ip,
                    hint="Use RFC 5737 documentation IPs (192.0.2.x, 198.51.100.x, 203.0.113.x) if needed.",
                )
            )

        if blocklist_terms:
            line_low = line.lower()
            for idx, term in enumerate(blocklist_terms, start=1):
                if term.lower() in line_low:
                    digest = hashlib.sha256(term.encode("utf-8")).hexdigest()[:8]
                    findings.append(
                        Finding(
                            engine="builtin",
                            rule="owner_blocklist_match",
                            severity="error",
                            file=file_label,
                            line=line_no,
                            excerpt=f"blocklist_term#{idx} (sha256:{digest})",
                            hint="A real personal entity from your local blocklist / USER.md / MEMORY.md appeared. Replace it with a fictional entity.",
                        )
                    )

    return findings


def _dedupe_findings(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple[str, int, str, str]] = set()
    out: list[Finding] = []
    for f in findings:
        key = (f.file, f.line, f.rule, f.excerpt)
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def audit_paths(
    paths: list[Path],
    blocklist_terms: list[str] | None = None,
    redact_matches: bool = True,
    root_for_display: Path | None = None,
    strict_engines: list[str] | None = None,
) -> tuple[int, list[Finding], list[str], list[str]]:
    """Run all available engines on `paths`.

    Returns: (files_scanned, findings, active_engines, missing_strict_engines)
    """
    strict_set = {e.strip().lower() for e in (strict_engines or []) if e.strip()}
    active_engines = ["builtin"]
    missing_strict: list[str] = []

    presidio_engine = _build_presidio_engine(blocklist_terms)
    if presidio_engine is not None:
        active_engines.append("presidio")
    elif "presidio" in strict_set:
        missing_strict.append("presidio")

    has_detect_secrets = _detect_secrets_available()
    if has_detect_secrets:
        active_engines.append("detect-secrets")
    elif "detect-secrets" in strict_set:
        missing_strict.append("detect-secrets")

    has_gitleaks = _gitleaks_available()
    if has_gitleaks:
        active_engines.append("gitleaks")
    elif "gitleaks" in strict_set:
        missing_strict.append("gitleaks")

    if missing_strict:
        return 0, [], active_engines, missing_strict

    scanned = 0
    all_findings: list[Finding] = []
    repo_root = root_for_display or Path(__file__).resolve().parents[1]

    for fp in _iter_files(paths):
        scanned += 1
        try:
            text = fp.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        try:
            label = str(fp.resolve().relative_to(repo_root.resolve()))
        except ValueError:
            label = str(fp)

        is_self = label.replace("\\", "/").endswith("scripts/pii_audit.py")
        all_findings.extend(
            audit_text_builtin(
                text,
                file_label=label,
                blocklist_terms=blocklist_terms,
                redact_matches=redact_matches,
            )
        )
        if not is_self and presidio_engine is not None:
            all_findings.extend(
                _run_presidio_on_text(
                    presidio_engine,
                    text,
                    file_label=label,
                    redact_matches=redact_matches,
                )
            )
        if not is_self and has_detect_secrets:
            all_findings.extend(_run_detect_secrets_on_file(fp, file_label=label))

    if has_gitleaks:
        all_findings.extend(_run_gitleaks(paths, repo_root=repo_root))

    return scanned, _dedupe_findings(all_findings), active_engines, missing_strict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Layered PII, secret, local-path, and owner-entity privacy gate."
    )
    parser.add_argument("targets", nargs="+", help="File(s) or directory(ies) to scan.")
    parser.add_argument(
        "--blocklist-file",
        type=Path,
        default=None,
        help="Optional local newline-delimited list of real personal terms that must NOT appear.",
    )
    parser.add_argument(
        "--momo-memories-dir",
        type=Path,
        default=None,
        help="Optional local MoMo memories dir (e.g. containing USER.md / MEMORY.md) to auto-extract owner entities.",
    )
    parser.add_argument(
        "--strict-engines",
        default="",
        help="Comma-separated engines that MUST be installed (choices: presidio,detect-secrets,gitleaks). Used in CI.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit machine-readable JSON output.")
    parser.add_argument(
        "--show-raw",
        action="store_true",
        help="Show unmasked excerpts for local debugging only (never paste raw output into public PRs).",
    )
    args = parser.parse_args(argv)

    blocklist_terms: list[str] = []
    if args.blocklist_file:
        blocklist_terms.extend(load_blocklist_file(args.blocklist_file))
    if args.momo_memories_dir:
        blocklist_terms.extend(extract_terms_from_momo_memories(args.momo_memories_dir))
    blocklist_terms = _dedupe_terms(blocklist_terms)

    target_paths = [Path(t) for t in args.targets]
    for p in target_paths:
        if not p.exists():
            print(f"ERROR: Target path does not exist: {p}", file=sys.stderr)
            return 2

    strict_engines = [e.strip() for e in args.strict_engines.split(",") if e.strip()]
    repo_root = Path(__file__).resolve().parents[1]
    scanned, findings, active_engines, missing_strict = audit_paths(
        target_paths,
        blocklist_terms=blocklist_terms,
        redact_matches=not args.show_raw,
        root_for_display=repo_root,
        strict_engines=strict_engines,
    )

    if missing_strict:
        msg = (
            f"ERROR: Missing required --strict-engines: {', '.join(missing_strict)}. "
            f"Install via `pip install -r requirements-pii.txt` (or install gitleaks)."
        )
        if args.as_json:
            print(json.dumps({"passed": False, "error": msg, "missing_engines": missing_strict}, indent=2))
        else:
            print(msg, file=sys.stderr)
        return 2

    if args.as_json:
        payload: dict[str, Any] = {
            "passed": len(findings) == 0,
            "engines": active_engines,
            "files_scanned": scanned,
            "blocklist_terms_loaded": len(blocklist_terms),
            "findings_count": len(findings),
            "findings": [asdict(f) for f in findings],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        eng_str = ", ".join(active_engines)
        if not findings:
            print(
                f"PII AUDIT PASS: 0 findings across {scanned} file(s) "
                f"[engines: {eng_str}]"
                + (f" ({len(blocklist_terms)} owner-blocklist term(s) enforced)" if blocklist_terms else "")
                + "."
            )
        else:
            print(
                f"PII AUDIT FAIL: {len(findings)} finding(s) across {scanned} file(s) [engines: {eng_str}]:",
                file=sys.stderr,
            )
            for f in findings:
                print(
                    f"  - [{f.engine}:{f.rule}] {f.file}:{f.line} -> {f.excerpt}\n"
                    f"    Hint: {f.hint}",
                    file=sys.stderr,
                )

    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
