"""Preuzima zvanična zadržavanja na graničnim prelazima i pravi borders.json.

Izvori (besplatni, javni):
  rs: Uprava granične policije RS, objavljeno na mapi AMSS-a (amss.org.rs)
  ba: BIHAMK RSS "Stanje na cesti u BiH" (bihamk.ba)
Pokreće ga GitHub Actions svakih 15 minuta; rezultat ide na granu "data",
a aplikacija ga čita sa raw.githubusercontent.com (radi i na telefonu).
"""
import html, json, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BOT_UA = "city_helper-borders/1.0 (+https://github.com/daxerman1979/city_helper)"
PREV = "https://raw.githubusercontent.com/daxerman1979/city_helper/data/borders.json"


def get(url, ua=UA, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "sr,bs,en;q=0.8"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3 * (i + 1))
    raise err


def clean(s):
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</p>|</div>|</h\d>", "\n", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[ \t ]+", " ", s)
    return "\n".join(l.strip() for l in s.split("\n") if l.strip())


def wait(s):
    """Tekst zadržavanja -> {m: minuti ili None, t: kratak opis na engleskom}."""
    if not s:
        return None
    l = s.lower()
    m = re.search(r"(?:nisu|nije)\s+du[žz][ie]?\w*\s+od\s+(\d+)\s*(min|sat|h)", l)
    if m:
        n = int(m.group(1)) * (60 if m.group(2) != "min" else 1)
        return {"m": n, "t": f"≤ {n} min" if n < 60 else f"≤ {n // 60} h"}
    if re.search(r"bez\s+zadr|nema\s+(du[žz]ih\s+)?zadr|nema\s+[čc]ekanj", l):
        return {"m": 0, "t": "no delay"}
    m = re.search(r"(\d+)\s*(?:-|–|do)?\s*(\d+)?\s*(min|sat)", l)
    if m:
        a = int(m.group(2) or m.group(1))
        n = a * (60 if not m.group(3).startswith("min") else 1)
        lo = int(m.group(1)) * (60 if not m.group(3).startswith("min") else 1)
        if n >= 60 and n % 60 == 0:
            t = f"~{lo // 60}–{n // 60} h" if m.group(2) else f"~{n // 60} h"
        else:
            t = f"~{lo}–{n} min" if m.group(2) else f"~{n} min"
        return {"m": n, "t": t}
    if re.search(r"vi[šs]esat|satima|du(ga|go|g[ae])\s|duga\s+su|du[žz]a\s+zadr|velik|kolon|gu[žz]v", l):
        return {"m": 240, "t": "long delays"}
    return None


def amss():
    t = get("https://www.amss.org.rs/na-putu/stanje-na-putu/strana/mapa")
    out = []
    pat = re.compile(r"LatLng\(([\d.]+),\s*([\d.]+)\);\s*var image = new google\.maps\.MarkerImage\('[^']*carina\d?\.png'\);"
                     r".*?title:\s*'([^']*)'.*?content:\s*`(.*?)`", re.S)
    for lat, lon, title, content in pat.findall(t):
        txt = clean(content)
        lines = txt.split("\n")
        body = "\n".join(l for l in lines if l.strip() != clean(title).strip())
        car = truck = ""
        mm = re.search(r"PUTNI[ČC]K\w*(.*?)(?=TERETN|Radno vreme|Izvor|$)", body, re.S | re.I)
        if mm:
            car = mm.group(1)
        mm = re.search(r"TERETN\w*(.*?)(?=Radno vreme|Izvor|$)", body, re.S | re.I)
        if mm:
            truck = mm.group(1)

        def dirs(block):
            o = re.search(r"Izlaz[^\n\-–]*[\-–]\s*([^\n]+)", block, re.I)
            i = re.search(r"Ulaz[^\n\-–]*[\-–]\s*([^\n]+)", block, re.I)
            if not o and not i and block.strip():
                w = wait(block)
                return {"out": w, "in": w}
            return {"out": wait(o.group(1)) if o else None, "in": wait(i.group(1)) if i else None}

        hours = re.search(r"Radno vreme[^\n]*?je\s*([^\n]+)", body, re.I)
        if "GP" not in title.upper():
            continue  # na mapi su i radovi sa istom ikonom
        name = re.sub(r"^\s*\d*\s*GP\s*", "", clean(title).strip(), flags=re.I)
        name = re.split(r"\s+(?:sa|na)\s+|\s*\(|\s+-\s+|\s+srbij|\s+ap\s|,", name, maxsplit=1, flags=re.I)[0].strip().title()
        name = re.sub(r"\b(I{1,3})\b", lambda m: m.group(1).upper(), re.sub(r"\bIi+\b", lambda m: m.group(0).upper(), name))
        notes = [l for l in lines if re.search(r"obustav|zabran|zatvoren|radov|o[šs]te[ćc]en|osim dr[žz]avljana|samo za", l, re.I)]
        out.append({
            "src": "rs", "name": name, "title": clean(title), "lat": float(lat), "lon": float(lon),
            "car": dirs(car), "truck": dirs(truck),
            "hours": hours.group(1).strip().rstrip(".") if hours else None,
            "note": " ".join(notes)[:300] or None,
        })
    return out


