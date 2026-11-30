from __future__ import annotations

import importlib
import json
import sys

import pytest


@pytest.fixture
def diary(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBODIED_AGENT_WORKSPACE", str(tmp_path / "workspace"))
    for name in ("src.open_llm_vtuber.furniture_state", "mcp_servers.diary_tools"):
        sys.modules.pop(name, None)
    module = importlib.import_module("mcp_servers.diary_tools")
    memory_dir = tmp_path / "workspace" / "memory"
    memory_dir.mkdir(parents=True)
    return module, memory_dir


def _decode(result: str) -> dict:
    assert not result.startswith("Error:"), result
    return json.loads(result)


def test_recent_memories_lists_newest_first(diary):
    diary_tools, memory_dir = diary
    (memory_dir / "2026-07-20.md").write_text(
        "# Daily Memory - 2026-07-20\n\nOlder note",
        encoding="utf-8",
    )
    (memory_dir / "2026-07-22.md").write_text(
        "# Daily Memory - 2026-07-22\n\nNewest note",
        encoding="utf-8",
    )

    payload = _decode(diary_tools.get_recent_memories(limit=5))

    assert payload["available"] is True
    assert payload["count"] == 2
    assert [entry["date"] for entry in payload["entries"]] == [
        "2026-07-22",
        "2026-07-20",
    ]
    assert payload["entries"][0]["preview"] == "Newest note"


def test_recent_memories_respects_limit(diary):
    diary_tools, memory_dir = diary
    for day in range(1, 5):
        (memory_dir / f"2026-07-0{day}.md").write_text(
            f"# Daily Memory - 2026-07-0{day}\n\nNote {day}",
            encoding="utf-8",
        )

    payload = _decode(diary_tools.get_recent_memories(limit=2))

    assert len(payload["entries"]) == 2
    assert payload["remaining"] == 2


def test_read_memory_day_returns_content(diary):
    diary_tools, memory_dir = diary
    (memory_dir / "2026-07-22.md").write_text(
        "# Daily Memory - 2026-07-22\n\nWorked on Diary furniture.",
        encoding="utf-8",
    )

    payload = _decode(diary_tools.read_memory_day("2026-07-22"))

    assert payload == {
        "date": "2026-07-22",
        "content": "Worked on Diary furniture.",
    }


def test_diary_rejects_bad_inputs(diary):
    diary_tools, _memory_dir = diary

    assert diary_tools.get_recent_memories(limit="many").startswith("Error:")
    assert diary_tools.read_memory_day("07-22-2026") == (
        "Error: entry_date must use YYYY-MM-DD format"
    )
    assert diary_tools.read_memory_day("2026-13-99") == (
        "Error: entry_date must be a real calendar date"
    )
    assert diary_tools.read_memory_day("2026-07-22") == (
        "Error: diary entry '2026-07-22' was not found"
    )


def test_diary_survives_a_file_that_is_not_valid_utf8(diary):
    diary_tools, memory_dir = diary
    (memory_dir / "2026-07-22.md").write_bytes(b"caf\xe9 with Sam")

    payload = _decode(diary_tools.get_recent_memories())

    assert payload["entries"][0]["preview"].endswith("with Sam")


def test_diary_ignores_files_that_are_not_real_days(diary):
    diary_tools, memory_dir = diary
    (memory_dir / "2026-13-99.md").write_text("no such day", encoding="utf-8")
    (memory_dir / "notes.md").write_text("not a day", encoding="utf-8")
    (memory_dir / "2026-07-21.md").mkdir()

    assert _decode(diary_tools.get_recent_memories())["count"] == 0


def test_diary_does_not_follow_a_link_out_of_the_workspace(diary, tmp_path):
    """The sandboxed shell can make links; this process could follow them."""
    diary_tools, memory_dir = diary
    secret = tmp_path / "outside.txt"
    secret.write_text("host secret", encoding="utf-8")
    try:
        (memory_dir / "2026-07-22.md").symlink_to(secret)
    except OSError:
        pytest.skip("symlinks need a privilege this account does not hold")

    assert _decode(diary_tools.get_recent_memories())["count"] == 0
    assert diary_tools.read_memory_day("2026-07-22").startswith("Error:")


def test_diary_does_not_follow_a_memory_directory_that_resolves_elsewhere(
    diary, tmp_path, monkeypatch
):
    """The same escape through the directory, testable without link privileges."""
    diary_tools, memory_dir = diary
    (memory_dir / "2026-07-22.md").write_text("inside", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere" / "2026-07-22.md"
    real_resolve = type(memory_dir).resolve

    def resolve(self, *args, **kwargs):
        if self.name == "2026-07-22.md":
            return elsewhere
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(type(memory_dir), "resolve", resolve)

    assert _decode(diary_tools.get_recent_memories())["count"] == 0
