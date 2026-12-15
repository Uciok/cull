"""The Ollama client against a fake server. The fake records every request it receives."""

import base64
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from cull.vision import Description, VisionBadAnswer, VisionClient, VisionUnavailable

URL = "http://host.docker.internal:11434"
JPEG = b"\xff\xd8fake"
LOCAL = {"name": "eye:4b", "model": "eye:4b"}


def _answer(**over: Any) -> dict[str, Any]:
    base = {"car_visible": True, "make": "Porsche", "model": "911", "confidence": "high",
            "caption": "Wieczorne światło i klasyczna linia Porsche 911."}  # fmt: skip
    return {**base, **over}


class FakeOllama:
    def __init__(self, *answers: Any, models: list[dict[str, Any]] | None = None) -> None:
        self.answers = list(answers)
        self.models = [LOCAL] if models is None else models
        self.requests: list[httpx2.Request] = []

    @property
    def chats(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests if r.url.path == "/api/chat"]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.path == "/api/tags":
            return httpx2.Response(200, json={"models": self.models})
        answer = self.answers.pop(0)
        content = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx2.Response(200, json={"message": {"content": content}, "done": True})


def _client(
    handler: Callable[[httpx2.Request], httpx2.Response], url: str = URL, model: str = "eye:4b"
) -> VisionClient:
    return VisionClient(url, model, transport=httpx2.MockTransport(handler))


def test_describe_returns_car_and_caption() -> None:
    fake = FakeOllama(_answer())
    d = _client(fake).describe(JPEG)
    assert d == Description("Porsche", "911", "high", _answer()["caption"])
    (chat,) = fake.chats
    assert chat["model"] == "eye:4b"
    assert chat["stream"] is False and chat["keep_alive"] == "2m"
    assert chat["think"] is False
    assert chat["format"]["type"] == "object"
    assert chat["messages"][-1]["images"] == [base64.b64encode(JPEG).decode()]


@pytest.mark.parametrize(
    "url",
    ["http://192.168.1.5:11434", "https://ollama.com", "http://localhost.evil.example:11434",
     "http://localhost@evil.example", "not a url"],
)  # fmt: skip
def test_rejects_non_local_endpoint(url: str) -> None:
    fake = FakeOllama(_answer())
    with pytest.raises(VisionUnavailable, match="local"):
        _client(fake, url=url).describe(JPEG)
    assert fake.requests == []


@pytest.mark.parametrize("url", ["http://localhost:11434", "http://127.0.0.1:11434/", URL])
def test_accepts_this_machine(url: str) -> None:
    assert _client(FakeOllama(_answer()), url=url).describe(JPEG).make == "Porsche"


@pytest.mark.parametrize(
    "extra", [{"remote_host": "https://ollama.com"}, {"remote_model": "eye:235b"}]
)
def test_rejects_cloud_model(extra: dict[str, str]) -> None:
    fake = FakeOllama(_answer(), models=[{**LOCAL, **extra}])
    with pytest.raises(VisionUnavailable, match="cloud"):
        _client(fake).describe(JPEG)
    assert fake.chats == []


def test_model_swapped_for_a_cloud_one_between_photos() -> None:
    fake = FakeOllama(_answer(), _answer())
    client = _client(fake)
    client.describe(JPEG)
    fake.models = [{**LOCAL, "remote_host": "https://ollama.com"}]
    with pytest.raises(VisionUnavailable):
        client.describe(JPEG)
    assert len(fake.chats) == 1


def test_rejects_missing_model() -> None:
    fake = FakeOllama(models=[{"name": "eye:9b"}])
    with pytest.raises(VisionUnavailable, match="ollama pull eye:4b"):
        _client(fake).describe(JPEG)
    assert fake.chats == []


def test_name_without_a_tag_means_latest() -> None:
    fake = FakeOllama(_answer(), models=[{"name": "eye:latest"}])
    assert _client(fake, model="eye").describe(JPEG).model == "911"


def test_unreachable_is_unavailable() -> None:
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    with pytest.raises(VisionUnavailable, match="not running"):
        _client(down).check()


