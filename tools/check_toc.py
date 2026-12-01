"""Consistency checks for Forevernomics.toc. Reads files only; standard library only."""
import re
import sys
from pathlib import Path

DIRECTIVE = re.compile(r"^##\s*(\w+)\s*:\s*(.*)$")
EXPECTED = {
    "Interface": "16001",
    "SavedVariables": "ForevernomicsDB",
    "SavedVariablesPerCharacter": "ForevernomicsChar",
}
REQUIRED = ("Interface", "Version", "SavedVariables", "SavedVariablesPerCharacter")
CODE_DIRS = ("Core", "Data", "Market", "Providers", "Valuation", "Modules", "UI")
INIT = "Core/Init.lua"


def parse_toc(text):
    directives = {}
    files = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = DIRECTIVE.match(line)
        if m:
            directives[m.group(1)] = m.group(2).strip()
        elif not line.startswith("#"):
            files.append(line.replace("\\", "/"))
    return directives, files


def check(root):
    root = Path(root)
    errors = []
    raw = (root / "Forevernomics.toc").read_bytes()
    if any(b > 0x7F for b in raw):
        errors.append("non-ASCII toc")
    directives, files = parse_toc(raw.decode("ascii", errors="replace"))

    seen = set()
    for f in files:
        if f in seen:
            errors.append("listed twice: " + f)
        seen.add(f)
        if not (root / f).is_file():
            errors.append("listed but missing: " + f)

    for d in CODE_DIRS:
        base = root / d
        if base.is_dir():
            for p in sorted(base.rglob("*.lua")):
                rel = p.relative_to(root).as_posix()
                if rel not in seen:
                    errors.append("not in toc: " + rel)

    if INIT in files and files[-1] != INIT:
        errors.append("Core/Init.lua must be the last file")

    data_files = [f for f in files if f.startswith("Data/")]
    if "Data/Meta.lua" in data_files and data_files[0] != "Data/Meta.lua":
        errors.append("Data/Meta.lua must be the first Data file")
    if "Data/Overrides.lua" in data_files and data_files[-1] != "Data/Overrides.lua":
        errors.append("Data/Overrides.lua must be the last Data file")

    for name in REQUIRED:
        if name not in directives:
            errors.append("missing directive: " + name)
    for name, want in EXPECTED.items():
        if name in directives and directives[name] != want:
            errors.append("wrong directive: %s=%s (expected %s)" % (name, directives[name], want))
    return errors


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]) if args else Path(__file__).resolve().parents[1]
    errors = check(root)
    for e in errors:
        print(e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
