"""Photo descriptions from a vision model in Ollama on this machine (ADR 0013).

A photo must never leave the machine, and Ollama serves cloud models through the same local API.
So before every photo: the endpoint must be this machine, and the model must be in Ollama's list
without a remote host. If either cannot be confirmed, nothing is sent.
"""

from __future__ import annotations

import base64
import json
import re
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
- caption: szkic opisu posta na Instagram po polsku, 1-3 zdania, naturalny ton, bez hashtagów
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


def _names(caption: str, *names: str | None) -> bool:
    """Does the caption use one of the names? Prefix match: Polish inflects them ("Fordem")."""
    return any(
        name is not None and len(name) > 1 and re.search(rf"\b{re.escape(name)}", caption, re.I)
        for name in names
    )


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
        self.check()
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": PROMPT, "images": [base64.b64encode(jpeg).decode()]}
        ]
        d, guessed = self._ask(messages)
        if d.confidence == "low" and _names(d.caption, *guessed):
            # The car was dropped, so the caption must not present the guess as a fact.
            # The image stays in the last message, where every model looks for it.
            retry = {**messages[0], "content": f"{PROMPT}\n\n{NO_NAME}"}
            d2, _ = self._ask([retry])
            if _names(d2.caption, *guessed):
                raise VisionBadAnswer("the caption names a car the model is not sure about")
            d = Description(None, None, "low", d2.caption)
        return d

    def _ask(
        self, messages: list[dict[str, Any]]
    ) -> tuple[Description, tuple[str | None, str | None]]:
        body = self._request(
            "POST",
            "/api/chat",
            json={
                "model": self.model,
                "messages": messages,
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
        if caption is None or confidence not in ("low", "medium", "high"):
            raise VisionBadAnswer("the model did not answer in the expected format")
        if not visible:
            return Description(None, None, None, caption), (None, None)
        if confidence == "low" or make is None:
            return Description(None, None, "low", caption), (make, model)
        return Description(make, model, cast(Confidence, confidence), caption), (make, model)
