"""Prepare a disposable paired trial outside the checkout without invoking a model."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FILES = ("archive.py", "setup.py", "job.py", "preflight.py", "rubric.py", "audit.py",
         "facts.txt", "turns.txt", "README.md")


def prepare(dest):
    dest = dest.resolve()
    if ROOT == dest or ROOT in dest.parents or any((p / ".git").exists() for p in dest.parents):
        raise ValueError("Choose a new private folder outside any checkout")
    dest.mkdir(mode=0o700, exist_ok=False)
    for name in FILES:
        (dest / name).write_bytes((HERE / name).read_bytes().replace(b"\r\n", b"\n"))

    def run(*args):
        subprocess.run([sys.executable, "-E", "-s", "-B", *args], cwd=dest, check=True)

    run(ROOT / "aw.py", "init", dest / "room")
    run("archive.py", "load")
    run("setup.py", "A")
    run("preflight.py")
    paths = [dest / n for n in (*FILES, "refs.json", "inputs-A.json")]
    paths.extend(sorted((dest / "room").glob("*.py")))
    paths.append(dest / "room" / "AGENTS.md")
    hashes = {p.relative_to(dest).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    (dest / "freeze.json").write_text(json.dumps(hashes, indent=2), encoding="utf8")
    print("Ready for A. Read README.md as facilitator. Keep the answer key outside both sessions.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -I -B evaluation/continuity/init_trial.py NEW_FOLDER")
    prepare(Path(sys.argv[1]))
