"""UI translations. English text is the key; German translations live in app/translations_de.py."""

from collections.abc import Callable

from starlette.requests import Request

from app.translations_de import DE

LANGUAGES = {"de": "Deutsch", "en": "English"}


def detect_language(request: Request) -> str:
    cookie = request.cookies.get("lang")
    if cookie in LANGUAGES:
        return cookie
    for part in request.headers.get("accept-language", "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in LANGUAGES:
            return code
    return "en"


def translator(lang: str) -> Callable[..., str]:
    def _(text: str, **kwargs) -> str:
        out = DE.get(text, text) if lang == "de" else text
        return out.format(**kwargs) if kwargs else out

    return _
