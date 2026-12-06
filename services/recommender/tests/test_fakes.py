from app.clients import Preferable
from tests.conftest import Fakes, _FakeProfileClient


def _weights(fakes: Fakes) -> dict[tuple[str, str], float]:
    return {(p.type, p.value): p.weight for p in fakes.profile.preferables}


def test_fake_create_order_raises_weights_like_profile():
    fakes = Fakes()
    client = _FakeProfileClient(fakes)
    client.create_order(7, 3, ["cuisine:thai", "cuisine:thai", "weight:light"])
    assert _weights(fakes) == {
        ("tag", "cuisine:thai"): 0.25,
        ("tag", "weight:light"): 0.25,
        ("restaurant", "3"): 0.25,
    }


def test_fake_create_order_caps_at_two():
    fakes = Fakes()
    client = _FakeProfileClient(fakes)
    ids = [client.create_order(7, 3, ["cuisine:thai"]) for _ in range(9)]
    assert ids == list(range(1, 10))
    assert _weights(fakes) == {("tag", "cuisine:thai"): 2.0, ("restaurant", "3"): 2.0}


def test_fake_create_order_never_lowers_a_higher_weight():
    fakes = Fakes()
    fakes.profile.preferables.append(Preferable(type="tag", value="cuisine:thai", weight=5.0))
    _FakeProfileClient(fakes).create_order(7, 3, ["cuisine:thai"])
    assert _weights(fakes)[("tag", "cuisine:thai")] == 5.0
