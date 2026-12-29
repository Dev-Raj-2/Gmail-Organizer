"""Guard rail: the code must never ask Gmail for message bodies.

The gmail.modify scope technically allows reading bodies, so the promise "metadata only" is kept
by the code, not by the scope. This test fails the build if any source file requests the
``full`` or ``raw`` message formats, or calls the attachments endpoint.
"""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

FORBIDDEN = [
    re.compile(r"""format\s*=\s*['"](full|raw)['"]"""),
    re.compile(r"""['"]format['"]\s*:\s*['"](full|raw)['"]"""),
    re.compile(r"\.attachments\(\)"),
    # Permanent deletion and the full-access scope (which allows it) are never used.
    re.compile(r"\.(batchDelete|delete)\("),
    re.compile(r"mail\.google\.com"),
]


def test_source_never_requests_bodies():
    offenders = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            for match in pattern.finditer(text):
                offenders.append(f"{path.relative_to(SRC)}: {match.group(0)}")
    assert not offenders, "Body access is not allowed:\n" + "\n".join(offenders)


def test_guard_catches_violations():
    for bad in (
        'format="full"',
        "format='raw'",
        '{"format": "full"}',
        "messages().attachments()",
        "messages().delete(",
        "messages().batchDelete(",
        "https://mail.google.com/",
    ):
        assert any(p.search(bad) for p in FORBIDDEN), bad
    assert not any(p.search('format="metadata"') for p in FORBIDDEN)


def test_only_metadata_format_is_ever_requested():
    formats = []
    for path in SRC.rglob("*.py"):
        formats += re.findall(r"""format\s*=\s*['"](\w+)['"]""", path.read_text(encoding="utf-8"))
    assert formats, "expected at least one format= call"
    assert set(formats) == {"metadata"}, formats
