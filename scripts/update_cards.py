#!/usr/bin/env python3
"""Generate HengXin666-style profile cards for muze66 from the GitHub API.

No third-party dependencies. Reads GITHUB_TOKEN from the environment if set.
Run manually with `python scripts/update_cards.py` or via the daily workflow.
"""

from __future__ import annotations

import html
import json
import os
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

USER = "muze66"
ROOT = Path(__file__).resolve().parent.parent
TOKEN = os.environ.get("GITHUB_TOKEN", "")
CST = timezone(timedelta(hours=8))
TODAY = datetime.now(CST).date()
API = "https://api.github.com"
FAILED: set[str] = set()

# 2026-12-26 通过 GitHub 获取的真实快照；仅当对应 API 请求失败时用作兜底，
# 避免 Actions 限流或网络异常时把卡片刷成全 0。
FALLBACK = {
    "joined": date(2024, 8, 3),
    "repos": 1,
    "followers": 0,
    "stars": 0,
    "commits": 7,
    "prs": 0,
    "issues": 0,
    "pushed": date(2026, 6, 1),
    "files": {".svg": 5, ".md": 2, ".gif": 1},
    "repo": {"full_name": "muze66/muze66", "description": "个人 GitHub 主页", "default_branch": "main"},
}

CSS = """svg{--fg:#1f2328;--mute:#59636e;--faint:#818b98;--line:#d1d9e0;--card:#f6f8fa;--card2:#ffffff;--pk:#c026d3;--pu:#8250df;--or:#d1580b;--gr:#1a7f37;--cy:#0969da;--glow:#f0abfc}
@media (prefers-color-scheme:dark){svg{--fg:#e6edf3;--mute:#9198a1;--faint:#6e7681;--line:#30363d;--card:#161b22;--card2:#0d1117;--pk:#ff88ff;--pu:#bc8cff;--or:#f0883e;--gr:#3fb950;--cy:#58c4ff;--glow:#ff88ff}}
text{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans','PingFang SC','Microsoft YaHei',sans-serif}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}
.mute{fill:var(--mute)}.faint{fill:var(--faint)}.card{fill:var(--card);stroke:var(--line)}
.in{opacity:0;animation:in .55s ease-out forwards}
.rise{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:rise .7s cubic-bezier(.2,.8,.2,1) forwards}
.grow{transform-box:fill-box;transform-origin:left;transform:scaleX(0);animation:grow 1s cubic-bezier(.2,.8,.2,1) .2s forwards}
.sweep{animation:sweep 8s ease-in-out 1.2s infinite}
@keyframes in{to{opacity:1}}
@keyframes rise{to{transform:scaleY(1)}}
@keyframes grow{to{transform:scaleX(1)}}
@keyframes sweep{0%{transform:translateX(-140px) skewX(-20deg)}30%,100%{transform:translateX(980px) skewX(-20deg)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}.in{opacity:1}.rise,.grow{transform:none}.sweep{display:none}}"""

DEFS = """<linearGradient id="swg" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="var(--glow)" stop-opacity=".14"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="tl" x1="0" x2="1"><stop offset="0" stop-color="var(--cy)"/><stop offset=".55" stop-color="var(--pu)"/><stop offset="1" stop-color="var(--pk)"/></linearGradient>
<clipPath id="cs"><rect x="4.5" y="4.5" width="123" height="87" rx="12"/></clipPath>
<clipPath id="rc"><rect x="4.5" y="36.5" width="783" height="57" rx="12"/></clipPath>"""

ICONS = {
    "repo": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    "commit": '<circle cx="12" cy="12" r="4"/><path d="M1.05 17.95l.707.707A5 5 0 0 0 6.414 20h11.172a5 5 0 0 0 4.657-3.343l.707-1.707"/><path d="M22.95 6.05l-.707-.707A5 5 0 0 0 17.586 4H6.414a5 5 0 0 0-4.657 3.343L1.05 9.05"/>',
    "star": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "pr": '<circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M13 6h3a2 2 0 0 1 2 2v7"/><path d="M6 9v12"/>',
    "issue": '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
    "people": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "code": '<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M8 8l-3 4 3 4"/><path d="M16 8l3 4-3 4"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
}


