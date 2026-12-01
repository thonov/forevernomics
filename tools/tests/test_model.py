from gendata.model import make_path


def test_make_path():
    assert make_path("Crates", 248690, "favor") == "Crates.248690.favor"
    assert make_path("Recipes", 22331) == "Recipes.22331"
    assert make_path("Rewards", "Artisan", "pouchCopper") == "Rewards.Artisan.pouchCopper"
