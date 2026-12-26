"""Liga MX Femenil standings collector (ESPN mex.w.1).

2026-12-26扩词: liga mx femenil posiciones 14,8k KD3 + tabla 2,4k +
resultados 480 (DFS MX/es). Writes data/sports/femenil.json sorted by
pts/dg/gf (ESPN returns groups unsorted). No data -> keep previous file.
"""
import json, pathlib, urllib.request, datetime
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "sports" / "femenil.json"
URL = "https://site.api.espn.com/apis/v2/sports/soccer/mex.w.1/standings?season=2026"

def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    grupos = []
    for c in d.get("children", []):
        filas = []
        for e in c["standings"]["entries"]:
            st = {s["name"]: s.get("value", 0) for s in e["stats"]}
            filas.append({
                "equipo": e["team"]["displayName"],
                "jj": int(st.get("gamesPlayed", 0)), "jg": int(st.get("wins", 0)),
                "je": int(st.get("ties", 0)), "jp": int(st.get("losses", 0)),
                "gf": int(st.get("pointsFor", 0)), "gc": int(st.get("pointsAgainst", 0)),
                "pts": int(st.get("points", 0)),
            })
            filas[-1]["dg"] = filas[-1]["gf"] - filas[-1]["gc"]
        filas.sort(key=lambda f: (-f["pts"], -f["dg"], -f["gf"], f["equipo"]))
        for i, f in enumerate(filas, 1):
            f["pos"] = i
        if filas:
            grupos.append({"nombre": c["name"].replace("Group", "Grupo"), "tabla": filas})
    if not grupos:
        raise SystemExit("no femenil standings; keeping previous file")
    OUT.write_text(json.dumps({
        "actualizado": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fuente": "ESPN (mex.w.1)", "grupos": grupos,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("femenil", [(g["nombre"], len(g["tabla"])) for g in grupos])

if __name__ == "__main__":
    main()
