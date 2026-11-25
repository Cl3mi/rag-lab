from lab.flatted import parse


def test_parse_resolves_string_references_and_cycles():
    # flatted.stringify({a: "x", b: [1, "x"], self: <root>})
    root = parse('[{"a":"1","b":"2","self":"0"},"x",[1,"1"]]')
    assert root["a"] == "x"
    assert root["b"] == [1, "x"]
    assert root["self"] is root
