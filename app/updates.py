# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vérifie la dernière release GitHub (lecture seule, mise en cache, échec silencieux)."""
import os, re, time
import requests
from . import __version__

_CACHE = {"until": 0.0, "data": None}
_TTL_OK, _TTL_FAIL = 6 * 3600, 600          # 60 requêtes/h par IP sans jeton : on reste très en dessous
_REPO = re.compile(r"^https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def _tuple(v):
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", v or "")
    return tuple(map(int, m.groups())) if m else None


def _latest():
    if os.getenv("UPDATE_CHECK", "true").strip().lower() == "false":
        return None
    m = _REPO.match(os.getenv("SOURCE_URL", ""))
    if not m:
        return None
    if _CACHE["until"] > time.time():
        return _CACHE["data"]
    data = None
    try:
        r = requests.get(f"https://api.github.com/repos/{m.group(1)}/releases/latest", timeout=3,
                         headers={"Accept": "application/vnd.github+json", "User-Agent": "MenuFamille"})
        if r.ok:
            j = r.json()
            tag, url = j.get("tag_name"), str(j.get("html_url", ""))
            if _tuple(tag) and url.startswith("https://github.com/"):
                data = {"tag": tag, "url": url}
    except (requests.RequestException, ValueError):
        pass
    _CACHE["until"] = time.time() + (_TTL_OK if data else _TTL_FAIL)
    _CACHE["data"] = data
    return data


def update_info():
    """{tag, url} si une release plus récente que la version en cours existe, sinon None."""
    cur, rel = _tuple(__version__), _latest()
    if not cur or not rel or _tuple(rel["tag"]) <= cur:
        return None
    return rel