"""W03 Codex input preflight only. Never start a model turn or execute guide code."""
import ast
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import monotonic

from improve import digest, require
import startup_protocol as protocol

ARMS = ("earlier", "focused")
REPEATS = 3


def schedule(manifest):
    """Alternate first position across both adjacent cases and repetitions."""
    for repeat in range(REPEATS):
        for index, case_id in enumerate(sorted(manifest["cases"])):
            for arm in ARMS[::-1] if (index + repeat) % 2 else ARMS:
                yield repeat, case_id, arm


def guide(revision):
    try:
        source = subprocess.run(
            ["git", "--no-replace-objects", "show", revision + ":aw.py"],
            cwd=protocol.ROOT, capture_output=True, check=True, timeout=10).stdout
    except subprocess.CalledProcessError:
        raise ValueError("Comparison missing. Fetch the reviewed guide revision " + revision) from None
    values = [node.value for node in ast.parse(source).body if isinstance(node, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "GUIDE" for t in node.targets)]
    require(len(values) == 1, "Expected one literal guide")
    value = ast.literal_eval(values[0])
    require(type(value) is str and value.strip(), "Missing guide")
    return value


def render(root, packet, timeout):
    """Inspect local input assembly. A restricted CLI may still advertise tools."""
    args = ["codex", "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"',
            "-c", 'web_search="disabled"']
    for feature in ("shell_tool", "unified_exec", "apps", "plugins", "multi_agent",
                    "view_image", "image_generation", "memories", "sleep_tool", "shell_snapshot"):
        args.extend(["--disable", feature])
    process = subprocess.run([*args, "debug", "prompt-input", packet], cwd=root,
                             capture_output=True, check=True, timeout=timeout)
    return json.loads(process.stdout)


def inspect_input(messages, guide_text, packet):
    """Check the native instruction block and the exact single user assignment."""
    users = [m["content"] for m in messages if m.get("role") == "user"]
    block = "<INSTRUCTIONS>\n" + guide_text + "\n</INSTRUCTIONS>"
    require(len(users) == 2 and len(users[0]) == 2
            and users[0][0]["text"].startswith("# AGENTS.md instructions for ")
            and users[0][0]["text"].split("\n\n", 1)[-1] == block
            and users[0][1]["text"].startswith("<environment_context>")
            and users[1] == [{"type": "input_text", "text": packet}],
            "Guide or snapshot missing, changed or duplicated")
    # Absence of advertised tools cannot prove runtime enforcement.
    return any(m.get("tools") for m in messages)


def preflight():
    manifest, _, _ = protocol.verify()
    conditions = manifest["conditions"]
    guides = {arm: guide(conditions["guide_revisions"][arm]) for arm in ARMS}
    timings = {arm: [] for arm in ARMS}
    advertised = 0
    base = Path(tempfile.gettempdir()).resolve()
    require(not any((p / ".git").exists() for p in (base, *base.parents)),
            "Choose a private temporary directory outside Git")
    for _, case_id, arm in schedule(manifest):
        snapshot = protocol.participant(case_id)
        require(digest(snapshot) == manifest["cases"][case_id]["fixture_sha256"])
        packet = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
        with tempfile.TemporaryDirectory(dir=base) as folder:
            root = Path(folder)
            path = root / "AGENTS.md"
            path.write_bytes(guides[arm].encode())
            start = monotonic()
            messages = render(root, packet, conditions["timeout_seconds"])
            elapsed = monotonic() - start
            advertised += inspect_input(messages, guides[arm], packet)
            require(path.read_bytes() == guides[arm].encode(), "Guide changed")
            timings[arm].append(elapsed)
    return {"manifest": protocol.FROZEN, "mode": "prompt-input", "model_turns": 0,
            "renders_advertising_tools": advertised,
            "arms": {arm: {"guide_bytes": len(guides[arm].encode()),
                           "inputs_checked": len(times),
                           "median_render_ms": round(1000 * median(times), 2)}
                     for arm, times in timings.items()}}


if __name__ == "__main__":
    print(json.dumps(preflight(), sort_keys=True, indent=2))
