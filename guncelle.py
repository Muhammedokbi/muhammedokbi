"""Profil kartlarını (kart.svg, istatistik.svg) GitHub'daki güncel veriden üretir.

Karttaki puan degerlendirme.json'dan gelir: Claude'un kod incelemesi, ağırlıklı ortalama.
Konsola yazılan karşılaştırma puanı Gitscout'un açık kaynak formülüyledir (github.com/omergulcicek/gitscout, MIT).
Organizasyon ve fork yıldızları puana katılmaz.
ek_katki.json: hesaba bağlı olmayan e-postayla atıldığı için GitHub'ın saymadığı commit'ler (gün: adet).
Diller diller.json'dan gelir: hazır kütüphaneler hariç, repolardaki güncel kaynak satırları. Çalıştırmak için: python3 guncelle.py
"""
import base64, datetime as dt, json, math, subprocess, urllib.request
from html import escape
from pathlib import Path

LOGIN = "Muhammedokbi"
HERE = Path(__file__).resolve().parent


def gql(query):
    out = subprocess.run(["gh", "api", "graphql", "-f", "query=" + query],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)["data"]


def fetch():
    d = gql('''{user(login:"%s"){name avatarUrl(size:240) followers{totalCount} starredRepositories{totalCount}
      contributionsCollection{contributionYears contributionCalendar{weeks{contributionDays{date contributionCount}}}}}
      prs:search(query:"author:%s is:pr is:merged is:public -user:%s",type:ISSUE){issueCount}}''' % ((LOGIN,) * 3))
    u, repos, after = d["user"], [], "null"
    while True:
        p = gql('''{user(login:"%s"){repositories(first:100,after:%s,ownerAffiliations:OWNER){
          pageInfo{hasNextPage endCursor} nodes{isFork stargazerCount forkCount}}}}''' % (LOGIN, after))["user"]["repositories"]
        repos += p["nodes"]
        if not p["pageInfo"]["hasNextPage"]:
            break
        after = json.dumps(p["pageInfo"]["endCursor"])
    years = u["contributionsCollection"]["contributionYears"]
    q = "".join('y%d:contributionsCollection(from:"%d-01-01T00:00:00Z",to:"%d-12-31T23:59:59Z")'
                '{contributionCalendar{totalContributions} totalPullRequestReviewContributions}' % (y, y, y) for y in years)
    y = gql('{user(login:"%s"){%s}}' % (LOGIN, q))["user"]
    yearly = {n: y["y%d" % n]["contributionCalendar"]["totalContributions"] for n in years}
    reviews = sum(y["y%d" % n]["totalPullRequestReviewContributions"] for n in years)
    extra = json.loads((HERE / "ek_katki.json").read_text(encoding="utf-8"))
    for day, n in extra.items():
        yearly[int(day[:4])] = yearly.get(int(day[:4]), 0) + n
    days = [x["contributionCount"] + extra.get(x["date"], 0) for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]
            for x in w["contributionDays"]]
    return u, repos, yearly, reviews, days, d["prs"]["issueCount"]


def log(v, full, soft=1):
    return min(1, math.log10(1 + v / soft) / math.log10(1 + full / soft))


CURVE = [(0, 30), (20, 55), (38, 70), (57, 81), (70, 86), (82, 90), (100, 99)]


def show(raw):
    for (x0, y0), (x1, y1) in zip(CURVE, CURVE[1:]):
        if raw <= x1:
            return y0 + (raw - x0) / (x1 - x0) * (y1 - y0)
    return 99


def score(stars, forks, followers, yearly, reviews, days, prs, now):
    streak = best = 0
    for n in days:
        streak = streak + 1 if n else 0
        best = max(best, streak)
    last = days[-365:]
    active = sum(n > 0 for n in last)
    total = sum(min(n, 40) for n in last)
    elapsed = now.timetuple().tm_yday / 365
    recent = sorted(yearly, reverse=True)[:5]
    con_years = sum(yearly[y] >= 50 * (elapsed if y == now.year else 1) for y in recent)
    raw = {
        "act": 100 * log(total, 10_000, 25),
        "imp": 75 * log(stars, 500_000) + 25 * log(forks, 100_000),
        "com": 100 * log(followers, 300_000, 10),
        "rep": 60 * log(prs, 2_000) + 40 * log(reviews, 10_000),
        "con": 50 * min(1, active / 365) + 25 * log(best, 365) + 25 * con_years / 5,
        "exp": 60 * log(sum(min(v, 10_000) for v in yearly.values()), 100_000, 10)
               + 40 * min(1, sum(v >= 50 for v in yearly.values()) / 15),
    }
    weight = {"act": .2, "imp": .2, "com": .15, "rep": .2, "con": .1, "exp": .15}
    return round(show(sum(raw[k] * weight[k] for k in raw))), {k: round(show(v)) for k, v in raw.items()}, total, active, best


def text(x, y, s, size, fill="#e6edf3", weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>'


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,\'DejaVu Sans Mono\',monospace"><title>{escape(title)}</title>{body}</svg>\n')


