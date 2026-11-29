import datetime
import html
import json
import os
import urllib.request

TOKEN = os.environ["GITHUB_TOKEN"]
USERNAME = os.environ.get("GITHUB_USERNAME", "veereshmulge0808")

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


def fetch_github_data():
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USERNAME}}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "github-telemetry-action",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "errors" in payload:
        raise RuntimeError(f"GraphQL error: {payload['errors']}")
    return payload["data"]["user"]


def fmt_date(iso_str):
    return datetime.date.fromisoformat(iso_str).strftime("%b %d")


def fmt_range(start, end):
    if not start or not end:
        return "No active streak"
    if start == end:
        return fmt_date(start)
    return f"{fmt_date(start)} - {fmt_date(end)}"


def compute_streaks(days):
    today_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    past = [d for d in sorted(days, key=lambda x: x["date"]) if d["date"] <= today_str]

    best_len, best_start, best_end = 0, None, None
    run_len, run_start = 0, None
    for d in past:
        if d["contributionCount"] > 0:
            if run_len == 0:
                run_start = d["date"]
            run_len += 1
            if run_len >= best_len:
                best_len, best_start, best_end = run_len, run_start, d["date"]
        else:
            run_len = 0

    curr_len, curr_start, curr_end = 0, None, None
    idx = len(past) - 1
    if idx >= 0 and past[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and past[idx]["contributionCount"] > 0:
        if curr_end is None:
            curr_end = past[idx]["date"]
        curr_start = past[idx]["date"]
        curr_len += 1
        idx -= 1

    year_range = f"{fmt_date(past[0]['date'])} - Present" if past else "Past 12 months"
    return past, year_range, (curr_len, curr_start, curr_end), (best_len, best_start, best_end)


def build_svg(user):
    contrib = user["contributionsCollection"]
    cal = contrib["contributionCalendar"]
    all_days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    past_days, year_range, curr, best = compute_streaks(all_days)

    total_contribs = cal["totalContributions"]
    commits = contrib["totalCommitContributions"]
    prs = contrib["totalPullRequestContributions"]
    issues = contrib["totalIssueContributions"]
    repos_count = user["repositories"]["totalCount"]
    stars = sum(n["stargazerCount"] for n in user["repositories"]["nodes"])

    # Aggregate top 6 languages
    lang_totals = {}
    lang_colors = {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_totals[name] = lang_totals.get(name, 0) + edge["size"]
            lang_colors[name] = edge["node"]["color"] or "#00e5ff"

    top_langs = sorted(lang_totals.items(), key=lambda x: x[1], reverse=True)[:6]
    total_bytes = sum(sz for _, sz in top_langs) or 1

    # Language stacked bar + 2-column legend
    bar_x = 470.0
    bar_w_total = 402.0
    bar_rects = []
    legend_items = []
    for i, (name, sz) in enumerate(top_langs):
        pct = (sz / total_bytes) * 100.0
        seg_w = (sz / total_bytes) * bar_w_total
        color = lang_colors[name]
        bar_rects.append(f'<rect x="{bar_x:.1f}" y="76" width="{seg_w:.1f}" height="10" fill="{color}"/>')
        bar_x += seg_w

        col_x = 470 if i % 2 == 0 else 678
        row_y = 110 + (i // 2) * 24
        safe_name = html.escape(name if len(name) <= 16 else name[:15] + ".")
        legend_items.append(
            f'<circle cx="{col_x + 5}" cy="{row_y - 4}" r="4.5" fill="{color}"/>'
            f'<text x="{col_x + 16}" y="{row_y}" class="mono" font-size="11.5" fill="#e6edf3">{safe_name}</text>'
            f'<text x="{col_x + 190}" y="{row_y}" text-anchor="end" class="mono" font-size="11" fill="#8b949e">{pct:.1f}%</text>'
        )

    if not top_langs:
        bar_rects.append('<rect x="470" y="76" width="402" height="10" fill="#30363d"/>')
        legend_items.append('<text x="470" y="110" class="mono" font-size="11.5" fill="#8b949e">No public language data yet</text>')

    # 30-day contribution activity sparkline
    recent = past_days[-30:] if len(past_days) >= 2 else [{"date": datetime.date.today().isoformat(), "contributionCount": 0}] * 2
    max_c = max(d["contributionCount"] for d in recent)
    scale_max = max(max_c, 1)

    pts = []
    dots = []
    for i, d in enumerate(recent):
        x = 40.0 + (820.0 * i / max(len(recent) - 1, 1))
        y = 380.0 - (50.0 * d["contributionCount"] / scale_max)
        pts.append((x, y))
        if d["contributionCount"] > 0:
            dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#00ff66" stroke="#0d1117" stroke-width="1"/>')

    line_path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    area_path = f"{line_path} L {pts[-1][0]:.1f} 380.0 L {pts[0][0]:.1f} 380.0 Z"

    d_start = fmt_date(recent[0]["date"])
    d_mid = fmt_date(recent[len(recent) // 2]["date"])
    d_end = fmt_date(recent[-1]["date"])
    synced_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    return f"""<svg viewBox="0 0 900 420" width="100%" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0d1117"/>
      <stop offset="65%" stop-color="#0f1722"/>
      <stop offset="100%" stop-color="#081c18"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#00ff66" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#00ff66" stop-opacity="0.01"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00e5ff"/>
      <stop offset="100%" stop-color="#00ff66"/>
    </linearGradient>
    <clipPath id="langClip">
      <rect x="470" y="76" width="402" height="10" rx="5"/>
    </clipPath>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <style>
    .mono {{ font-family: 'Fira Code', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; }}
    .blink {{ animation: blink 1.2s step-end infinite; }}
    .ring-pulse {{ animation: ringPulse 2.6s ease-in-out infinite; }}
    .graph-line {{
      stroke: url(#lineGrad); stroke-width: 2.2; fill: none;
      stroke-dasharray: 1200; stroke-dashoffset: 1200;
      animation: drawGraph 2.6s ease-out forwards;
    }}
    @keyframes blink {{ 0%, 50% {{ opacity: 1; }} 51%, 100% {{ opacity: 0; }} }}
    @keyframes ringPulse {{ 0%, 100% {{ stroke-opacity: 0.7; }} 50% {{ stroke-opacity: 1; }} }}
    @keyframes drawGraph {{ to {{ stroke-dashoffset: 0; }} }}
  </style>

  <!-- Outer Container -->
  <rect x="2" y="2" width="896" height="416" rx="14" fill="url(#bg)" stroke="#30363d" stroke-width="1.4"/>

  <!-- Top Header Bar -->
  <text x="26" y="27" class="mono" font-size="12" fill="#00ff66" font-weight="700">&gt;_ LIVE GITHUB TELEMETRY</text>
  <circle cx="690" cy="23" r="3.5" fill="#00ff66" class="blink"/>
  <text x="874" y="27" text-anchor="end" class="mono" font-size="10.5" fill="#8b949e">AUTO-SYNCED: {synced_utc}</text>
  <line x1="20" y1="39" x2="880" y2="39" stroke="#30363d" stroke-width="1"/>

  <!-- TOP LEFT: Core GitHub Stats -->
  <text x="28" y="63" class="mono" font-size="11" fill="#00e5ff" font-weight="700">CORE STATS // PAST 12 MONTHS</text>

  <text x="28" y="96" class="mono" font-size="12" fill="#8b949e">Commits</text>
  <text x="195" y="96" text-anchor="end" class="mono" font-size="14" fill="#f0f6fc" font-weight="700">{commits}</text>

  <text x="235" y="96" class="mono" font-size="12" fill="#8b949e">Pull Requests</text>
  <text x="415" y="96" text-anchor="end" class="mono" font-size="14" fill="#f0f6fc" font-weight="700">{prs}</text>

  <text x="28" y="128" class="mono" font-size="12" fill="#8b949e">Total Stars</text>
  <text x="195" y="128" text-anchor="end" class="mono" font-size="14" fill="#00ff66" font-weight="700">{stars}</text>

  <text x="235" y="128" class="mono" font-size="12" fill="#8b949e">Issues Opened</text>
  <text x="415" y="128" text-anchor="end" class="mono" font-size="14" fill="#f0f6fc" font-weight="700">{issues}</text>

  <text x="28" y="160" class="mono" font-size="12" fill="#8b949e">Public Repos</text>
  <text x="195" y="160" text-anchor="end" class="mono" font-size="14" fill="#00e5ff" font-weight="700">{repos_count}</text>

  <text x="235" y="160" class="mono" font-size="12" fill="#8b949e">1Y Contribs</text>
  <text x="415" y="160" text-anchor="end" class="mono" font-size="14" fill="#00ff66" font-weight="700">{total_contribs}</text>

  <!-- Vertical Divider -->
  <line x1="444" y1="50" x2="444" y2="170" stroke="#30363d" stroke-dasharray="4 4"/>

  <!-- TOP RIGHT: Most Used Languages -->
  <text x="470" y="63" class="mono" font-size="11" fill="#00e5ff" font-weight="700">MOST USED LANGUAGES</text>
  <g clip-path="url(#langClip)">
    {"".join(bar_rects)}
  </g>
  {"".join(legend_items)}

  <!-- Horizontal Divider -->
  <line x1="20" y1="184" x2="880" y2="184" stroke="#30363d" stroke-width="1"/>

  <!-- MIDDLE ROW: Streaks -->
  <line x1="305" y1="196" x2="305" y2="278" stroke="#30363d" stroke-width="1"/>
  <line x1="595" y1="196" x2="595" y2="278" stroke="#30363d" stroke-width="1"/>

  <!-- Total Contributions -->
  <text x="155" y="232" text-anchor="middle" class="sans" font-size="30" font-weight="800" fill="#f0f6fc">{total_contribs}</text>
  <text x="155" y="255" text-anchor="middle" class="sans" font-size="13" font-weight="600" fill="#c9d1d9">Total Contributions</text>
  <text x="155" y="273" text-anchor="middle" class="mono" font-size="10.5" fill="#8b949e">{year_range}</text>

  <!-- Current Streak -->
  <circle cx="450" cy="222" r="24" fill="#0d261e" stroke="#00ff66" stroke-width="3" class="ring-pulse" filter="url(#glow)"/>
  <text x="450" y="230" text-anchor="middle" class="sans" font-size="22" font-weight="800" fill="#00ff66">{curr[0]}</text>
  <text x="450" y="261" text-anchor="middle" class="sans" font-size="13" font-weight="700" fill="#00e5ff">Current Streak</text>
  <text x="450" y="276" text-anchor="middle" class="mono" font-size="10.5" fill="#8b949e">{fmt_range(curr[1], curr[2])}</text>

  <!-- Longest Streak -->
  <text x="745" y="232" text-anchor="middle" class="sans" font-size="30" font-weight="800" fill="#f0f6fc">{best[0]}</text>
  <text x="745" y="255" text-anchor="middle" class="sans" font-size="13" font-weight="600" fill="#c9d1d9">Longest Streak</text>
  <text x="745" y="273" text-anchor="middle" class="mono" font-size="10.5" fill="#8b949e">{fmt_range(best[1], best[2])}</text>

  <!-- Horizontal Divider -->
  <line x1="20" y1="290" x2="880" y2="290" stroke="#30363d" stroke-width="1"/>

  <!-- BOTTOM ROW: 30-Day Contribution Activity Graph -->
  <text x="28" y="311" class="mono" font-size="11" fill="#00e5ff" font-weight="700">30-DAY CONTRIBUTION ACTIVITY</text>
  <text x="872" y="311" text-anchor="end" class="mono" font-size="10.5" fill="#00ff66">PEAK: {max_c} / DAY</text>

  <line x1="40" y1="330" x2="860" y2="330" stroke="#30363d" stroke-opacity="0.45" stroke-dasharray="3 3"/>
  <line x1="40" y1="355" x2="860" y2="355" stroke="#30363d" stroke-opacity="0.45" stroke-dasharray="3 3"/>
  <line x1="40" y1="380" x2="860" y2="380" stroke="#30363d" stroke-width="1"/>

  <path d="{area_path}" fill="url(#areaGrad)"/>
  <path d="{line_path}" class="graph-line" filter="url(#glow)"/>
  <g filter="url(#glow)">
    {"".join(dots)}
  </g>

  <text x="40" y="399" class="mono" font-size="10" fill="#8b949e">{d_start}</text>
  <text x="450" y="399" text-anchor="middle" class="mono" font-size="10" fill="#8b949e">{d_mid}</text>
  <text x="860" y="399" text-anchor="end" class="mono" font-size="10" fill="#8b949e">{d_end}</text>
</svg>
"""


def main():
    os.makedirs("assets", exist_ok=True)
    user = fetch_github_data()
    svg = build_svg(user)
    with open("assets/telemetry.svg", "w", encoding="utf-8") as f:
        f.write(svg)


if __name__ == "__main__":
    main()
