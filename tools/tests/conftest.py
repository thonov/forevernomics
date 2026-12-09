"""Shared fixtures for the generator tests."""
import shutil
from pathlib import Path

import pytest

from gendata.ingest.run import IngestPaths

REPO = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def ingest_env(tmp_path):
    """Copies of the M1 fixtures in tmp_path, as an IngestPaths."""
    shutil.copytree(REPO / "tests" / "fixtures" / "data", tmp_path / "Data")
    shutil.copyfile(FIX / "hand_data.json", tmp_path / "hand_data.json")
    shutil.copyfile(FIX / "sources.json", tmp_path / "sources.json")
    shutil.copyfile(FIX / "hotfixes.json", tmp_path / "hotfixes.json")
    shutil.copytree(FIX / "cache", tmp_path / "cache")
    (tmp_path / "m1.md").write_bytes((REPO / "docs" / "checklists" / "m1.md").read_bytes())
    return IngestPaths(
        wtf=tmp_path / "WTF",
        sources=tmp_path / "sources.json",
        cache=tmp_path / "cache",
        data=tmp_path / "Data",
        hand=tmp_path / "hand_data.json",
        state=tmp_path / "devwatch",
        checklist_md=tmp_path / "m1.md",
        checklist_lua=tmp_path / "Checklist.lua",
        verify_hashes=False,
        hotfixes=tmp_path / "hotfixes.json",
    )
