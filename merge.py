#!/usr/bin/env python3
"""Build a static AltStore-compatible catalog; never download or execute IPA files."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
REPOSITORY = "kuquan44444-glitch/KhoIPA"
BRANCH = "main"
RAW = f"https://raw.githubusercontent.com/{REPOSITORY}/{quote(BRANCH, safe='')}/"
OUTPUT_URL = RAW + "merged-source.json"
ICON = RAW + "icon/logo.png"
AGENT = "KhoIPA-Source-Merger/1.0 (+https://github.com/" + REPOSITORY + ")"
LIMIT = 32 * 1024 * 1024
MAX_WRITE = 90 * 1024 * 1024
HEX_COLOR = re.compile(r"#?[a-fA-F\d]{6}\Z")
OS_VERSION = re.compile(r"\d+(?:\.\d+){0,3}\Z")


def text(value, maximum=150_000):
    return value.strip() if isinstance(value, str) and "\x00" not in value and len(value) <= maximum else ""


def items(value):
    return value if isinstance(value, list) else []


def url(value, base="", *, https=False):
    try:
        if not (value := text(value, 8_192)):
            return None
        value = urljoin(base, value)
        u = urlsplit(value)
        if (u.scheme not in (("https",) if https else ("http", "https"))
                or not u.hostname or u.username is not None or u.password is not None
                or any(ord(c) < 33 or c in '\\<>"' for c in value)):
            return None
        if https:
            # This script fetches only feed URLs; don't follow local-network redirects.
            host = u.hostname.lower().rstrip(".")
            if "." not in host or host.endswith((".local", ".internal", ".localhost")):
                return None
            try:
                if not ipaddress.ip_address(host).is_global:
                    return None
            except ValueError:
                pass
        return urlunsplit((u.scheme, u.netloc, u.path or "/", u.query, ""))
    except ValueError:
        return None


class HTTPSRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = url(newurl, https=True)
        if not newurl:
            raise ValueError("unsafe source redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(source, timeout):
    req = Request(source, headers={"User-Agent": AGENT, "Accept": "application/json, */*;q=0.5"})
    with build_opener(HTTPSRedirect()).open(req, timeout=timeout) as response:
        body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError("source JSON exceeds 32 MiB")
        data = json.loads(body)
        if not isinstance(data, dict) or not isinstance(data.get("apps"), list):
            raise ValueError("not a source JSON object with an apps array")
        return data, response.geturl()


def date(value):
    v = text(value, 80)
    try:
        stamp = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def iso(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def numsize(value):
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 16:
        value = int(value)
    return value if type(value) is int and 0 < value <= 2**53 - 1 else None


def versions(app, base):
    # Legacy AltSource feeds expose the latest version directly on the app.
    outer = {
        "version": app.get("version"), "date": app.get("versionDate") or app.get("date"),
        "downloadURL": app.get("downloadURL") or app.get("down"), "size": app.get("size"),
        "localizedDescription": app.get("versionDescription"), "buildVersion": app.get("buildVersion"),
        "minOSVersion": app.get("minOSVersion"), "maxOSVersion": app.get("maxOSVersion"),
    }
    explicit = items(app.get("versions"))
    for entry in explicit + [outer]:
        if not isinstance(entry, dict):
            continue
        name = text(entry.get("version"), 120)
        same = bool(name and name == text(outer["version"], 120))
        stamp = date(entry.get("date") or entry.get("versionDate") or (outer["date"] if same else None))
        download = url(entry.get("downloadURL") or (outer["downloadURL"] if same else None), base)
        size = numsize(entry.get("size")) or (numsize(outer["size"]) if same else None)
        if not (name and stamp and download and size):
            continue
        row = {"version": name, "date": iso(stamp), "downloadURL": download, "size": size}
        for key in ("buildVersion", "localizedDescription", "minOSVersion", "maxOSVersion", "sha256"):
            val = text(entry.get(key), 4000 if key == "localizedDescription" else 128)
            if val and (
                key not in ("minOSVersion", "maxOSVersion") or OS_VERSION.fullmatch(val)
            ) and (key != "sha256" or re.fullmatch(r"[a-fA-F\d]{64}", val)):
                row[key] = val
        yield stamp, row


def metadata(app, ident, base, source_name):
    out = {
        "name": text(app.get("name"), 300) or ident,
        "bundleIdentifier": ident,
        "developerName": text(app.get("developerName"), 300) or source_name,
        "localizedDescription": text(app.get("localizedDescription")),
        "iconURL": url(app.get("iconURL") or app.get("icon"), base) or ICON,
    }
    if val := text(app.get("subtitle"), 500):
        out["subtitle"] = val
    if val := text(app.get("tintColor"), 7):
        if HEX_COLOR.fullmatch(val):
            out["tintColor"] = val.lstrip("#")
    for key in ("beta", "nsfw"):
        if type(app.get(key)) is bool:
            out[key] = app[key]
    screenshots = list(dict.fromkeys(u for s in items(app.get("screenshotURLs")) if (u := url(s, base))))
    if screenshots:
        out["screenshotURLs"] = screenshots
    perms = app.get("appPermissions")
    if isinstance(perms, dict):
        entitlements = [s for p in items(perms.get("entitlements")) if (s := text(p, 1000))]
        priv = perms.get("privacy")
        if isinstance(priv, dict):
            priv = {k: s for k,v in sorted(priv.items()) if text(k, 500) and (s := text(v, 5000))}
            out["appPermissions"] = {"entitlements": entitlements, "privacy": priv}
    return out


def article(raw, base):
    if not isinstance(raw, dict):
        return None
    ident, title = text(raw.get("identifier"), 500), text(raw.get("title"), 400)
    stamp = date(raw.get("date"))
    if not (ident and title and stamp):
        return None
    row = {"identifier": ident, "title": title, "caption": text(raw.get("caption"), 20_000), "date": iso(stamp)}
    for k in ("url", "imageURL"):
        if value := url(raw.get(k), base):
            row[k] = value
    if v := text(raw.get("appID"), 400):
        row["appID"] = v
    if (v := text(raw.get("tintColor"), 7)) and HEX_COLOR.fullmatch(v):
        row["tintColor"] = v.lstrip("#")
    if type(raw.get("notify")) is bool:
        row["notify"] = raw["notify"]
    return stamp, row


def merge_source(data, base, catalog, news):
    accepted = 0
    source_name = text(data.get("name"), 300) or urlsplit(base).hostname or "Unknown"
    for app in data["apps"]:
        if not isinstance(app, dict):
            continue
        ident = text(app.get("bundleIdentifier") or app.get("bundleID"), 400)
        if not ident or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", ident):
            continue
        available = list(versions(app, base))
        if not available:
            continue
        accepted += 1
        freshest = max(stamp for stamp, _ in available)
        if ident not in catalog:
            catalog[ident] = {"newest": freshest, "metadata": metadata(app, ident, base, source_name), "versions": {}}
        slot = catalog[ident]
        if freshest > slot["newest"]:
            slot["newest"] = freshest
            slot["metadata"] = metadata(app, ident, base, source_name)
        for stamp, version in available:
            k = (version["version"], version.get("buildVersion", ""))
            old = slot["versions"].get(k)
            if old is None or stamp > old[0]:
                slot["versions"][k] = (stamp, version)
            elif stamp == old[0] and version["downloadURL"] == old[1]["downloadURL"]:
                old[1].update({k:v for k,v in version.items() if k not in old[1]})
    for raw in items(data.get("news")):
        if result := article(raw, base):
            stamp, row = result
            previous = news.get(row["identifier"])
            if previous is None or stamp > previous[0]:
                news[row["identifier"]] = result
    return accepted


def catalog_json(catalog, news):
    apps = []
    for ident in sorted(catalog, key=lambda x: (catalog[x]["metadata"]["name"].casefold(), x)):
        item = catalog[ident]
        unique = item["versions"]
        # Drop a flat legacy mirror only when the exact same binary and date already have a build number.
        concrete = {(r["version"], r["downloadURL"], r["date"]) for (_, build), (_, r) in unique.items() if build}
        versions = [r for (name, build), (_, r) in unique.items()
                    if build or (name, r["downloadURL"], r["date"]) not in concrete]
        versions.sort(key=lambda x: (x["date"], bool(x.get("buildVersion")), x["version"], x.get("buildVersion", "")), reverse=True)
        top = versions[0]
        app = {**item["metadata"], "versions": versions,
               "version": top["version"], "versionDate": top["date"],
               "downloadURL": top["downloadURL"], "size": top["size"]}
        if top.get("localizedDescription"):
            app["versionDescription"] = top["localizedDescription"]
        apps.append(app)
    articles = [row for _, row in sorted(news.values(), key=lambda pair: (pair[0], pair[1]["identifier"]), reverse=True)]
    for row in articles:
        if "appID" in row and row["appID"] not in catalog:
            del row["appID"]
    return {
        "name": "Kho IPA tổng hợp",
        "identifier": "com.khoipaviet.source.merged",
        "subtitle": "Một nguồn IPA cho AltStore, SideStore và LiveContainer",
        "description": "Danh mục hợp nhất từ các nguồn công khai được khai báo trong KhoIPA.",
        "sourceURL": OUTPUT_URL, "iconURL": ICON, "apps": apps, "news": articles,
    }


def sources(path):
    checked = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        value = url(raw, https=True)
        if not value:
            yield raw, False
        elif value != OUTPUT_URL and value not in checked:
            checked.add(value)
            yield value, True


def failed(error):
    if isinstance(error, HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, URLError):
        return str(error.reason)[:180]
    if isinstance(error, json.JSONDecodeError | UnicodeDecodeError):
        return "response is not valid JSON"
    return str(error)[:180] or error.__class__.__name__


def build(values, timeout=18, workers=8):
    catalog, news, report = {}, {}, []
    def load(item):
        source, valid = item
        if not valid:
            return source, None, None, "not a public HTTPS URL"
        try:
            data, base = fetch(source, timeout)
            return source, data, base, None
        except (OSError, ValueError, HTTPError, URLError) as e:
            return source, None, None, failed(e)

    # Process in source order for deterministic metadata tie-breaking.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for source, data, base, error in pool.map(load, values):
            if error:
                report.append({"source": source, "status": "skipped", "reason": error})
                continue
            total = merge_source(data, base, catalog, news)
            report.append({"source": source, "status": "ok", "records": len(data["apps"]), "usableApps": total})
    return catalog_json(catalog, news), report


def write_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        scratch = Path(handle.name)
        try:
            json.dump(document, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            if scratch.stat().st_size > MAX_WRITE:
                raise ValueError("output exceeds 90 MiB; leaving previous source intact")
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", type=Path, default=ROOT / "sources.txt")
    parser.add_argument("--output", type=Path, default=ROOT / "merged-source.json")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--timeout", type=float, default=18)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    document, report = build(list(sources(args.sources)), args.timeout, args.workers)
    for item in report:
        if item["status"] == "skipped":
            print(f"SKIP {item['source']}: {item['reason']}")
    stats = {"successful": sum(x["status"] == "ok" for x in report),
             "skipped": sum(x["status"] == "skipped" for x in report),
             "uniqueApps": len(document["apps"]), "news": len(document["news"])}
    print(json.dumps(stats, ensure_ascii=False))
    if args.report:
        write_json(args.report, {**stats, "sources": report})
    if not document["apps"]:
        raise SystemExit("No usable apps; keeping the previous merged-source.json")
    write_json(args.output, document)


if __name__ == "__main__":
    main()
