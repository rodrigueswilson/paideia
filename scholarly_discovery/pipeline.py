"""Candidate discovery across documented scholarly APIs.

Only public query terms and bibliographic metadata are sent. No source full text,
abstract, credential, or Zotero item is written to the output.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


USER_AGENT = "Paideia scholarly discovery/0.1"


class ProviderError(RuntimeError):
    pass


def read_secret(name, env_file=None):
    """Read one named setting without loading or copying an entire env file."""
    if name in os.environ:
        return os.environ[name].strip()
    if env_file is None:
        return ""
    path = Path(env_file)
    if not path.is_file():
        raise FileNotFoundError(path)
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return ""


def normalize_doi(value):
    value = (value or "").strip().lower()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value)
    return value or None


def normalize_title(value):
    return " ".join(re.findall(r"\w+", (value or "").casefold()))


def fetch_json(url, *, headers=None, body=None, method=None, timeout=20):
    request = urllib.request.Request(
        url, data=body, headers={"User-Agent": USER_AGENT, **(headers or {})},
        method=method or ("POST" if body is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Do not include request URL, headers, or response body in error messages.
        raise ProviderError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ProviderError(type(exc).__name__) from None


def _candidate(provider, identifier, title, doi, year, authors, url, oa_url=None):
    return {"provider": provider, "provider_id": str(identifier), "title": title or "",
            "doi": normalize_doi(doi), "year": year, "authors": authors,
            "landing_url": url, "open_access_url": oa_url}


def search_openalex(query, limit=5, api_key="", fetch=fetch_json):
    fields = "id,title,doi,publication_year,authorships,open_access,best_oa_location"
    params = urllib.parse.urlencode({"search": query, "per_page": limit, "select": fields})
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    data = fetch("https://api.openalex.org/works?" + params, headers=headers)
    results = []
    for work in data.get("results", []):
        authors = [a.get("author", {}).get("display_name", "")
                   for a in work.get("authorships", [])][:8]
        oa = work.get("best_oa_location") or {}
        results.append(_candidate("openalex", work.get("id", ""), work.get("title", ""),
                                  work.get("doi"), work.get("publication_year"),
                                  [a for a in authors if a], work.get("id"),
                                  oa.get("landing_page_url") or oa.get("pdf_url")))
    return results


def search_core(query, api_key, limit=5, fetch=fetch_json):
    if not api_key:
        raise ValueError("CORE_API_KEY is required")
    body = json.dumps({"q": query, "limit": limit, "offset": 0}).encode("utf-8")
    data = fetch("https://api.core.ac.uk/v3/search/works",
                 headers={"Authorization": f"Bearer {api_key}",
                          "Content-Type": "application/json"}, body=body)
    results = []
    for work in data.get("results", []):
        authors = [a.get("name", "") if isinstance(a, dict) else str(a)
                   for a in work.get("authors") or []][:8]
        identifier = work.get("id")
        results.append(_candidate("core", identifier, work.get("title", ""),
                                  work.get("doi"), work.get("yearPublished"),
                                  [a for a in authors if a],
                                  f"https://core.ac.uk/works/{identifier}" if identifier else None,
                                  work.get("downloadUrl")))
    return results


def crossref_lookup(doi, fetch=fetch_json):
    """Return minimal DOI metadata, not a claim or quotation check."""
    normalized = normalize_doi(doi)
    if not normalized:
        return None
    url = "https://api.crossref.org/works/" + urllib.parse.quote(normalized, safe="")
    message = fetch(url).get("message", {})
    return {"doi": normalize_doi(message.get("DOI")),
            "title": (message.get("title") or [""])[0],
            "type": message.get("type")}


def merge_candidates(candidates):
    """Group by DOI; use exact normalized title/year only when DOI is absent."""
    merged = {}
    for item in candidates:
        item = {**item, "doi": normalize_doi(item.get("doi"))}
        key = ("doi", item["doi"]) if item["doi"] else (
            "title_year", normalize_title(item["title"]), item["year"])
        if key not in merged:
            merged[key] = {**item, "found_by": [item["provider"]],
                           "provider_ids": {item["provider"]: item["provider_id"]}}
        else:
            existing = merged[key]
            if item["provider"] not in existing["found_by"]:
                existing["found_by"].append(item["provider"])
            existing["provider_ids"][item["provider"]] = item["provider_id"]
            if not existing["open_access_url"] and item["open_access_url"]:
                existing["open_access_url"] = item["open_access_url"]
    return list(merged.values())


def zotero_matches(candidate, api_key, fetch=fetch_json, user_id=None,
                   base_url="https://api.zotero.org"):
    """Read-only title search, followed by exact DOI/title comparison."""
    headers = {"Zotero-API-Version": "3"}
    if api_key:
        headers["Zotero-API-Key"] = api_key
    if user_id is None:
        if not api_key:
            raise ValueError("Web API key or local user ID is required")
        user_id = fetch(base_url.rstrip("/") + "/keys/current", headers=headers)["userID"]
    params = urllib.parse.urlencode({"q": candidate["title"],
                                     "qmode": "titleCreatorYear", "limit": 10,
                                     "format": "json"})
    items = fetch(base_url.rstrip("/") + f"/users/{user_id}/items?" + params,
                  headers=headers)
    matches = []
    for item in items:
        data = item.get("data") or {}
        if data.get("itemType") in {"attachment", "note", "annotation"}:
            continue
        exact_doi = candidate["doi"] and candidate["doi"] == normalize_doi(data.get("DOI"))
        exact_title = normalize_title(candidate["title"]) == normalize_title(data.get("title"))
        if exact_doi or exact_title:
            matches.append({"item_key": item.get("key"),
                            "match_method": "doi" if exact_doi else "title"})
    return matches


def discover(query, *, env_file=None, providers=("openalex", "core"), limit=5,
             check_zotero=False, verify_crossref=False, fetch=fetch_json):
    if not query.strip() or limit < 1 or limit > 20:
        raise ValueError("Provide a public search query and a limit from 1 to 20")
    results, errors = [], {}
    for provider in providers:
        try:
            if provider == "openalex":
                results.extend(search_openalex(query, limit,
                    read_secret("OPENALEX_API_KEY", env_file), fetch))
            elif provider == "core":
                results.extend(search_core(query, read_secret("CORE_API_KEY", env_file), limit, fetch))
            else:
                raise ValueError(f"Unknown provider: {provider}")
        except (ProviderError, ValueError) as exc:
            errors[provider] = str(exc)
    candidates = merge_candidates(results)
    zotero_key, user_id, zotero_base = "", None, "https://api.zotero.org"
    if check_zotero:
        local_base = read_secret("ZOTERO_API_BASE_URL", env_file).rstrip("/")
        local_path = read_secret("ZOTERO_LIBRARY_PATH", env_file).strip("/")
        if local_base.startswith(("http://127.0.0.1:", "http://localhost:")) and local_path == "users/0":
            zotero_base, user_id = local_base, 0
        else:
            zotero_key = read_secret("ZOTERO_WEB_API_KEY", env_file)
            if zotero_key:
                try:
                    user_id = fetch(zotero_base + "/keys/current",
                                    headers={"Zotero-API-Key": zotero_key,
                                             "Zotero-API-Version": "3"})["userID"]
                except (ProviderError, KeyError) as exc:
                    errors["zotero"] = str(exc)
    for item in candidates:
        item["zotero_matches"] = []
        if check_zotero and user_id is not None:
            try:
                item["zotero_matches"] = zotero_matches(item, zotero_key, fetch, user_id,
                                                         zotero_base)
            except ProviderError as exc:
                errors["zotero"] = str(exc)
        item["crossref"] = None
        if verify_crossref and item["doi"]:
            try:
                item["crossref"] = crossref_lookup(item["doi"], fetch)
            except ProviderError as exc:
                if str(exc) == "HTTP 404":
                    item["crossref"] = {"status": "doi_not_found"}
                else:
                    errors["crossref"] = str(exc)
    return {"query": query, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "providers": list(providers), "status": "candidate_metadata_only",
            "errors": errors, "candidates": candidates}
