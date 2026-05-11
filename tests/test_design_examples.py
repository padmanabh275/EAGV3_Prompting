from src.design_examples import EXAMPLE_PROJECTS, examples_payload


def test_five_examples():
    assert len(EXAMPLE_PROJECTS) == 5
    for ex in EXAMPLE_PROJECTS:
        assert "title" in ex and "goal" in ex
        assert len(ex["goal"]) >= 20


def test_examples_payload_shape():
    p = examples_payload()
    assert "examples" in p
    assert len(p["examples"]) == 5
