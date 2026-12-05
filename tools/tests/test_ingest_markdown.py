import re
from pathlib import Path

import pytest

from gendata.checks import m1
from gendata.ingest.markdown import cell_text, update, write_if_changed
from gendata.model import GenError

REPO = Path(__file__).resolve().parents[2]

SAMPLE = ("| # | Step | Expected | Result |\n|---|---|---|---|\n| 4 | a | b | not yet |\n"
          "- Client build (record from step 2): x\n<!-- devwatch:findings -->\nold\n<!-- /devwatch:findings -->\n")


def test_update_cells_header_blocks():
    out = update(SAMPLE, cells={"4": "[C] 1.60.1.71309"},
                 header={"- Client build (record from step 2):": "`1.60.1.71309`"},
                 blocks={"findings": ["- new"]})
    assert "| 4 | a | b | [C] 1.60.1.71309 |" in out
    assert "- Client build (record from step 2): `1.60.1.71309`" in out
    assert "<!-- devwatch:findings -->\n- new\n<!-- /devwatch:findings -->" in out


def test_keeps_crlf():
    out = update(SAMPLE.replace("\n", "\r\n"), cells={"4": "x"}, header={}, blocks={})
    assert "\r\n" in out and "\n" not in out.replace("\r\n", "")


def test_keeps_crlf_with_blocks_and_header():
    out = update(SAMPLE.replace("\n", "\r\n"), cells={}, header={"- Client build (record from step 2):": "y"},
                 blocks={"findings": ["- a", "- b"]})
    assert "\n" not in out.replace("\r\n", "")
    assert "<!-- devwatch:findings -->\r\n- a\r\n- b\r\n<!-- /devwatch:findings -->\r\n" in out
    assert "- Client build (record from step 2): y\r\n" in out


def test_missing_marker_is_named():
    with pytest.raises(GenError, match="devwatch:carried"):
        update(SAMPLE, cells={}, header={}, blocks={"carried": []})


def test_pipe_in_cell_is_escaped_and_other_rows_kept():
    out = update(SAMPLE, cells={"4": "a | b", "99": "z"}, header={}, blocks={})
    assert "| 4 | a | b | a \\| b |" in out
    assert out.replace("| 4 | a | b | a \\| b |", "| 4 | a | b | not yet |") == SAMPLE


def test_escaped_pipe_in_existing_cells_is_not_a_split():
    text = "| 2 | Run `/fn version`. | `A \\| B` | not yet |\n"
    assert update(text, cells={"2": "[C] x"}, header={}, blocks={}) == "| 2 | Run `/fn version`. | `A \\| B` | [C] x |\n"


def test_empty_block_and_no_change():
    out = update(SAMPLE, cells={}, header={}, blocks={"findings": []})
    assert "<!-- devwatch:findings -->\n<!-- /devwatch:findings -->" in out
    assert update(SAMPLE, cells={}, header={}, blocks={}) == SAMPLE


def test_cell_text():
    assert cell_text("pass", "1.60.1.71309") == "[C] 1.60.1.71309"
    assert cell_text("differs", "1.60.1.71309") == "[C] 1.60.1.71309 (corrected, see Findings)"
    assert cell_text("open", "b") == "not yet"
    assert cell_text("unattributed", "b") == "not yet (unattributed)"
    assert cell_text("needs you", "b") == "not yet (needs you)"


def test_write_if_changed(tmp_path):
    p = tmp_path / "m1.md"
    assert write_if_changed(p, "a\r\nb\n") is True
    assert p.read_bytes() == b"a\r\nb\n"
    assert write_if_changed(p, "a\r\nb\n") is False
    assert write_if_changed(p, "a\r\nc\n") is True
    assert p.read_bytes() == b"a\r\nc\n"


def test_real_checklist_has_every_marker_and_row():
    text = (REPO / "docs/checklists/m1.md").read_text(encoding="utf-8")
    for name in ("evidence-A", "evidence-B", "evidence-C", "evidence-D", "evidence-E", "findings", "carried"):
        assert f"<!-- devwatch:{name} -->" in text and f"<!-- /devwatch:{name} -->" in text
    assert "devwatch:evidence-F" not in text
    for row in m1.ROWS:
        assert re.search(rf"^\| {re.escape(row.id)} \|", text, re.M), row.id
    assert "How to fill `seen`" not in text and "(paste here)" not in text and "seen = {" not in text


def test_real_checklist_updates_every_row():
    text = (REPO / "docs/checklists/m1.md").read_bytes().decode("utf-8")
    cells = {row.id: f"[C] row{row.id}" for row in m1.ROWS}
    out = update(text, cells=cells, header={}, blocks={})
    for row in m1.ROWS:
        assert re.search(rf"^\| {re.escape(row.id)} \|.*\| \[C\] row{re.escape(row.id)} \|\r?$", out, re.M), row.id
