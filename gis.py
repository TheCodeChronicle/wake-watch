#!/usr/bin/env python3
"""Probe the town's ArcGIS development map: find the layers behind it, their
fields, and a few sample rows. Writes data/gis_probe.json so we can see what the
town publishes (project type, status, address, business name...).

Run by the GitHub Actions workflow (the build sandbox can't reach the town's GIS server).
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "gis_probe.json"
PORTAL = "https://gis.fuquay-varina.org/portal"
SERVER = "https://gis.fuquay-varina.org/server"
ITEMS = {
    "webapp": "a2cc53fd66944f7594d561c14b95b051",
    "experience": "138f19b0174449af907459cb7c4c0396",
}
UA = "wake-watch/0.1 (resident tool)"
HEX32 = re.compile(r"^[0-9a-f]{32}$")
LAYER_URL = re.compile(r"/(FeatureServer|MapServer)(/\d+)?/?$", re.I)


def get_json(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # record, never crash the workflow
        return {"error": f"{type(e).__name__}: {e}"[:300]}


def walk(obj, ids, urls, key=""):
    """Collect 32-hex item ids and layer service URLs anywhere in a JSON blob."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            walk(v, ids, urls, k)
    elif isinstance(obj, list):
        for v in obj:
            walk(v, ids, urls, key)
    elif isinstance(obj, str):
        if HEX32.match(obj):
            ids.add(obj)
        elif obj.startswith("http") and LAYER_URL.search(obj.split("?")[0]):
            urls.add(obj.split("?")[0].rstrip("/"))


def probe_layer(url):
    try:
        return _probe_layer(url)
    except Exception as e:
        return {"url": url, "probe_error": f"{type(e).__name__}: {e}"[:300]}


def _probe_layer(url):
    info = {"url": url}
    meta = safe(get_json, url + "?f=json")
    if not isinstance(meta, dict):
        return {"url": url, "meta_error": str(meta)[:200]}
    if "error" in meta and isinstance(meta["error"], str):
        info["meta_error"] = meta["error"]
        return info
    info["name"] = meta.get("name")
    info["geometryType"] = meta.get("geometryType")
    info["fields"] = [f.get("name") for f in (meta.get("fields") or [])]
    info["layers"] = [(l.get("id"), l.get("name")) for l in (meta.get("layers") or [])]
    if meta.get("fields") or meta.get("type") == "Feature Layer":
        q = urllib.parse.urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"})
        info["count"] = safe(get_json, f"{url}/query?{q}")
        q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "false",
                                    "resultRecordCount": "4", "f": "json"})
        res = safe(get_json, f"{url}/query?{q}")
        info["sample"] = [f.get("attributes") for f in res.get("features", [])] if isinstance(res, dict) else res
    return info


def main():
    out = {"items": {}, "webmaps": {}, "layers": [], "services": None}
    ids, urls = set(), set()
    for name, item_id in ITEMS.items():
        meta = safe(get_json, f"{PORTAL}/sharing/rest/content/items/{item_id}?f=json")
        data = safe(get_json, f"{PORTAL}/sharing/rest/content/items/{item_id}/data?f=json")
        out["items"][name] = {"title": meta.get("title"), "type": meta.get("type"),
                              "meta_error": meta.get("error"), "data_error": data.get("error") if isinstance(data, dict) else None}
        walk(data, ids, urls)
    ids -= set(ITEMS.values())

    for item_id in sorted(ids):
        meta = safe(get_json, f"{PORTAL}/sharing/rest/content/items/{item_id}?f=json")
        typ = meta.get("type") if isinstance(meta, dict) else None
        if typ in ("Web Map", "Feature Service", "Map Service", "Feature Layer"):
            entry = {"title": meta.get("title"), "type": typ, "url": meta.get("url")}
            if meta.get("url"):
                urls.add(meta["url"].rstrip("/"))
            if typ == "Web Map":
                data = safe(get_json, f"{PORTAL}/sharing/rest/content/items/{item_id}/data?f=json")
                layers = []
                for l in (data.get("operationalLayers", []) if isinstance(data, dict) else []):
                    layers.append({"title": l.get("title"), "url": l.get("url")})
                    if l.get("url"):
                        urls.add(l["url"].split("?")[0].rstrip("/"))
                entry["operationalLayers"] = layers
            out["webmaps"][item_id] = entry

    for u in sorted(urls):
        out["layers"].append(probe_layer(u))
        # a service root (no layer index) lists its layers; probe those too
        last = out["layers"][-1]
        if last.get("layers") and not re.search(r"/\d+$", u):
            for lid, _ in last["layers"]:
                out["layers"].append(probe_layer(f"{u}/{lid}"))

    out["services"] = safe(get_json, f"{SERVER}/rest/services?f=json")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, default=str)[:400000])
    print(f"gis probe: {len(out['webmaps'])} webmaps, {len(out['layers'])} layers")
    for l in out["layers"]:
        print(" ", l.get("name"), l.get("url"), "fields:", len(l.get("fields", [])), "count:", l.get("count"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
