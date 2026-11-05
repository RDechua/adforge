from adforge.ids import config_hash, md5_id


def test_md5_id_is_stable_and_separates_parts():
    assert md5_id("run", "p1", 0) == md5_id("run", "p1", 0)
    assert md5_id("1", "23") != md5_id("12", "3")


def test_config_hash_ignores_key_order():
    assert config_hash({"a": 1, "b": {"c": 2, "d": 3}}) == config_hash({"b": {"d": 3, "c": 2}, "a": 1})
    assert config_hash({"a": 1}) != config_hash({"a": 2})
