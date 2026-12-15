"""Photo descriptions from a vision model in Ollama on this machine (ADR 0013).

A photo must never leave the machine, and Ollama serves cloud models through the same local API.
So before every photo: the endpoint must be this machine, and the model must be in Ollama's list
without a remote host. If either cannot be confirmed, nothing is sent.
"""

from __future__ import annotations

import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import urlsplit

import httpx2

Confidence = Literal["low", "medium", "high"]

LOCAL_HOSTS = {"localhost", "127.0.0.1", "host.docker.internal"}
CHECK_TIMEOUT_S, CHAT_TIMEOUT_S = 3.0, 180.0
KEEP_ALIVE = "2m"  # then Ollama frees the memory

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "car_visible": {"type": "boolean"},
        "make": {"type": ["string", "null"]},
        "model": {"type": ["string", "null"]},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "caption": {"type": "string"},
    },
    "required": ["car_visible", "make", "model", "confidence", "caption"],
}

PROMPT = """\
Opisujesz zdjęcie fotografa. Odpowiedz wyłącznie obiektem JSON.

- car_visible: czy samochód jest ważną częścią zdjęcia.
- make, model: marka i model samochodu albo null. Podaj je tylko wtedy, gdy wynikają z tego, co
  widać: znaczka, napisu, charakterystycznej bryły.
- confidence: high, gdy znaczek lub napis jest czytelny; medium, gdy rozpoznajesz bryłę;
  low, gdy zgadujesz.
- caption: szkic opisu posta na Instagram po polsku, jedno zdanie, naturalny ton, bez hashtagów
  i emoji. Pisz tylko o tym, co widać, i nie wspominaj o tym, czego na zdjęciu nie ma.
  Nie wymyślaj miejsc, dat, nazwisk ani danych technicznych."""

NO_NAME = """\
Nie ma pewności, jaki to samochód. Napisz caption jeszcze raz, bez marki i modelu. Użyj ogólnego
słowa, np. "auto"."""


class VisionUnavailable(RuntimeError):
    """Descriptions cannot run now: not local, not running, or the model is missing."""


class VisionBadAnswer(RuntimeError):
    """The model answered, but not with a usable description."""


@dataclass(frozen=True)
class Description:
    make: str | None
    model: str | None
    confidence: Confidence | None  # None: no car in the photo
    caption: str


def _clean(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _fold(text: str) -> str:
    """Lower case without diacritics, so "Škodą" and "skoda" compare equal."""
    plain = unicodedata.normalize("NFKD", text.lower().replace("ł", "l"))
    return "".join(c for c in plain if not unicodedata.combining(c))


def _pattern(word: str) -> str:
    """Matches the word and its Polish case endings: Toyota, Toyotą; Ford, Fordem."""
    stem = word[:-1] if len(word) > 2 and word[-1] in "aeiouy" else word
    if len(stem) > 2:
        return rf"\b{re.escape(stem)}\w{{0,4}}\b"
    ending = "[aeiouy]{1,2}" if stem != word else ""  # short stems ("Ki-a") match too much
    return rf"\b{re.escape(stem)}{ending}\b"


def _names(caption: str, names: list[str | None]) -> bool:
    """Does the caption use any of the names, or a word of them ("Mercedes" of "Mercedes-Benz")?"""
    text = _fold(caption)
    words = {w for n in names if n for w in re.split(r"[\s\-/]+", _fold(n)) if len(w) > 1}
    return any(re.search(_pattern(w), text) for w in words)


# Abbreviations after which a full stop does not end a Polish sentence ("np. Ford").
_ABBREVIATIONS = {"np", "ok", "r", "tj", "tzw", "ul", "nr", "św", "godz", "wg", "in", "m.in", "dr"}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ\"„])")


def _one_sentence(caption: str) -> str:
    """The first sentence: the photographer wants a one-line draft, even if the model wrote more."""
    for end in _SENTENCE_END.finditer(caption):
        head = caption[: end.start()]
        last_word = head.rstrip(".!?").rsplit(maxsplit=1)[-1].lower()
        if head.endswith(".") and last_word in _ABBREVIATIONS:
            continue
        return head
    return caption


