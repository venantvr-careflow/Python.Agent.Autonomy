import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_demo_succeeds_and_readme_quotes_its_real_output():
    demo = subprocess.run(
        [sys.executable, "-X", "utf8", "demo.py"],
        cwd=ROOT, capture_output=True, encoding="utf-8", check=True,
    )
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    excerpt = re.search(r"```text\n(.+?)\n```", readme, re.DOTALL)[1]
    assert excerpt in demo.stdout