def bihamk(prev_geo):
    t = get("https://bihamk.ba/spi/stanje-na-cesti-u-bih/rss")
    d = re.search(r"<description><!\[CDATA\[(.*?)\]\]></description>", t[t.find("<item>"):], re.S)
    if not d:
        return []
    desc = d.group(1)
    cats = re.split(r'<div class="category">', desc)
    sec = next((c for c in cats if re.search(r"<h2>\s*Grani", c)), "")
    out = []
    for name, body in re.findall(r"<h3>(.*?)</h3>(.*?)(?=<h3>|</div>\s*</div>|$)", sec, re.S):
        nm = re.sub(r"^\s*GP\s+", "", clean(name)).strip()
        txt = clean(body)
        sents = re.split(r"(?<=[.!])\s+|\n", txt)
        car, truck = {"out": None, "in": None}, {"out": None, "in": None}
        notes = []
        for s in sents:
            l = s.lower()
            kind = car if "putni" in l else truck if "teretn" in l else None
            w = wait(s)
            if kind is not None and w and w["m"] is not None:
                if "izlaz" in l and "ulaz" not in l.replace("izlaz", ""):
                    kind["out"] = w
                elif "ulaz" in l:
                    kind["in"] = w
                else:
                    kind["out"] = kind["out"] or w
                    kind["in"] = kind["in"] or w
            elif s.strip():
                notes.append(s.strip())
        key = nm.lower()
        geo = prev_geo.get(key)
        if not geo:
            try:
                for qq in (f"Granični prijelaz {nm}", f"Granični prelaz {nm}", f"{nm}, Bosnia and Herzegovina"):
                    q = urllib.parse.quote(qq)
                    j = json.loads(get(f"https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=ba,hr,rs,me&q={q}", BOT_UA))
                    time.sleep(1.2)
                    if j:
                        geo = [float(j[0]["lat"]), float(j[0]["lon"])]
                        break
            except Exception:  # noqa: BLE001
                geo = None
            time.sleep(1.2)
        out.append({"src": "ba", "name": nm, "lat": geo[0] if geo else None, "lon": geo[1] if geo else None,
                    "car": car, "truck": truck, "hours": None, "note": " ".join(notes)[:300] or None})
    return out


def main():
    prev_geo = {}
    try:
        prev = json.loads(get(PREV))
        prev_geo = {i["name"].lower(): [i["lat"], i["lon"]] for i in prev.get("items", []) if i.get("src") == "ba" and i.get("lat")}
    except Exception:  # noqa: BLE001
        pass
    items, ok = [], {}
    for key, fn in (("rs", amss), ("ba", lambda: bihamk(prev_geo))):
        try:
            got = fn()
            items += got
            ok[key] = len(got)
        except Exception as e:  # noqa: BLE001
            ok[key] = "error: " + str(e)[:120]
            print(key, "failed:", e, file=sys.stderr)
    data = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {"rs": "Uprava granične policije RS (via AMSS)", "ba": "BIHAMK"},
        "status": ok,
        "items": items,
    }
    with open(sys.argv[1] if len(sys.argv) > 1 else "borders.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(ok))
    if not items:
        sys.exit(1)


if __name__ == "__main__":
    main()
