"""Draws the animated profile cards from live GitHub data. Standard library only."""
import glob, hashlib, json, os, re, sys, textwrap, urllib.error, urllib.request
from html import escape

BG, LINE, PAPER, MUTED = "#12191D", "#2A3A40", "#F1EBCB", "#9DB0A8"
BROTH, NOODLE = "#E88352", "#A9CF8B"
# top, left and right face of a block, by contribution level
CUBES = [("#26343A", "#1A252A", "#1F2C31"), ("#3F7560", "#274A3D", "#315C4B"), ("#77A873", "#4A6E4B", "#5E8A5D"),
         ("#A9CF8B", "#6E8F5A", "#8BB071"), ("#E88352", "#A04F29", "#C4683C")]
MAX_PROJECTS = 6
START, END = "<!-- projects:start -->", "<!-- projects:end -->"
FONT = "font-family:'Segoe UI',Ubuntu,'Helvetica Neue',Arial,sans-serif"
LEVEL = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
QUERY = """query($login:String!){user(login:$login){
 pullRequests{totalCount} issues{totalCount}
 repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,ISSUE]){totalCount}
 contributionsCollection{totalCommitContributions contributionCalendar{totalContributions
  weeks{contributionDays{contributionCount contributionLevel date weekday}}}}
 repositories(first:100,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,orderBy:{field:CREATED_AT,direction:DESC}){totalCount nodes{name url description isArchived stargazerCount
  primaryLanguage{name color}
  languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}"""


# Every repo the token can see, private ones included. Only language totals are ever
# published or printed. The name is read just to leave the profile repo itself out.
LANGS = """query($after:String){viewer{login
 repositories(first:100,after:$after,ownerAffiliations:OWNER,isFork:false){pageInfo{hasNextPage endCursor}
  nodes{nameWithOwner isPrivate languages(first:20,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}"""


def graphql(query, variables, token):
    req = urllib.request.Request("https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-cards"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch(login, token):
    out = graphql(QUERY, {"login": login}, token)
    if out.get("errors") or not (out.get("data") or {}).get("user"):
        sys.exit(f"GitHub returned no data for {login}: {out.get('errors')}")
    return out["data"]["user"]


def add_languages(repos, size, color):
    for r in repos:
        for e in r["languages"]["edges"]:
            n = e["node"]["name"]
            size[n] = size.get(n, 0) + e["size"]
            color[n] = e["node"]["color"] or MUTED


def languages(u, login, token):
    """Language totals over all own repos, or over public ones when there is no working STATS_TOKEN."""
    size, color = {}, {}
    token = (token or "").strip()
    if token:
        try:
            after, private, readable = None, False, False
            while True:
                out = graphql(LANGS, {"after": after}, token)
                v = out["data"]["viewer"]
                if v["login"].lower() != login.lower():
                    raise ValueError("the token belongs to another account")
                page = v["repositories"]
                private |= any(r["isPrivate"] for r in page["nodes"])
                readable |= any(r["isPrivate"] and r["languages"]["edges"] for r in page["nodes"])
                add_languages([r for r in page["nodes"] if r["nameWithOwner"].lower() != f"{login}/{login}".lower()], size, color)
                if not page["pageInfo"]["hasNextPage"]:
                    print(f"Languages: token works, sees private repos: {private}, reads their languages: {readable}")
                    return size, color
                after = page["pageInfo"]["endCursor"]
        except Exception as e:  # expired or wrong token: keep the profile working
            why = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__
            shape = "looks like a GitHub token" if re.fullmatch(r"(github_pat_|ghp_)\w+", token) else "is not a GitHub token, paste it again"
            print(f"::warning::STATS_TOKEN did not work ({why}; the saved value {shape}), counting public repos only")
            size, color = {}, {}
    else:
        print("Languages: public repos only, no STATS_TOKEN set")
    add_languages([r for r in u["repositories"]["nodes"] if r["name"].lower() != login.lower()], size, color)
    return size, color


def streaks(days):
    longest = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] else 0
        longest = max(longest, run)
    tail = days[:-1] if days and not days[-1]["contributionCount"] else days  # today may still be empty
    current = 0
    for d in reversed(tail):
        if not d["contributionCount"]:
            break
        current += 1
    return current, longest