def api(path: str):
    req = urllib.request.Request(
        API + path,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "muze66-profile-cards",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.load(resp)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        FAILED.add(path)
        print(f"  ! API {path} failed: {exc}")
        return None


def num(value) -> int:
    return int(value) if isinstance(value, int) else 0


def fmt(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def fetch_data() -> dict:
    print("Fetching GitHub data...")
    user = api(f"/users/{USER}") or {}
    repos = api(f"/users/{USER}/repos?per_page=100&sort=updated") or []
    events = api(f"/users/{USER}/events/public?per_page=100") or []

    commits = api(f"/search/commits?q=author:{USER}") or {}
    prs = api(f"/search/issues?q=author:{USER}+type:pr") or {}
    issues = api(f"/search/issues?q=author:{USER}+type:issue") or {}

    # 近 14 天活动（按北京时间归档）
    start = TODAY - timedelta(days=13)
    days = Counter()
    for ev in events:
        try:
            d = datetime.fromisoformat(ev["created_at"].replace("Z", "+00:00")).astimezone(CST).date()
        except (KeyError, ValueError):
            continue
        if start <= d <= TODAY:
            count = len(ev.get("payload", {}).get("commits", [])) if ev.get("type") == "PushEvent" else 1
            days[d] += max(count, 1)

    # 语言占比（最多查询 8 个仓库）
    langs = Counter()
    for repo in repos[:8]:
        data = api(f"/repos/{repo['full_name']}/languages")
        if isinstance(data, dict):
            for lang, size in data.items():
                langs[lang] += int(size)

    # 文件构成（当没有语言统计时，回退到主页仓库的文件类型）
    files = Counter()
    tree = api(f"/repos/{USER}/{USER}/git/trees/main?recursive=1")
    if isinstance(tree, dict):
        for item in tree.get("tree", []):
            if item.get("type") == "blob":
                suffix = Path(item.get("path", "")).suffix.lower() or "other"
                files[suffix] += 1

    p_user = f"/users/{USER}"
    p_repos = f"/users/{USER}/repos?per_page=100&sort=updated"
    p_events = f"/users/{USER}/events/public?per_page=100"
    p_commits = f"/search/commits?q=author:{USER}"
    p_prs = f"/search/issues?q=author:{USER}+type:pr"
    p_issues = f"/search/issues?q=author:{USER}+type:issue"
    p_tree = f"/repos/{USER}/{USER}/git/trees/main?recursive=1"

    joined = datetime.fromisoformat(user["created_at"].replace("Z", "+00:00")).astimezone(CST).date() if user.get("created_at") else FALLBACK["joined"]
    repo = repos[0] if repos else FALLBACK["repo"]
    pushed = datetime.fromisoformat(repo["pushed_at"].replace("Z", "+00:00")).astimezone(CST).date() if repo.get("pushed_at") else FALLBACK["pushed"]

    return {
        "today": TODAY,
        "joined": FALLBACK["joined"] if p_user in FAILED else joined,
        "days": (TODAY - (FALLBACK["joined"] if p_user in FAILED else joined)).days,
        "repos": FALLBACK["repos"] if p_user in FAILED else num(user.get("public_repos")),
        "followers": FALLBACK["followers"] if p_user in FAILED else num(user.get("followers")),
        "stars": FALLBACK["stars"] if p_repos in FAILED else sum(num(r.get("stargazers_count")) for r in repos),
        "commits": FALLBACK["commits"] if p_commits in FAILED else num(commits.get("total_count")),
        "prs": FALLBACK["prs"] if p_prs in FAILED else num(prs.get("total_count")),
        "issues": FALLBACK["issues"] if p_issues in FAILED else num(issues.get("total_count")),
        "activity": [0] * 14 if p_events in FAILED else [days[start + timedelta(days=i)] for i in range(14)],
        "activity_start": start,
        "langs": langs,
        "files": FALLBACK["files"] if p_tree in FAILED and not files else files,
        "repo": repo,
        "pushed": FALLBACK["pushed"] if p_repos in FAILED else pushed,
    }


def tile(i: int, icon: str, color: str, label: str, value: str, hint: str, bars: list[float]) -> str:
    delay = f"{i * 0.08:.2f}s"
    sweep_delay = f"{1.2 + i * 0.1:.2f}s"
    parts = [
        f'<g class="in" style="animation-delay:{delay}" transform="translate({i * 132} 0)">',
        '<rect class="card" x="4.5" y="4.5" width="123" height="87" rx="12"/>',
        f'<rect class="sweep" x="-70" y="0" width="70" height="96" fill="url(#swg)" clip-path="url(#cs)" style="animation-delay:{sweep_delay}"/>',
        f'<g transform="translate(16 15) scale(.5833)" fill="none" stroke="var({color})" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[icon]}</g>',
        f'<text class="mute" x="36" y="26" font-size="12">{esc(label)}</text>',
        f'<text class="mono" x="16" y="54" font-size="24" font-weight="700">{esc(value)}</text>',
        f'<text class="faint" x="16" y="69" font-size="10">{esc(hint)}</text>',
    ]
    if any(b > 0 for b in bars):
        for j, h in enumerate(bars[:7]):
            height = max(3.0, 3.0 + h * 5.0)
            op = ".85" if h >= max(bars) else ".3"
            parts.append(
                f'<rect class="rise" x="{16 + j * 8:.1f}" y="{83 - height:.1f}" width="6" height="{height:.1f}" rx="1.5" fill="var({color})" opacity="{op}" style="animation-delay:{0.28 + j * 0.02:.2f}s"/>'
            )
    else:
        parts.append('<rect x="16" y="80" width="86" height="3" rx="1.5" fill="var(--line)"/>')
    parts.append("</g>")
    return "".join(parts)


def card_stats(d: dict) -> str:
    bars_repos = [1.0, 0.2, 0.2, 0.2, 0.2]
    bars_commits = [0.2, 0.2, 0.4, 0.9, 0.2, 0.2]
    tiles = [
        tile(0, "repo", "--cy", "公开仓库", fmt(d["repos"]), "Public repos", bars_repos),
        tile(1, "commit", "--pk", "提交", fmt(d["commits"]), "Total commits", bars_commits),
        tile(2, "star", "--or", "Star", fmt(d["stars"]), "Stars earned", [0] * 7),
        tile(3, "pr", "--pu", "PR", fmt(d["prs"]), "Pull requests", [0] * 7),
        tile(4, "issue", "--gr", "Issue", fmt(d["issues"]), "Issues opened", [0] * 7),
        tile(5, "people", "--cy", "关注者", fmt(d["followers"]), "Followers", [0] * 7),
    ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="792" height="96" viewBox="0 0 792 96" role="img" aria-label="{USER} 的 GitHub 数据卡片">'
        f'<style>{CSS}</style><defs>{DEFS}</defs>{"".join(tiles)}</svg>\n'
    )


def card_timeline(d: dict) -> str:
    joined = d["joined"].strftime("%Y.%m")
    pushed = d["pushed"].strftime("%Y.%m")
    today = d["today"].strftime("%Y.%m")
    body = (
        '<g class="in">'
        '<rect class="card" x="4.5" y="4.5" width="783" height="75" rx="12"/>'
        f'<g transform="translate(20 18)" fill="none" stroke="var(--pu)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS["code"]}</g>'
        '<text x="52" y="30" font-size="15" font-weight="700">GitHub 时间线</text>'
        f'<text class="mute" x="168" y="30" font-size="12">{d["days"]} 天 · 从 {joined} 到 {today}</text>'
        f'<text class="faint mono" x="772" y="30" text-anchor="end" font-size="11">@{USER}</text>'
        '<rect class="grow" x="24" y="55" width="744" height="3" rx="1.5" fill="url(#tl)"/>'
        '<circle cx="24" cy="56.5" r="4" fill="var(--cy)"/>'
        '<circle cx="384" cy="56.5" r="4" fill="var(--pu)"/>'
        '<circle cx="768" cy="56.5" r="4" fill="var(--pk)"/>'
        f'<text class="faint mono" x="24" y="72" font-size="10">{joined} 加入 GitHub</text>'
        f'<text class="mute mono" x="384" y="72" text-anchor="middle" font-size="10">{pushed} 最近推送</text>'
        f'<text class="faint mono" x="768" y="72" text-anchor="end" font-size="10">{today} 更新主页</text>'
        "</g>"
    )
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="792" height="84" viewBox="0 0 792 84" role="img" aria-label="{USER} 的 GitHub 时间线"><style>{CSS}</style><defs>{DEFS}</defs>{body}</svg>\n'


def card_latest(d: dict) -> str:
    pushed = d["pushed"].strftime("%Y.%m")
    items = [
        ("repo", "--cy", f"{USER}/{USER}", "个人 GitHub 主页仓库"),
        ("zap", "--pk", "hero-banner.svg", "星空光晕 · 打字机动效横幅"),
        ("star", "--or", "cards-stats.svg", "六联 GitHub 数据卡片"),
        ("activity", "--gr", "cards-activity.svg", "近 14 天活动走势"),
        ("code", "--pu", "update_cards.py", "卡片自动生成脚本"),
        ("commit", "--cy", "update-readme.yml", "每日自动更新工作流"),
    ]
    rows = (len(items) + 1) // 2
    height = 40 + rows * 62
    parts = [
        '<g class="in">',
        '<text x="20" y="22" font-size="15" font-weight="700">最近更新</text>',
        f'<text class="faint mono" x="772" y="22" text-anchor="end" font-size="11">{USER}/{USER} · {pushed}</text>',
    ]
    for i, (icon, color, title, desc) in enumerate(items):
        col, row = i % 2, i // 2
        x = 4.5 + col * 396
        y = 36.5 + row * 62
        parts.append(
            f'<g class="in" style="animation-delay:{i * 0.06:.2f}s">'
            f'<rect class="card" x="{x}" y="{y}" width="387" height="56" rx="12"/>'
            f'<g transform="translate({x + 14} {y + 17}) scale(.5833)" fill="none" stroke="var({color})" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[icon]}</g>'
            f'<text x="{x + 40}" y="{y + 24}" font-size="13" font-weight="700">{esc(title)}</text>'
            f'<text class="mute" x="{x + 40}" y="{y + 41}" font-size="11">{esc(desc)}</text>'
            "</g>"
        )
    parts.append("</g>")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="792" height="{height}" viewBox="0 0 792 {height}" role="img" aria-label="最近更新">'
        f'<style>{CSS}</style><defs>{DEFS}</defs>{"".join(parts)}</svg>\n'
    )


def card_activity(d: dict) -> str:
    values = d["activity"]
    mx = max(values) if values else 0
    start = d["activity_start"]
    parts = [
        '<g class="in">',
        '<rect class="card" x="4.5" y="4.5" width="783" height="75" rx="12"/>',
        f'<g transform="translate(20 18)" fill="none" stroke="var(--gr)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS["activity"]}</g>',
        '<text x="52" y="30" font-size="15" font-weight="700">近 14 天 GitHub 走势</text>',
        f'<text class="mute" x="212" y="30" font-size="12">{"暂无公开活动" if mx == 0 else f"共 {sum(values)} 次公开活动"}</text>',
        f'<text class="faint mono" x="772" y="30" text-anchor="end" font-size="11">{start.strftime("%m.%d")} — {d["today"].strftime("%m.%d")}</text>',
    ]
    for i, v in enumerate(values):
        x = 24 + i * 53.4
        h = 4.0 if mx == 0 else 4.0 + (v / mx) * 20.0
        color = "var(--line)" if v == 0 else "var(--gr)"
        op = ".7" if v == 0 else ".9"
        parts.append(f'<rect class="rise" x="{x:.1f}" y="{62 - h:.1f}" width="36" height="{h:.1f}" rx="4" fill="{color}" opacity="{op}" style="animation-delay:{0.2 + i * 0.03:.2f}s"/>')
        if i % 2 == 0 or i == 13:
            day = start + timedelta(days=i)
            parts.append(f'<text class="faint mono" x="{x + 18:.1f}" y="72" text-anchor="middle" font-size="9">{day.strftime("%m/%d")}</text>')
    parts.append("</g>")
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="792" height="84" viewBox="0 0 792 84" role="img" aria-label="近 14 天 GitHub 走势"><style>{CSS}</style><defs>{DEFS}</defs>{"".join(parts)}</svg>\n'


def card_langs(d: dict) -> str:
    counts = d["langs"] if d["langs"] else d["files"]
    is_files = not d["langs"]
    title = "文件构成" if is_files else "语言占比"
    subtitle = "按仓库文件类型统计" if is_files else "按自有仓库代码字节统计"
    total = sum(counts.values()) or 1
    items = counts.most_common(6)
    palette = ["--cy", "--pu", "--pk", "--gr", "--or", "--mute"]
    label_map = {
        ".md": "Markdown", ".svg": "SVG", ".gif": "GIF", ".py": "Python",
        ".js": "JavaScript", ".ts": "TypeScript", ".json": "JSON", ".yml": "YAML",
    }
    parts = [
        '<g class="in">',
        '<rect class="card" x="4.5" y="4.5" width="783" height="75" rx="12"/>',
        f'<g transform="translate(20 18)" fill="none" stroke="var(--pk)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS["code"]}</g>',
        f'<text x="52" y="30" font-size="15" font-weight="700">{title}</text>',
        f'<text class="mute" x="150" y="30" font-size="12">{subtitle}</text>',
        f'<text class="faint mono" x="772" y="30" text-anchor="end" font-size="11">{esc(" · ".join(label_map.get(k, k.lstrip(".").upper() if is_files else k) for k, _ in items[:4]))}</text>',
        '<rect x="24" y="43" width="744" height="9" rx="4.5" fill="var(--line)"/>',
    ]
    offset = 24.0
    for i, (key, val) in enumerate(items):
        w = 744.0 * val / total
        parts.append(f'<rect class="grow" x="{offset:.1f}" y="43" width="{w:.1f}" height="9" rx="3" fill="var({palette[i % len(palette)]})" opacity=".85" style="animation-delay:{0.15 + i * 0.06:.2f}s"/>')
        lx = min(offset, 720)
        parts.append(f'<text class="faint mono" x="{lx:.1f}" y="69" font-size="10">{esc(label_map.get(key, key.lstrip(".").upper() if is_files else key))} {round(val * 100 / total)}%</text>')
        offset += w
    parts.append("</g>")
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="792" height="84" viewBox="0 0 792 84" role="img" aria-label="{title}"><style>{CSS}</style><defs>{DEFS}</defs>{"".join(parts)}</svg>\n'


def main():
    d = fetch_data()
    files = {
        "cards-stats.svg": card_stats(d),
        "cards-timeline.svg": card_timeline(d),
        "cards-activity.svg": card_activity(d),
        "cards-langs.svg": card_langs(d),
        "cards-latest.svg": card_latest(d),
    }
    for name, content in files.items():
        (ROOT / name).write_text(content, encoding="utf-8")
        print(f"  wrote {name}")
    print(f"Done · {d['today'].isoformat()} (Beijing time)")


if __name__ == "__main__":
    main()