def main():
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))
    u, repos, yearly, reviews, days, prs = fetch()
    own = [r for r in repos if not r["isFork"]]
    stars, forks = sum(r["stargazerCount"] for r in own), sum(r["forkCount"] for r in own)
    received, given = sum(r["stargazerCount"] for r in repos), u["starredRepositories"]["totalCount"]
    ovr, stats, total, active, best = score(stars, forks, u["followers"]["totalCount"], yearly, reviews, days, prs, now)

    lines = json.loads((HERE / "diller.json").read_text(encoding="utf-8"))
    whole = sum(lines.values())
    langs = [(n, v / whole) for n, v in list(lines.items())[:7]]
    palette = ["#58a6ff", "#3fb9a5", "#f0883e", "#a78bfa", "#e3b341", "#f778ba", "#7ee787"]
    color = {n: palette[i] for i, (n, _) in enumerate(langs)}

    with urllib.request.urlopen(u["avatarUrl"], timeout=30) as res:
        avatar = f'data:{res.headers.get_content_type()};base64,{base64.b64encode(res.read()).decode()}'
    date, name = now.strftime("%d.%m.%Y"), u["name"] or LOGIN

    review = json.loads((HERE / "degerlendirme.json").read_text(encoding="utf-8"))
    marks = review["puanlar"]
    grade = round(sum(m["puan"] * m["agirlik"] for m in marks.values()) / sum(m["agirlik"] for m in marks.values()))

    b = ('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#58a6ff"/><stop offset="1" stop-color="#a78bfa"/></linearGradient>'
         '<clipPath id="c"><circle cx="160" cy="178" r="68"/></clipPath></defs>'
         '<rect width="320" height="480" rx="24" fill="url(#g)"/><rect x="5" y="5" width="310" height="470" rx="20" fill="#0d1117"/>')
    b += text(28, 76, grade, 56, weight=800) + text(292, 46, f"{len(repos)} REPO", 14, "#58a6ff", 700, "end")
    b += text(292, 68, f"{received} YILDIZ", 14, "#a78bfa", 700, "end")
    b += f'<circle cx="160" cy="178" r="72" fill="url(#g)"/><image href="{avatar}" x="92" y="110" width="136" height="136" clip-path="url(#c)"/>'
    b += text(160, 284, name, 21, weight=700, anchor="middle") + text(160, 306, "@" + LOGIN, 13, "#8b949e", anchor="middle")
    for i, (label, mark) in enumerate(marks.items()):
        y = 338 + i * 19
        b += text(28, y, label, 12, "#9da7b3") + f'<rect x="132" y="{y-8}" width="128" height="7" rx="3.5" fill="#21262d"/>'
        b += f'<rect x="132" y="{y-8}" width="{128*mark["puan"]/100:.1f}" height="7" rx="3.5" fill="url(#g)"/>' + text(292, y, mark["puan"], 13, weight=700, anchor="end")
    b += text(160, 461, f"Kod incelemesi: {review['degerlendiren']} · {review['tarih']}", 10.5, "#8b949e", anchor="middle")
    (HERE / "kart.svg").write_text(svg(320, 480, b, f"{name}: kod puanı {grade}, {len(repos)} repo, {received} yıldız"), encoding="utf-8")

    b = '<rect x=".5" y=".5" width="839" height="219" rx="16" fill="#0d1117" stroke="#30363d"/>'
    for i, (v, label) in enumerate([(len(repos), "repo"), (received, "aldığım yıldız"), (given, "verdiğim yıldız"), (total, "katkı (1 yıl)"), (active, "aktif gün"), (prs, "dış PR")]):
        x = 84 + i * 134
        b += text(x, 58, v, 32, "#f0f6fc", 700, "middle") + text(x, 82, label, 13, "#9da7b3", anchor="middle")
    b += '<clipPath id="b"><rect x="28" y="112" width="784" height="14" rx="7"/></clipPath><g clip-path="url(#b)">'
    x = 28
    for n, v in langs:
        b += f'<rect x="{x:.1f}" y="112" width="{784*v-3:.1f}" height="14" fill="{color.get(n, "#8b949e")}"/>'
        x += 784 * v
    b += f'<rect x="{x:.1f}" y="112" width="{812-x:.1f}" height="14" fill="#484f58"/></g>'
    items = [(n, v, color.get(n, "#8b949e")) for n, v in langs] + [("Diğer", 1 - sum(v for _, v in langs), "#484f58")]
    for i, (n, v, c) in enumerate(items):
        x, y = 28 + i % 4 * 200, 156 + i // 4 * 26
        b += f'<circle cx="{x+6}" cy="{y-4}" r="6" fill="{c}"/>' + text(x + 20, y, f"{n} %{v*100:.0f}", 13)
    b += text(812, 208, f"Güncellendi: {date}", 10.5, "#8b949e", anchor="end")
    (HERE / "istatistik.svg").write_text(svg(840, 220, b, f"{len(repos)} reponun istatistikleri ve dil dağılımı"), encoding="utf-8")
    print("kod puanı", grade, "gitscout", ovr, stats, "repo", len(repos), "yıldız", stars, received, given, "katkı", total, "gün", active, "seri", best, "PR", prs, "yıllar", yearly, langs)


if __name__ == "__main__":
    main()