def svg(w, h, title, body, css=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">'
            f'<title>{escape(title)}</title><style>text{{{FONT}}}{css}'
            '@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>'
            f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="10" fill="{BG}" stroke="{LINE}" stroke-width="2"/>{body}</svg>')


def text(x, y, s, size, fill, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(str(s))}</text>'


def stats_card(u, size, color):
    repos = u["repositories"]["nodes"]
    rows = [("Stars earned", sum(r["stargazerCount"] for r in repos)),
            ("Commits, past year", u["contributionsCollection"]["totalCommitContributions"]),
            ("Pull requests", u["pullRequests"]["totalCount"]), ("Issues", u["issues"]["totalCount"]),
            ("Public repos", u["repositories"]["totalCount"]),
            ("Contributed to", u["repositoriesContributedTo"]["totalCount"])]
    b = text(40, 60, "GitHub stats", 32, BROTH, 700)
    for i, (k, v) in enumerate(rows):
        y = 112 + i * 44
        b += f'<circle class="dot" style="animation-delay:{i*.25}s" cx="48" cy="{y-9}" r="6" fill="{NOODLE}"/>'
        b += text(68, y, k, 27, PAPER) + text(450, y, f"{v:,}", 27, NOODLE, 700, "end")
    b += f'<path d="M496 36V344" stroke="{LINE}" stroke-width="2"/>' + text(540, 60, "Most used languages", 32, BROTH, 700)
    total = sum(size.values())
    if not total:
        b += text(540, 112, "No code yet", 27, MUTED)
    for i, (n, s) in enumerate(sorted(size.items(), key=lambda t: -t[1])[:6]):
        y, pct = 104 + i * 43, s / total
        w = max(8, 420 * pct)
        b += text(540, y, n, 26, PAPER) + text(960, y, f"{pct:.1%}", 26, MUTED, 400, "end")
        b += f'<rect x="540" y="{y+8}" width="420" height="8" rx="6" fill="{LINE}"/>'
        b += f'<clipPath id="c{i}"><rect x="540" y="{y+8}" width="{w:.1f}" height="8" rx="6"/></clipPath>'
        b += (f'<g clip-path="url(#c{i})"><rect x="540" y="{y+8}" width="420" height="8" fill="{color[n]}"/>'
              f'<rect class="shine" style="animation-delay:{i*.3}s" x="480" y="{y+8}" width="60" height="8" fill="#fff" opacity=".55"/></g>')
    return svg(1000, 372, "GitHub stats and most used languages", b,
        ".dot{animation:d 2s ease-in-out infinite}@keyframes d{50%{opacity:.25}}"
        ".shine{animation:s 3s linear infinite}@keyframes s{to{transform:translateX(480px)}}")


def calendar_card(u):
    cal = u["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    current, longest = streaks(days)
    peak = max([d["contributionCount"] for d in days] + [1])
    a, ox, oy, b = 15.4, 140, 96, ""
    for wi, w in enumerate(cal["weeks"]):
        for d in w["contributionDays"]:
            x, y = ox + (wi - d["weekday"]) * a, oy + (wi + d["weekday"]) * a / 2
            lv, n = LEVEL[d["contributionLevel"]], d["contributionCount"]
            h = 5 + (14 + 52 * (n / peak) ** .6 if n else 0)
            t, l, r = CUBES[lv]
            g = a - 1
            # the base stays put while the top bobs, so blocks never lift off the floor
            b += (f'<g class="{"c" if n else "z"}" style="animation-delay:{(wi+d["weekday"])*.06-4:.2f}s">'
                  f'<path fill="{l}" d="M{x-g:.1f} {y-h:.1f}l{g} {g/2}v{h+4:.1f}l-{g} -{g/2}z"/>'
                  f'<path fill="{r}" d="M{x+g:.1f} {y-h:.1f}l-{g} {g/2}v{h+4:.1f}l{g} -{g/2}z"/>'
                  f'<path fill="{t}" d="M{x:.1f} {y-h-g/2:.1f}l{g} {g/2}l-{g} {g/2}l-{g} -{g/2}z"/></g>')
    b += text(960, 92, f"{cal['totalContributions']:,}", 68, PAPER, 800, "end") + text(960, 130, "contributions in the past year", 27, MUTED, 400, "end")
    flame = ('<g class="f"><path fill="#E88352" d="M62 372c22 20 34 38 34 58a34 34 0 0 1-68 0c0-16 9-26 17-36 3 8 7 12 12 14 2-14-1-24 5-36z"/>'
             '<path fill="#F1EBCB" d="M63 420c10 9 15 17 15 26a16 16 0 0 1-32 0c0-10 11-14 17-26z"/></g>')
    b += flame + text(112, 436, current, 68, BROTH, 800) + text(112, 470, "day streak", 27, MUTED)
    b += text(40, 530, f"Longest streak: {longest} days", 27, PAPER)
    return svg(1000, 566, "Contribution calendar and streaks", b,
        ".c{animation:w 4s ease-in-out infinite}@keyframes w{0%,40%,100%{transform:none}20%{transform:translateY(-9px)}}"
        ".f{transform-origin:62px 464px;animation:f 1.1s ease-in-out infinite}@keyframes f{50%{transform:scale(.93,1.07) skewX(3deg)}}")


def project_card(r, i):
    """One clickable card. i staggers the shine so cards do not move in step."""
    b = text(40, 62, textwrap.shorten(r["name"], 40, placeholder="...") or r["name"][:40], 34, PAPER, 700)
    lines = textwrap.wrap(r["description"] or "No description yet", 62, max_lines=2, placeholder="...")
    for j, line in enumerate(lines):
        b += text(40, 104 + j * 32, line, 25, MUTED)
    lang = r["primaryLanguage"]
    if lang:
        b += text(930, 60, lang["name"], 25, PAPER, 400, "end")
        b += f'<circle class="dot" cx="952" cy="51" r="9" fill="{escape(lang["color"] or MUTED)}"/>'
    if r["stargazerCount"]:
        b += f'<path fill="{BROTH}" d="M951 92l4.6 9.4 10.4 1.5-7.5 7.3 1.8 10.3-9.3-4.9-9.3 4.9 1.8-10.3-7.5-7.3 10.4-1.5z"/>'
        b += text(930, 115, f'{r["stargazerCount"]:,}', 25, BROTH, 700, "end")
    b += f'<g clip-path="url(#k)"><path class="shine" style="animation-delay:{i*.5}s" d="M-160 0h70l-60 170h-70z" fill="#fff" opacity=".06"/></g>'
    return svg(1000, 170, r["name"], f'<clipPath id="k"><rect width="1000" height="170" rx="10"/></clipPath>{b}',
        ".dot{animation:d 2s ease-in-out infinite}@keyframes d{50%{opacity:.35}}"
        ".shine{animation:s 6s ease-in-out infinite}@keyframes s{45%,100%{transform:translateX(1300px)}}")


def write_projects(u, login):
    """Draw the newest public repos and list them in the README, between the two markers."""
    repos = [r for r in u["repositories"]["nodes"] if r["name"].lower() != login.lower() and not r["isArchived"]]
    shown = repos[:MAX_PROJECTS]
    rows = []
    for i, r in enumerate(shown):
        path = f'cards/project-{r["name"]}.svg'
        with open(path.replace("cards/", "build/", 1), "w", encoding="utf-8") as f:
            f.write(project_card(r, i))
        alt = escape(f'{r["name"]}: {r["description"] or "no description yet"}')
        rows.append(f'<a href="{escape(r["url"])}"><img src="{path}" width="100%" alt="{alt}"></a>')
    if len(repos) > len(shown):
        rows.append(f'<p align="center"><a href="https://github.com/{login}?tab=repositories">See all {len(repos)} projects</a></p>')
    with open("README.md", encoding="utf-8") as f:
        readme = f.read()
    block = START + "\n" + "\n".join(rows) + "\n" + END
    new, n = re.subn(re.escape(START) + ".*?" + re.escape(END), lambda _: block, readme, flags=re.S)
    if n != 1:
        sys.exit("README.md must contain the projects markers exactly once")
    with open("README.md", "w", encoding="utf-8") as f:
        f.write(new)


def publish():
    """Move build/ into cards/ under names that change with the content.

    Browsers and GitHub keep images by address, so a fixed name shows an old card for a while."""
    with open("README.md", encoding="utf-8") as f:
        readme = f.read()
    keep = set(re.findall(r"cards/[^\"]+\.svg", readme))  # the last version stays for pages still open
    os.makedirs("cards", exist_ok=True)
    for src in sorted(glob.glob("build/*.svg")):
        stem = os.path.basename(src)[:-4]
        with open(src, "rb") as f:
            data = f.read()
        dst = f"cards/{stem}-{hashlib.sha256(data).hexdigest()[:8]}.svg"
        with open(dst, "wb") as f:
            f.write(data)
        keep.add(dst)
        readme = re.sub(rf'"cards/{re.escape(stem)}(-[0-9a-f]{{8}})?\.svg"', f'"{dst}"', readme)
    for old in glob.glob("cards/*.svg"):
        if old.replace(os.sep, "/") not in keep:
            os.remove(old)
    with open("README.md", "w", encoding="utf-8") as f:
        f.write(readme)


def waiting(title):
    return svg(1000, 120, title, text(500, 70, f"{title}: cooking, back in a minute", 27, MUTED, 400, "middle"))


if __name__ == "__main__":
    if "--publish" in sys.argv:
        publish()
        sys.exit()
    os.makedirs("build", exist_ok=True)
    if "--placeholder" in sys.argv:
        cards = {"stats": waiting("GitHub stats"), "calendar": waiting("Contributions"), "snake": waiting("Snake")}
    else:
        u = fetch(os.environ["LOGIN"], os.environ["GITHUB_TOKEN"])
        cards = {"stats": stats_card(u, *languages(u, os.environ["LOGIN"], os.environ.get("STATS_TOKEN"))), "calendar": calendar_card(u)}
        write_projects(u, os.environ["LOGIN"])
    for name, s in cards.items():
        with open(f"build/{name}.svg", "w", encoding="utf-8") as f:
            f.write(s)