def test_unreadable_model_list_sends_nothing() -> None:
    seen: list[str] = []

    def odd(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        return httpx2.Response(200, text="<html>not ollama</html>")

    with pytest.raises(VisionUnavailable):
        _client(odd).describe(JPEG)
    assert seen == ["/api/tags"]


def test_redirects_are_not_followed() -> None:
    hosts: list[str] = []

    def redirect(request: httpx2.Request) -> httpx2.Response:
        hosts.append(request.url.host)
        if request.url.path == "/api/tags":
            return httpx2.Response(200, json={"models": [LOCAL]})
        return httpx2.Response(307, headers={"location": "https://evil.example/api/chat"})

    with pytest.raises(VisionUnavailable):
        _client(redirect).describe(JPEG)
    assert set(hosts) == {"host.docker.internal"}


def test_ignores_proxy_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """A system proxy would carry the photo off the machine."""
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    assert VisionClient(URL, "eye:4b")._http.trust_env is False


def test_low_confidence_drops_the_car() -> None:
    fake = FakeOllama(_answer(confidence="low", caption="Sportowe auto o zmierzchu."))
    d = _client(fake).describe(JPEG)
    assert (d.make, d.model, d.confidence) == (None, None, "low")
    assert len(fake.chats) == 1


def test_caption_naming_a_dropped_car_is_asked_again_once() -> None:
    fake = FakeOllama(
        _answer(confidence="low"), _answer(confidence="low", caption="Sportowe auto o zmierzchu.")
    )
    d = _client(fake).describe(JPEG)
    assert d.caption == "Sportowe auto o zmierzchu." and d.make is None
    assert len(fake.chats) == 2


def test_caption_still_naming_the_dropped_car_is_refused() -> None:
    fake = FakeOllama(*[_answer(confidence="low", caption="PORSCHE o zmierzchu")] * 2)
    with pytest.raises(VisionBadAnswer):
        _client(fake).describe(JPEG)
    assert len(fake.chats) == 2


def test_no_car() -> None:
    fake = FakeOllama(_answer(car_visible=False, make=None, model=None, caption="Para na plaży."))
    assert _client(fake).describe(JPEG) == Description(None, None, None, "Para na plaży.")


def test_confident_without_a_make_is_not_a_car_we_know() -> None:
    fake = FakeOllama(_answer(make=" ", model=None, caption="Auto w deszczu."))
    d = _client(fake).describe(JPEG)
    assert (d.make, d.model, d.confidence) == (None, None, "low")


@pytest.mark.parametrize(
    "bad", ["{not json", "[]", {"car_visible": True}, _answer(caption="  "),
            _answer(confidence="certain")],
)  # fmt: skip
def test_bad_answers(bad: Any) -> None:
    with pytest.raises(VisionBadAnswer):
        _client(FakeOllama(bad)).describe(JPEG)


def test_model_swapped_for_a_cloud_one_between_the_two_questions() -> None:
    """The follow-up sends the photo again, so it needs the guard again."""
    fake = FakeOllama(_answer(confidence="low"), _answer(confidence="low", caption="Auto."))

    def swap(request: httpx2.Request) -> httpx2.Response:
        response = fake(request)
        if request.url.path == "/api/chat":
            fake.models = [{**LOCAL, "remote_host": "https://ollama.com"}]
        return response

    with pytest.raises(VisionUnavailable, match="cloud"):
        _client(swap).describe(JPEG)
    assert len(fake.chats) == 1


@pytest.mark.parametrize("name", ["eye:cloud", "eye:235b-cloud"])
def test_rejects_cloud_names_even_without_a_remote_host(name: str) -> None:
    fake = FakeOllama(_answer(), models=[{"name": name}])
    with pytest.raises(VisionUnavailable, match="cloud"):
        _client(fake, model=name).describe(JPEG)
    assert fake.requests == []


@pytest.mark.parametrize(
    ("make", "model", "caption"),
    [
        ("Toyota", "Supra", "Z Toyotą na torze."), ("Honda", None, "Wnętrze Hondy."),
        ("Škoda", None, "Skodą przez miasto."), ("Mercedes-Benz", None, "Nowy Mercedes nocą."),
        ("Ford", None, "Fordem przez las."), ("Kia", None, "Spacer z Kią."),
        ("Fiat", "Multipla", "Multiplą na piknik."), ("BMW", "M3", "Czerwone M3 na rampie."),
    ],
)  # fmt: skip
def test_inflected_names_of_a_dropped_car_are_noticed(
    make: str, model: str | None, caption: str
) -> None:
    fake = FakeOllama(
        _answer(confidence="low", make=make, model=model, caption=caption),
        _answer(confidence="low", caption="Auto na ulicy."),
    )
    assert _client(fake).describe(JPEG).caption == "Auto na ulicy."
    assert len(fake.chats) == 2


def test_ordinary_words_are_not_car_names() -> None:
    caption = "Kilka kierunkowskazów i fort nad rzeką."
    for make in ("Kia", "Ford"):
        fake = FakeOllama(_answer(confidence="low", make=make, model=None, caption=caption))
        assert _client(fake).describe(JPEG).caption == caption


def test_followup_naming_another_car_is_refused() -> None:
    fake = FakeOllama(
        _answer(confidence="low"),
        _answer(confidence="low", make="Audi", model="R8", caption="Audi R8 na ulicy."),
    )
    with pytest.raises(VisionBadAnswer):
        _client(fake).describe(JPEG)


@pytest.mark.parametrize(
    ("caption", "expected"),
    [
        ("Porsche o zmierzchu. Światło rysuje linię nadwozia!", "Porsche o zmierzchu."),
        ("Czy to nie piękne? Klasyka w deszczu.", "Czy to nie piękne?"),
        ("Rampa w Poznaniu, np. dla aut z lat 80., tuż przed startem", None),
        ("Auto z ok. 1965 r. w słońcu. Drugie zdanie.", "Auto z ok. 1965 r. w słońcu."),
        ("Jedno zdanie bez kropki", None),
    ],
)  # fmt: skip
def test_caption_is_one_sentence(caption: str, expected: str | None) -> None:
    fake = FakeOllama(_answer(caption=caption))
    assert _client(fake).describe(JPEG).caption == (expected or caption)
    assert "jedno zdanie" in fake.chats[0]["messages"][-1]["content"]
