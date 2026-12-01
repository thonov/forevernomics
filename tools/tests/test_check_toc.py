from pathlib import Path

from check_toc import check, parse_toc

GOOD = (
    "## Interface: 16001\n## Version: 0.1.0\n"
    "## SavedVariables: ForevernomicsDB\n"
    "## SavedVariablesPerCharacter: ForevernomicsChar\n"
)


def make_repo(tmp_path, toc_body=None, files=("Core/A.lua",), header=GOOD):
    if toc_body is None:
        toc_body = "".join(f.replace("/", "\\") + "\n" for f in files)
    (tmp_path / "Forevernomics.toc").write_bytes((header + toc_body).encode("ascii"))
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("-- x\n")
    return tmp_path


def test_parse_toc_reads_directives_and_files():
    assert parse_toc("## Interface: 16001\n# c\nCore\\A.lua\n") == (
        {"Interface": "16001"},
        ["Core/A.lua"],
    )


def test_missing_listed_file(tmp_path):
    make_repo(tmp_path, files=("Core/A.lua",))
    (tmp_path / "Forevernomics.toc").write_bytes(
        (GOOD + "Core\\A.lua\nCore\\B.lua\n").encode("ascii")
    )
    assert "listed but missing: Core/B.lua" in check(tmp_path)


def test_unlisted_lua_file(tmp_path):
    make_repo(tmp_path, files=("Core/A.lua", "Core/C.lua"), toc_body="Core\\A.lua\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "x_spec.lua").write_text("-- x\n")
    errors = check(tmp_path)
    assert "not in toc: Core/C.lua" in errors
    assert not any("x_spec" in e for e in errors)


def test_duplicate_entry(tmp_path):
    make_repo(tmp_path, files=("Core/A.lua",), toc_body="Core\\A.lua\nCore\\A.lua\n")
    assert "listed twice: Core/A.lua" in check(tmp_path)


def test_init_must_be_last(tmp_path):
    make_repo(
        tmp_path,
        files=("Core/Init.lua", "Core/A.lua"),
        toc_body="Core\\Init.lua\nCore\\A.lua\n",
    )
    assert "Core/Init.lua must be the last file" in check(tmp_path)


def test_required_directives(tmp_path):
    make_repo(
        tmp_path,
        header="## Interface: 11507\n## SavedVariables: ForevernomicsDB\n"
        "## SavedVariablesPerCharacter: ForevernomicsChar\n",
    )
    errors = check(tmp_path)
    assert "missing directive: Version" in errors
    assert "wrong directive: Interface=11507 (expected 16001)" in errors


def test_non_ascii(tmp_path):
    make_repo(tmp_path)
    (tmp_path / "Forevernomics.toc").write_bytes(
        (GOOD + "# caf\u00e9\nCore\\A.lua\n").encode("utf-8")
    )
    assert "non-ASCII toc" in check(tmp_path)


def test_data_meta_first(tmp_path):
    make_repo(
        tmp_path,
        files=("Data/Crates.lua", "Data/Meta.lua"),
        toc_body="Data\\Crates.lua\nData\\Meta.lua\n",
    )
    assert "Data/Meta.lua must be the first Data file" in check(tmp_path)


def test_data_overrides_last(tmp_path):
    make_repo(
        tmp_path,
        files=("Data/Overrides.lua", "Data/Fees.lua"),
        toc_body="Data\\Overrides.lua\nData\\Fees.lua\n",
    )
    assert "Data/Overrides.lua must be the last Data file" in check(tmp_path)


def test_repo_toc_is_clean():
    assert check(Path(__file__).resolve().parents[2]) == []
