"""Test-only builders for helper records and a fake WTF folder."""
from pathlib import Path

from gendata.ingest.evidence import str_keys
from gendata.luaemit import lua_inline


def _drop_none(v):
    if isinstance(v, dict):
        return {k: _drop_none(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_drop_none(x) for x in v]
    return v


def record(kind, data, *, t=1000, n=1, session=None, build="1.60.1.fixture", faction="Horde"):
    s = t if session is None else session
    return {"id": f"{s}-{n}", "session": s, "kind": kind, "t": t, "char": "Thon", "realm": "Realm",
            "faction": faction, "build": build, "data": _drop_none(str_keys(data))}


def error(msg, stack="", *, t=1000, n=1, session=None, count=1, build="1.60.1.fixture"):
    s = t if session is None else session
    id_ = f"{s}-e{n}"
    return {"key": f"err|{id_}", "id": id_, "session": s, "kind": "error", "t": t, "build": build,
            "char": None, "realm": None, "faction": None,
            "data": {"msg": msg, "stack": stack, "count": count}}


def make_wtf(root, records=(), errors=(), probe_runs=(), char="Thon", realm="Realm"):
    wtf = Path(root) / "WTF"
    acc = wtf / "Account" / "ACC"
    sv = acc / "SavedVariables"
    sv.mkdir(parents=True, exist_ok=True)
    db = {"schema": 1, "records": [{k: v for k, v in r.items() if k != "key"} for r in records],
          "errors": list(errors)}
    (sv / "!ForevernomicsDev.lua").write_text(
        "ForevernomicsDevDB = " + lua_inline(db) + "\n", encoding="utf-8", newline="\n")
    csv = acc / realm / char / "SavedVariables"
    csv.mkdir(parents=True, exist_ok=True)
    (csv / "Forevernomics.lua").write_text(
        "ForevernomicsChar = " + lua_inline({"probeLog": list(probe_runs)}) + "\n",
        encoding="utf-8", newline="\n")
    return wtf
