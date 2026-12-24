"""
web_collect.py -- OPTIONAL web source collection (Phase 3, human-in-the-loop).

OFF by default. Enabled only when the "web" setting is on (or INDICE_WEB=1) AND a
provider API key is set. The offline core never calls a provider unless a search is
actually requested.

Providers (auto-selected by whichever key is present):
  * Exa     -> EXA_API_KEY      (https://api.exa.ai/search)
  * Tavily  -> TAVILY_API_KEY   (https://api.tavily.com/search)
A key comes from its environment variable first, else this machine's keyring (service
"indice", entry name "exa"/"tavily"). Keys are never written to an Indice file, never
returned and never logged. They are managed in the UI (Réglages).

Flow:
  search(subject, query) -> list[candidate dicts]      (discovery, no download)
  fetch_text(url)        -> rough deterministic text    (used by the collect step)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
import ipaddress
import socket
from typing import Any, Dict, List
from urllib.parse import urlparse

_TIMEOUT = 20
_MAX_PAGE_BYTES = 5 * 1024 * 1024  # cap on a downloaded page
_KEYRING_SERVICE = "indice"
_PROVIDERS = ("exa", "tavily")
_MAX_KEY_LEN = 200  # cap stored key length


class WebCollectError(RuntimeError):
    """Operator-facing error (disabled / missing key / provider failure)."""


def _keyring():
    """Return the keyring module, or None if it is not installed."""
    try:
        import keyring
        return keyring
    except Exception:
        return None


def _env_key(provider: str) -> str:
    return os.environ.get(provider.upper() + "_API_KEY", "")


def _stored_key(provider: str) -> str:
    """Resolve a provider key: environment variable first, then this machine's keyring."""
    env = _env_key(provider)
    if env:
        return env
    kr = _keyring()
    if kr is not None:
        try:
            return kr.get_password(_KEYRING_SERVICE, provider) or ""
        except Exception:
            return ""
    return ""


def _validate_provider(provider: str) -> str:
    if provider not in _PROVIDERS:
        raise WebCollectError("Fournisseur inconnu (exa ou tavily).")
    return provider


def key_status() -> Dict[str, bool]:
    """Report whether the keyring is usable and whether each provider has a key.
    Never exposes a key value."""
    return {
        "keyring": _keyring() is not None,
        "exa": bool(_stored_key("exa")),
        "tavily": bool(_stored_key("tavily")),
    }


def set_key(provider: str, key: str) -> None:
    """Store an API key in this machine's keyring (never in an Indice file)."""
    _validate_provider(provider)
    key = (key or "").strip()[:_MAX_KEY_LEN]
    if not key:
        raise WebCollectError("Clé vide.")
    kr = _keyring()
    if kr is None:
        raise WebCollectError("Trousseau indisponible : impossible d'enregistrer la clé.")
    kr.set_password(_KEYRING_SERVICE, provider, key)


def clear_key(provider: str) -> None:
    """Remove a stored API key from this machine's keyring."""
    _validate_provider(provider)
    kr = _keyring()
    if kr is None:
        return
    try:
        kr.delete_password(_KEYRING_SERVICE, provider)
    except Exception:
        pass  # already absent


def _enabled() -> bool:
    if os.environ.get("INDICE_WEB", "0") == "1":
        return True
    try:
        from . import db
        return bool(db.get_settings().get("web"))
    except Exception:
        return False


def _provider():
    """Return (name, api_key) or raise an operator-facing error."""
    if not _enabled():
        raise WebCollectError("Recherche web désactivée : activez-la dans Réglages.")
    exa = _stored_key("exa")
    if exa:
        return "exa", exa
    tavily = _stored_key("tavily")
    if tavily:
        return "tavily", tavily
    raise WebCollectError("Aucune clé de recherche : ajoutez une clé Exa ou Tavily dans Réglages.")


def _host(url: str) -> str:
    try:
        return (urlparse(url or "").netloc or "").replace("www.", "")
    except Exception:
        return ""


def _post_json(url: str, payload: dict, headers: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _candidate(type_: str, title: str, url: str, author: str,
               platform: str, date: str, preview: str) -> Dict[str, Any]:
    cid = hashlib.sha1((url or title or "").encode("utf-8")).hexdigest()[:12]
    return {
        "id": cid, "type": type_, "title": title or url or "(sans titre)",
        "url": url or "", "author": author or "", "platform": platform or _host(url),
        "published_date": (date or "")[:10], "preview": (preview or "").strip()[:400],
        "orientation": "unknown",
    }


def _search_exa(key: str, subject: str, query: str) -> List[Dict[str, Any]]:
    q = (subject + " " + query).strip()
    out = _post_json(
        "https://api.exa.ai/search",
        {"query": q, "numResults": 15, "type": "auto",
         "contents": {"text": {"maxCharacters": 600}}},
        {"Content-Type": "application/json", "x-api-key": key},
    )
    return [_candidate("article", r.get("title"), r.get("url"), r.get("author"),
                       _host(r.get("url")), r.get("publishedDate"), r.get("text"))
            for r in out.get("results", [])]


def _search_tavily(key: str, subject: str, query: str) -> List[Dict[str, Any]]:
    q = (subject + " " + query).strip()
    out = _post_json(
        "https://api.tavily.com/search",
        {"api_key": key, "query": q, "max_results": 15, "search_depth": "advanced"},
        {"Content-Type": "application/json"},
    )
    return [_candidate("article", r.get("title"), r.get("url"), "",
                       _host(r.get("url")), r.get("published_date"), r.get("content"))
            for r in out.get("results", [])]


def search(subject: str, query: str) -> List[Dict[str, Any]]:
    name, key = _provider()
    try:
        return _search_exa(key, subject, query) if name == "exa" \
            else _search_tavily(key, subject, query)
    except urllib.error.HTTPError as e:
        raise WebCollectError("%s : HTTP %s (cle ou quota ?)" % (name, e.code))
    except urllib.error.URLError as e:
        raise WebCollectError("%s : reseau indisponible (%s)" % (name, e.reason))


def _strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = re.sub(r"&[a-z#0-9]+;", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _is_public_host(host: str) -> bool:
    """Reject internal/private/loopback targets (basic SSRF guard)."""
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def _check_public_url(url: str) -> None:
    """Raise unless the URL is http(s) and points to a public host."""
    p = urlparse(url or "")
    if p.scheme not in ("http", "https"):
        raise WebCollectError("URL non supportee (http/https uniquement).")
    if not _is_public_host(p.hostname or ""):
        raise WebCollectError("Hote interne/prive bloque.")


class _PublicRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-check every redirect target, so a public page cannot bounce to a private host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_PublicRedirectHandler)


def fetch_text(url: str) -> str:
    """Download a page and return a rough text extraction (deterministic, no LLM)."""
    _check_public_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Indice/0.3"})
    with _OPENER.open(req, timeout=_TIMEOUT) as r:
        data = r.read(_MAX_PAGE_BYTES + 1)
    if len(data) > _MAX_PAGE_BYTES:
        raise WebCollectError("Page trop volumineuse (max %d Mo)." % (_MAX_PAGE_BYTES // (1024 * 1024)))
    return _strip_html(data.decode("utf-8", "ignore"))
