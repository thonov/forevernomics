"""Milestone check modules: `load("m1")` imports `gendata.checks.m1`."""
from __future__ import annotations

import importlib
from types import ModuleType

from gendata.model import GenError


def load(milestone: str) -> ModuleType:
    try:
        return importlib.import_module(f"{__name__}.{milestone}")
    except ModuleNotFoundError as e:
        if e.name == f"{__name__}.{milestone}":
            raise GenError(f"no checks for milestone {milestone}") from e
        raise