class VisionClient:
    def __init__(self, url: str, model: str, transport: httpx2.BaseTransport | None = None) -> None:
        self.url = url.rstrip("/")
        self.model = model
        # trust_env=False: a system proxy would carry the photo off this machine.
        self._http = httpx2.Client(
            transport=transport, trust_env=False, follow_redirects=False, timeout=CHECK_TIMEOUT_S
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            r = self._http.request(method, f"{self.url}{path}", **kwargs)
        except httpx2.TimeoutException as e:
            raise VisionUnavailable("Ollama did not answer in time") from e
        except httpx2.HTTPError as e:
            raise VisionUnavailable("Ollama is not running") from e
        if r.status_code != 200:
            raise VisionUnavailable(f"Ollama answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as e:
            raise VisionUnavailable("Ollama sent an unreadable answer") from e

    def check(self) -> None:
        """Raise VisionUnavailable unless the model is here and runs on this machine."""
        try:
            parts = urlsplit(self.url)
            local = parts.scheme == "http" and parts.hostname in LOCAL_HOSTS
        except ValueError:
            local = False
        if not local:
            raise VisionUnavailable("CULL_VISION_URL must be a local address: photos stay here")
        if re.search(r"[:\-]cloud$", self.model):
            raise VisionUnavailable(f"{self.model} is a cloud model: photos stay on this machine")
        body = self._request("GET", "/api/tags")
        listed = body.get("models") if isinstance(body, dict) else None
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        entry = next(
            (m for m in listed or [] if isinstance(m, dict) and m.get("name") == wanted), None
        )
        if entry is None:
            raise VisionUnavailable(f"model not installed, run: ollama pull {self.model}")
        if entry.get("remote_host") or entry.get("remote_model"):
            raise VisionUnavailable(f"{self.model} is a cloud model: photos stay on this machine")

    def describe(self, jpeg: bytes) -> Description:
        image = base64.b64encode(jpeg).decode()
        d, guessed = self._ask(PROMPT, image)
        if d.confidence != "low" or not _names(d.caption, guessed):
            return d
        # The car was dropped, so the caption must not present the guess as a fact.
        second, guessed_again = self._ask(f"{PROMPT}\n\n{NO_NAME}", image)
        if _names(second.caption, [*guessed, *guessed_again]):
            raise VisionBadAnswer("the caption names a car the model is not sure about")
        return Description(None, None, "low", second.caption)

    def _ask(self, prompt: str, image: str) -> tuple[Description, list[str | None]]:
        """One question about the photo; returns the answer and the names the model gave."""
        self.check()  # before every single time the photo is sent
        body = self._request(
            "POST",
            "/api/chat",
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": prompt, "images": [image]}],
                "stream": False,
                "think": False,  # newer models reason at length by default; not needed here
                "format": ANSWER_SCHEMA,
                "keep_alive": KEEP_ALIVE,
                "options": {"temperature": 0.2},
            },
            timeout=CHAT_TIMEOUT_S,
        )
        try:
            answer = json.loads(body["message"]["content"])
            visible, confidence = answer["car_visible"], answer["confidence"]
            make, model = _clean(answer["make"]), _clean(answer["model"])
            caption = _clean(answer["caption"])
        except (KeyError, TypeError, ValueError) as e:
            raise VisionBadAnswer("the model did not answer in the expected format") from e
        caption = _one_sentence(caption) if caption else caption
        if caption is None or confidence not in ("low", "medium", "high"):
            raise VisionBadAnswer("the model did not answer in the expected format")
        if not visible:
            return Description(None, None, None, caption), []
        if confidence == "low" or make is None:
            return Description(None, None, "low", caption), [make, model]
        return Description(make, model, cast(Confidence, confidence), caption), [make, model]
