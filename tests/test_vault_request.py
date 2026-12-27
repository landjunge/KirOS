import pytest

from kiros.vault_request import MODELS, make_request


def test_separate_owner_request():
    request = make_request(MODELS[0], "hello")
    assert set(request) == {"version", "id", "model", "prompt"}
    assert request["version"] == "kiros-cli-owner-v1"
    assert request["id"] != make_request(MODELS[0], "hello")["id"]
    assert request["prompt"] == "hello"


@pytest.mark.parametrize("prompt", ["", " ", "a" * 4097, "\x00"])
def test_prompt_restrictions(prompt):
    with pytest.raises(ValueError):
        make_request(MODELS[0], prompt)


def test_housekeeper_not_reused():
    with pytest.raises(ValueError):
        make_request("deepseek/deepseek-v4.1-flash", "hello")
