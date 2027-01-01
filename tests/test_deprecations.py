import subprocess
import sys
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "custom_components" / "trakt_tv"


def test_no_deprecated_constant_is_imported() -> None:
    """Home Assistant logs a warning before removing the constants for good."""
    modules = [
        ".".join(path.relative_to(PACKAGE.parent.parent).with_suffix("").parts)
        for path in PACKAGE.rglob("*.py")
    ]
    # The warning is only logged at the first import, so a new process is needed
    result = subprocess.run(
        [sys.executable, "-c", f"import {', '.join(modules)}"],
        cwd=PACKAGE.parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "deprecated constant" not in result.stderr
