"""The project is called Racing Data Center, and its package ``rdc``.

The old name may stay only where a file format, the wheel or an old installation needs it.
Those places are listed here and explained in ``docs/old-names.md``. A new one needs a reason,
not only a line in this list.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

OLD_NAME = re.compile(r"f1dc|f1[ _-]?data[ _-]?center", re.IGNORECASE)

# These say how it was, or are the place that explains the old name.
HISTORY = ("specs/", "CHANGELOG.md", "STUDY_REQUESTS.md", "docs/old-names.md")
THIS_TEST = "tests/contract/test_names.py"

# What may stay, file by file. Everything else in these files is checked too.
ALLOWED = {
    "README.md": ("0483:F1DC",),
    "docs/wheel-packets.txt": ("0483:F1DC",),
    "docs/wheel-protocol.md": ("F1DC Wheel Serial Protocol",),
    "src/rdc/capture/rawlog.py": ("F1DCRAW",),
    "src/rdc/config.py": ("F1DC_DATA_DIR", "F1DC_ALLOW_SYNC_ROOT"),
    "src/rdc/live/link.py": ("0xF1DC",),
    "tests/contract/test_raw_log_format.py": ("F1DCRAW",),
    "tests/contract/test_serial_protocol.py": ("0x0F1DC",),
    "tests/unit/test_config.py": ("F1DC_DATA_DIR", "F1DC_ALLOW_SYNC_ROOT"),
    "tests/unit/test_live_link.py": ("0xF1DC",),
    "tools/install_shortcut.ps1": (
        "F1 Data Center - Record",
        "F1 Data Center - Library",
        "f1dc.cli.main",
    ),
}


def old_names(name: str, text: str) -> list[str]:
    """The lines of one file that hold the old name where it may not be."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        rest = line
        for allowed in ALLOWED.get(name, ()):
            rest = rest.replace(allowed, "")
        if OLD_NAME.search(rest):
            found.append(f"{name}:{number}: {line.strip()}")
    return found


def tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--deduplicate"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    names = [name for name in listed.stdout.decode("utf-8").split("\0") if name]
    # The pages of a prototype are kept beside the specs and are not part of the repo.
    return [n for n in names if not n.startswith(HISTORY) and n != THIS_TEST]


def test_the_old_name_is_only_where_it_is_needed() -> None:
    names = tracked()
    assert "src/rdc/config.py" in names
    found = [name for name in names if OLD_NAME.search(name)]
    for name in names:
        file = ROOT / name
        raw = file.read_bytes() if file.is_file() else b""
        if b"\0" not in raw:
            found += old_names(name, raw.decode("utf-8", errors="replace"))
    assert not found, "the old name is back:\n" + "\n".join(found)


def test_every_exception_is_still_needed() -> None:
    for name, texts in ALLOWED.items():
        content = (ROOT / name).read_text(encoding="utf-8")
        for text in texts:
            assert text in content, f"{text} is no longer in {name}: take it off the list"


def test_the_check_finds_an_old_name() -> None:
    assert old_names("src/rdc/x.py", "import os\nfrom f1dc.live import hub") == [
        "src/rdc/x.py:2: from f1dc.live import hub"
    ]
    assert old_names("README.md", "The F1 Data Center app") == ["README.md:1: The F1 Data Center app"]
    assert old_names("README.md", "by its USB ID (`0483:F1DC`)") == []
    # An allowed name doesn't excuse the rest of its line.
    assert old_names("README.md", "`0483:F1DC` in f1dc")
