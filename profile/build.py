#!/usr/bin/env python3
"""Rebuild the live images of the GitHub profile README.

Daily run (see .github/workflows/profile.yml):

    python profile/build.py --user AMiR-Mofateh --out dist --readme README.md

writes into --out
    skill-graph-{dark,light}.svg   the skill graph described in profile/skills.toml
    activity-{dark,light}.svg      contribution line graph for the last 12 months
    pacman-contribution-graph{,-dark}.svg   a perfect game of Pac-Man on the contribution calendar
    pin-<n>-{dark,light}.svg       one card per pinned repository (profile/projects.toml)
and refreshes the PINNED block of README.md so every card links to its repository.

    python profile/build.py --header assets

re-renders the static banner assets/header-{dark,light}.svg.

Only the Python standard library is used, so the workflow needs no installs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import random
import re
import sys
import tomllib
import traceback
import urllib.request
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://api.github.com"
SANS = "'Segoe UI', Ubuntu, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'Cascadia Code', 'Fira Code', Consolas, 'DejaVu Sans Mono', monospace"

PIN_START = "<!-- PINNED:START -->"
PIN_END = "<!-- PINNED:END -->"

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "faint": "#21262d",
        "link": "#58a6ff",
        "glow": 4.0,
        "colors": {
            "violet": "#bc8cff",
            "green": "#3fb950",
            "blue": "#58a6ff",
            "orange": "#f0883e",
            "red": "#ff7b72",
            "cyan": "#39c5cf",
        },
    },
    "light": {
        "bg": "#ffffff",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#59636e",
        "faint": "#eaeef2",
        "link": "#0969da",
        "glow": 1.6,
        "colors": {
            "violet": "#8250df",
            "green": "#1a7f37",
            "blue": "#0969da",
            "orange": "#bc4c00",
            "red": "#cf222e",
            "cyan": "#1b7c83",
        },
    },
}

LANGUAGE_COLORS = {
    "Python": "#3572A5",
    "C++": "#f34b7d",
    "C": "#555555",
    "C#": "#178600",
    "Java": "#b07219",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "HTML": "#e34c26",
    "CSS": "#663399",
    "Jupyter Notebook": "#DA5B0B",
    "TSQL": "#e38c00",
    "PLpgSQL": "#336790",
    "Shell": "#89e051",
    "PowerShell": "#012456",
    "CMake": "#DA3434",
    "Go": "#00ADD8",
    "Rust": "#dea584",
    "Verilog": "#b2b7f8",
    "VHDL": "#adb2cb",
    "Assembly": "#6E4C13",
}

# GitHub Octicons (MIT licence), 16 px grid
ICON_REPO = (
    "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 "
    "0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 "
    "0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 "
    "0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z"
)
ICON_STAR = (
    "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 "
    "0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611"
    "L7.327.668A.75.75 0 0 1 8 .25Zm0 2.445L6.615 5.5a.75.75 0 0 1-.564.41l-3.097.45 2.24 2.184a.75.75 0 0 1 .216.664"
    "l-.528 3.084 2.769-1.456a.75.75 0 0 1 .698 0l2.77 1.456-.53-3.084a.75.75 0 0 1 .216-.664l2.24-2.183-3.096-.45"
    "a.75.75 0 0 1-.564-.41L8 2.694Z"
)
ICON_FORK = (
    "M5 5.372v.878c0 .414.336.75.75.75h4.5a.75.75 0 0 0 .75-.75v-.878a2.25 2.25 0 1 1 1.5 0v.878a2.25 2.25 0 0 1"
    "-2.25 2.25h-1.5v2.128a2.251 2.251 0 1 1-1.5 0V8.5h-1.5A2.25 2.25 0 0 1 3.5 6.25v-.878a2.25 2.25 0 1 1 1.5 0Z"
    "M5 3.25a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Zm6.75.75a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm-3 8.75a.75.75 "
    "0 1 0-1.5 0 .75.75 0 0 0 1.5 0Z"
)

BASE_CSS = """
@keyframes pop { from { opacity: 0; transform: scale(.25); } to { opacity: 1; transform: scale(1); } }
@keyframes draw { from { stroke-dashoffset: 100; } to { stroke-dashoffset: 0; } }
@keyframes flow { from { stroke-dashoffset: 100; } to { stroke-dashoffset: 0; } }
@keyframes fade { from { opacity: 0; } to { opacity: 1; } }
@keyframes rise { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
@keyframes halo { 0%, 100% { opacity: .6; transform: scale(1); } 60% { opacity: 0; transform: scale(1.7); } }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes blink { 0%, 100% { opacity: 1; } 50% { opacity: .25; } }
.pop { animation: pop .7s cubic-bezier(.2, .8, .25, 1.25) both; transform-box: fill-box; transform-origin: center; }
.draw { stroke-dasharray: 100; animation: draw 1.1s ease-out both; }
.pulse { stroke-dasharray: 4 96; stroke-linecap: round; animation: flow 3.4s linear infinite; }
.halo { animation: halo 3s ease-out infinite; transform-box: fill-box; transform-origin: center; }
.spin { animation: spin 16s linear infinite; transform-box: fill-box; transform-origin: center; }
.fade { animation: fade .9s ease-out both; }
.rise { animation: rise .9s ease-out both; }
.blink { animation: blink 2.4s ease-in-out infinite; }
@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
"""


# ──────────────────────────────────────────────────────────────── data ──

def http(url, token=None, payload=None, accept="application/vnd.github+json"):
    headers = {"User-Agent": "profile-readme-builder", "Accept": accept}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=40) as response:
        return response.read().decode("utf-8")


def rest(path, token):
    return json.loads(http(API + path, token))


def graphql(query, variables, token):
    result = json.loads(http(API + "/graphql", token, {"query": query, "variables": variables}))
    if result.get("errors"):
        raise RuntimeError(result["errors"][0].get("message", "GraphQL error"))
    return result["data"]


PROFILE_QUERY = """
query($login: String!) {
  user(login: $login) {
    pinnedItems(first: 6, types: REPOSITORY) {
      nodes {
        ... on Repository {
          nameWithOwner
          url
          description
          stargazerCount
          forkCount
          pushedAt
          primaryLanguage { name color }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch_profile(login, token):
    """Pinned repositories and the daily contribution counts of the last year."""
    if token:
        try:
            user = graphql(PROFILE_QUERY, {"login": login}, token)["user"]
            pinned = []
            for node in user["pinnedItems"]["nodes"]:
                language = node["primaryLanguage"] or {}
                pinned.append({
                    "full_name": node["nameWithOwner"],
                    "url": node["url"],
                    "description": node["description"] or "",
                    "stars": node["stargazerCount"],
                    "forks": node["forkCount"],
                    "pushed_at": node["pushedAt"],
                    "language": language.get("name"),
                    "language_color": language.get("color"),
                })
            calendar = user["contributionsCollection"]["contributionCalendar"]
            days = [
                (dt.date.fromisoformat(day["date"]), day["contributionCount"])
                for week in calendar["weeks"]
                for day in week["contributionDays"]
            ]
            return pinned, days
        except Exception as error:  # fall back to the public pages below
            print(f"GraphQL unavailable ({error}); reading the public profile instead", file=sys.stderr)
    return scrape_pinned(login, token), scrape_contributions(login)


def scrape_pinned(login, token):
    page = http(f"https://github.com/{login}", accept="text/html")
    block = re.search(r"js-pinned-items-reorder-container.*?</ol>", page, re.S)
    names = []
    for link in re.findall(r'href="/([\w.-]+/[\w.-]+)"', block.group(0) if block else ""):
        if link not in names:
            names.append(link)
    pinned = []
    for full_name in names[:6]:
        info = rest(f"/repos/{full_name}", token)
        pinned.append({
            "full_name": info["full_name"],
            "url": info["html_url"],
            "description": info["description"] or "",
            "stars": info["stargazers_count"],
            "forks": info["forks_count"],
            "pushed_at": info["pushed_at"],
            "language": info["language"],
            "language_color": LANGUAGE_COLORS.get(info["language"] or ""),
        })
    return pinned


def scrape_contributions(login):
    page = http(f"https://github.com/users/{login}/contributions", accept="text/html")
    cell_dates = {}
    for cell in re.findall(r"<td[^>]*data-date=[^>]*>", page):
        date_match = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', cell)
        id_match = re.search(r'id="([^"]+)"', cell)
        if date_match and id_match:
            cell_dates[id_match.group(1)] = dt.date.fromisoformat(date_match.group(1))
    days = []
    for target, label in re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]*)</tool-tip>', page):
        if target in cell_dates:
            count_match = re.match(r"\s*(\d+)\s+contribution", label)
            days.append((cell_dates[target], int(count_match.group(1)) if count_match else 0))
    return sorted(days)


def fetch_language_bytes(login, token, extra_repos):
    """Bytes per language over my own repositories plus the pinned ones."""
    repos = rest(f"/users/{login}/repos?per_page=100&type=owner", token)
    names = [
        repo["full_name"]
        for repo in repos
        if not repo["fork"] and not repo.get("archived") and repo["name"].lower() != login.lower()
    ]
    for name in extra_repos:
        if name not in names:
            names.append(name)
    totals = {}
    for name in names:
        try:
            languages = rest(f"/repos/{name}/languages", token)
        except Exception as error:
            print(f"languages of {name} unavailable: {error}", file=sys.stderr)
            continue
        for language, size in languages.items():
            totals[language] = totals.get(language, 0) + size
    return totals, len(names)


# ──────────────────────────────────────────────────────────── helpers ──

NARROW = set("fijlrtI.,:;'|!()[]{} ·•-/")
WIDE = set("mwMW@%&")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


def text_width(text, size, bold=False):
    """Rough rendered width of a sans-serif string, good enough for layout."""
    units = 0.0
    for char in text:
        if char in NARROW:
            units += 0.32
        elif char in WIDE:
            units += 0.86
        elif char.isupper() or char.isdigit():
            units += 0.63
        else:
            units += 0.54
    return units * size * (1.07 if bold else 1.0)


def mono_width(text, size):
    """Width of a string in a monospace font (every glyph is ~0.6 em wide)."""
    return len(text) * size * 0.6


def clean(text):
    return re.sub(r"\s+", " ", EMOJI.sub("", text or "")).strip()


def wrap(text, size, max_width, max_lines):
    words = text.split()
    lines = []
    current = ""
    index = 0
    while index < len(words) and len(lines) < max_lines:
        trial = f"{current} {words[index]}" if current else words[index]
        if text_width(trial, size) <= max_width or not current:
            current = trial
            index += 1
        else:
            lines.append(current)
            current = ""
    if current and len(lines) < max_lines:
        lines.append(current)
    if index < len(words) and lines:
        last = lines[-1]
        while last and text_width(last + "…", size) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip(" ,;:-—") + "…"
    return lines


def fit(text, size, max_width, bold=False):
    if text_width(text, size, bold) <= max_width:
        return text
    while text and text_width(text + "…", size, bold) > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


def stable_unit(key):
    """Deterministic pseudo-random number in [0, 1) derived from a string."""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") / 2 ** 32


def clamp(value, low, high):
    return max(low, min(high, value))


def svg_open(width, height, title, extra_css=""):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">'
        f"<title>{escape(title)}</title><style>{BASE_CSS}{extra_css}</style>"
    )


def glow_filter(theme, name="glow"):
    return (
        f'<filter id="{name}" x="-60%" y="-60%" width="220%" height="220%">'
        f'<feGaussianBlur stdDeviation="{theme["glow"]}" result="blur"/>'
        '<feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
    )


def relative_age(timestamp, today):
    if not timestamp:
        return ""
    days = (today - dt.date.fromisoformat(timestamp[:10])).days
    if days <= 0:
        return "updated today"
    if days == 1:
        return "updated yesterday"
    if days < 45:
        return f"updated {days} days ago"
    if days < 365:
        return f"updated {round(days / 30)} months ago"
    return "updated over a year ago"


# ────────────────────────────────────────────────────────── skill graph ──

GRAPH_W, GRAPH_H = 880, 520
GRAPH_BOUNDS = (24, 58, 856, 476)  # left, top, right, bottom of the drawing area


def prepare_skill_graph(config, language_bytes):
    """Vertices, edges and a deterministic force-directed layout."""
    total_bytes = sum(language_bytes.values()) or 1
    left, top, right, bottom = GRAPH_BOUNDS
    nodes = [{
        "id": "center",
        "kind": "center",
        "label": config["center"]["label"],
        "r": 34.0,
        "fixed": True,
        "x": (left + right) / 2,
        "y": (top + bottom) / 2,
    }]
    edges = []
    for domain in config["domains"]:
        anchor_x, anchor_y = domain["anchor"]
        nodes.append({
            "id": domain["id"],
            "kind": "domain",
            "label": domain["label"],
            "color": domain["color"],
            "w": text_width(domain["label"], 13.5, bold=True) + 34,
            "r": 16.0,
            "fixed": True,
            "x": left + anchor_x * (right - left),
            "y": top + anchor_y * (bottom - top),
        })
        edges.append(("center", domain["id"]))
    domain_ids = {domain["id"] for domain in config["domains"]}
    for skill in config["skills"]:
        languages = skill.get("language", [])
        if isinstance(languages, str):
            languages = [languages]
        share = sum(language_bytes.get(name, 0) for name in languages) / total_bytes
        links = [link for link in skill["links"] if link in domain_ids]
        radius = 9.0 + 2.5 * (len(links) - 1) + 17.0 * math.sqrt(share)
        share_label = f"{share * 100:.0f}% of my code" if share >= 0.005 else ""
        nodes.append({
            "id": "skill:" + skill["label"],
            "kind": "skill",
            "label": skill["label"],
            "links": links,
            "share": share,
            "share_label": share_label,
            "r": radius,
            "label_w": max(text_width(skill["label"], 12.5, bold=True), text_width(share_label, 10.5) * 1.1),
            "fixed": False,
        })
        for link in links:
            edges.append((link, "skill:" + skill["label"]))
    layout(nodes, edges)
    return nodes, edges


def node_box(node):
    """Bounding box of a vertex and its label, relative to its centre."""
    if node["kind"] == "skill":
        half = max(node["r"], node["label_w"] / 2) + 5
        bottom = node["r"] + 19 + (13 if node["share_label"] else 0)
        return (-half, -node["r"] - 4, half, bottom)
    if node["kind"] == "domain":
        return (-node["w"] / 2 - 6, -21, node["w"] / 2 + 6, 21)
    return (-node["r"] - 8, -node["r"] - 8, node["r"] + 8, node["r"] + 8)


def point_to_segment(px, py, a, b):
    ax, ay, bx, by = a["x"], a["y"], b["x"], b["y"]
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy or 1.0
    t = clamp(((px - ax) * dx + (py - ay) * dy) / length_sq, 0.0, 1.0)
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), cx, cy


def layout(nodes, edges, iterations=900):
    """Spring/repulsion layout; the centre and the domain hubs stay pinned."""
    left, top, right, bottom = GRAPH_BOUNDS
    by_id = {node["id"]: node for node in nodes}
    neighbours = {node["id"]: [] for node in nodes}
    for a, b in edges:
        neighbours[a].append(b)
        neighbours[b].append(a)
    for node in nodes:
        node["box"] = node_box(node)
    center = by_id["center"]
    free = [node for node in nodes if not node["fixed"]]
    for node in free:
        hubs = [by_id[other] for other in neighbours[node["id"]]]
        mean_x = sum(hub["x"] for hub in hubs) / len(hubs)
        mean_y = sum(hub["y"] for hub in hubs) / len(hubs)
        out_x, out_y = mean_x - center["x"], mean_y - center["y"]
        norm = math.hypot(out_x, out_y) or 1.0
        angle = stable_unit(node["id"]) * 2 * math.pi
        node["x"] = mean_x + out_x / norm * 70 + math.cos(angle) * 40
        node["y"] = mean_y + out_y / norm * 50 + math.sin(angle) * 40
    for step in range(iterations):
        heat = 1.0 - step / iterations
        limit = 1.2 + 9.0 * heat
        for node in free:
            force_x = force_y = 0.0
            for other_id in neighbours[node["id"]]:
                other = by_id[other_id]
                dx, dy = other["x"] - node["x"], other["y"] - node["y"]
                distance = math.hypot(dx, dy) or 0.01
                pull = 0.05 * (distance - (95 + node["r"]))
                force_x += dx / distance * pull
                force_y += dy / distance * pull
            ax0, ay0, ax1, ay1 = node["box"]
            for other in nodes:
                if other is node:
                    continue
                dx, dy = node["x"] - other["x"], node["y"] - other["y"]
                distance_sq = dx * dx + dy * dy + 1.0
                push = 2400.0 / (distance_sq * math.sqrt(distance_sq))
                force_x += dx * push
                force_y += dy * push
                bx0, by0, bx1, by1 = other["box"]
                overlap_x = min(node["x"] + ax1, other["x"] + bx1) - max(node["x"] + ax0, other["x"] + bx0)
                overlap_y = min(node["y"] + ay1, other["y"] + by1) - max(node["y"] + ay0, other["y"] + by0)
                if overlap_x > 0 and overlap_y > 0:
                    if overlap_x < overlap_y:
                        force_x += math.copysign(overlap_x * 0.55, dx or stable_unit(node["id"]) - 0.5)
                    else:
                        force_y += math.copysign(overlap_y * 0.55, dy or stable_unit(node["id"]) - 0.5)
            for a, b in edges:
                if node["id"] in (a, b):
                    continue
                distance, closest_x, closest_y = point_to_segment(node["x"], node["y"], by_id[a], by_id[b])
                clearance = node["r"] + 12
                if distance < clearance:
                    away_x, away_y = node["x"] - closest_x, node["y"] - closest_y
                    norm = math.hypot(away_x, away_y) or 1.0
                    force_x += away_x / norm * (clearance - distance) * 0.45
                    force_y += away_y / norm * (clearance - distance) * 0.45
            node["x"] = clamp(node["x"] + clamp(force_x, -limit, limit), left - ax0, right - ax1)
            node["y"] = clamp(node["y"] + clamp(force_y, -limit, limit), top - ay0, bottom - ay1)


def graph_metrics(nodes, edges):
    adjacency = {node["id"]: set() for node in nodes}
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    vertices, edge_count = len(nodes), len(edges)
    density = 2 * edge_count / (vertices * (vertices - 1)) if vertices > 1 else 0.0
    diameter = 0
    depth_from_center = {}
    for source in adjacency:
        distances = {source: 0}
        queue = [source]
        for current in queue:
            for neighbour in adjacency[current]:
                if neighbour not in distances:
                    distances[neighbour] = distances[current] + 1
                    queue.append(neighbour)
        diameter = max(diameter, max(distances.values()))
        if source == "center":
            depth_from_center = distances
    return vertices, edge_count, density, diameter, depth_from_center


def curve(a, b, bend):
    mid_x, mid_y = (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2
    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
    length = math.hypot(dx, dy) or 1.0
    control_x = mid_x - dy / length * bend * length
    control_y = mid_y + dx / length * bend * length
    return f"M{a['x']:.1f} {a['y']:.1f}Q{control_x:.1f} {control_y:.1f} {b['x']:.1f} {b['y']:.1f}"


def arc(radius, start, end):
    a0, a1 = math.radians(start - 90), math.radians(end - 90)
    large = 1 if end - start > 180 else 0
    return (
        f"M{radius * math.cos(a0):.2f} {radius * math.sin(a0):.2f}"
        f"A{radius:.2f} {radius:.2f} 0 {large} 1 {radius * math.cos(a1):.2f} {radius * math.sin(a1):.2f}"
    )


def render_skill_graph(nodes, edges, theme_name, footer):
    theme = THEMES[theme_name]
    colors = theme["colors"]
    by_id = {node["id"]: node for node in nodes}
    domain_color = {node["id"]: colors[node["color"]] for node in nodes if node["kind"] == "domain"}
    vertices, edge_count, density, diameter, depth = graph_metrics(nodes, edges)
    order = {node["id"]: index for index, node in enumerate(nodes)}

    def appear(node_id):
        level = depth.get(node_id, 2)
        return 0.15 + level * 0.45 + (order[node_id] % 16) * 0.05

    css = f"""
.label {{ font: 600 12.5px {SANS}; fill: {theme['text']}; text-anchor: middle;
          paint-order: stroke; stroke: {theme['bg']}; stroke-width: 4px; stroke-linejoin: round; }}
.share {{ font: 500 10.5px {MONO}; fill: {theme['muted']}; text-anchor: middle;
          paint-order: stroke; stroke: {theme['bg']}; stroke-width: 3px; stroke-linejoin: round; }}
.domain {{ font: 700 13.5px {SANS}; text-anchor: middle; }}
.core {{ font: 800 15px {SANS}; fill: #ffffff; text-anchor: middle; letter-spacing: .5px; }}
.head {{ font: 700 14px {MONO}; fill: {theme['text']}; }}
.note {{ font: 400 11.5px {MONO}; fill: {theme['muted']}; }}
"""
    out = [svg_open(GRAPH_W, GRAPH_H, "Skill graph of AMiR Mohammad Mofateh", css)]
    out.append("<defs>")
    out.append(glow_filter(theme))
    out.append(
        '<linearGradient id="core" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{colors["violet"]}"/>'
        f'<stop offset=".55" stop-color="{colors["blue"]}"/>'
        f'<stop offset="1" stop-color="{colors["green"]}"/></linearGradient>'
    )
    out.append("</defs>")
    out.append(
        f'<rect x=".5" y=".5" width="{GRAPH_W - 1}" height="{GRAPH_H - 1}" rx="14" '
        f'fill="{theme["bg"]}" stroke="{theme["border"]}"/>'
    )
    out.append(
        f'<text x="24" y="36" class="head">G = (V, E)'
        f'<tspan class="note" dx="10">skills are linked to the fields I use them in</tspan></text>'
    )
    out.append(
        f'<text x="{GRAPH_W - 24}" y="36" class="note" text-anchor="end">'
        "node size ∝ share of my code on GitHub</text>"
    )

    # edges: a faint base line that draws itself in, plus a travelling pulse
    base, pulses = [], []
    for a_id, b_id in edges:
        a, b = by_id[a_id], by_id[b_id]
        color = domain_color.get(b_id) or domain_color.get(a_id)
        hub_edge = a_id == "center"
        bend = 0.0 if hub_edge else (0.14 if stable_unit(a_id + b_id) > 0.5 else -0.14)
        path = curve(a, b, bend)
        width = 2.2 if hub_edge else 1.4
        opacity = 0.55 if hub_edge else 0.38
        base.append(
            f'<path d="{path}" pathLength="100" class="draw" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-opacity="{opacity}" style="animation-delay:{appear(a_id) + 0.2:.2f}s"/>'
        )
        offset = -3.4 * stable_unit(b_id + a_id)
        pulses.append(
            f'<path d="{path}" pathLength="100" class="pulse" fill="none" stroke="{color}" '
            f'stroke-width="{width + 1.4:.1f}" style="animation-delay:{offset:.2f}s"/>'
        )
    out.append("<g>" + "".join(base) + "</g>")
    out.append('<g class="fade" style="animation-delay:1.6s">' + "".join(pulses) + "</g>")

    for node in nodes:
        delay = appear(node["id"])
        x, y = node["x"], node["y"]
        if node["kind"] == "center":
            out.append(
                f'<g transform="translate({x:.1f} {y:.1f})">'
                f'<circle class="halo" r="{node["r"]}" fill="none" stroke="url(#core)" stroke-width="2.5"/>'
                f'<g class="pop" style="animation-delay:{delay:.2f}s">'
                f'<circle r="{node["r"]}" fill="url(#core)" filter="url(#glow)"/>'
                f'<text y="5.5" class="core">{escape(node["label"])}</text></g></g>'
            )
        elif node["kind"] == "domain":
            color = domain_color[node["id"]]
            half = node["w"] / 2
            out.append(
                f'<g transform="translate({x:.1f} {y:.1f})"><g class="pop" style="animation-delay:{delay:.2f}s">'
                f'<rect x="{-half:.1f}" y="-16" width="{node["w"]:.1f}" height="32" rx="16" fill="{theme["bg"]}"/>'
                f'<rect x="{-half:.1f}" y="-16" width="{node["w"]:.1f}" height="32" rx="16" fill="{color}" '
                f'fill-opacity=".14" stroke="{color}" stroke-width="1.6" filter="url(#glow)"/>'
                f'<text y="4.8" class="domain" fill="{color}">{escape(node["label"])}</text></g></g>'
            )
        else:
            ring_colors = [domain_color[link] for link in node["links"]]
            radius = node["r"]
            ring = []
            if len(ring_colors) == 1:
                ring.append(f'<circle r="{radius:.1f}" fill="none" stroke="{ring_colors[0]}" stroke-width="2.4"/>')
            else:
                step = 360 / len(ring_colors)
                for index, color in enumerate(ring_colors):
                    ring.append(
                        f'<path d="{arc(radius, index * step + 9, (index + 1) * step - 9)}" fill="none" '
                        f'stroke="{color}" stroke-width="2.6" stroke-linecap="round"/>'
                    )
            share_text = ""
            if node["share_label"]:
                share_text = f'<text y="{radius + 29:.1f}" class="share">{node["share_label"]}</text>'
            out.append(
                f'<g transform="translate({x:.1f} {y:.1f})"><g class="pop" style="animation-delay:{delay:.2f}s">'
                f'<circle r="{radius:.1f}" fill="{theme["bg"]}"/>'
                f'<circle r="{radius:.1f}" fill="{ring_colors[0]}" fill-opacity=".14"/>'
                f'<g class="spin">{"".join(ring)}</g>'
                f'<circle r="{max(2.6, radius * 0.3):.1f}" fill="{ring_colors[0]}"/>'
                f'<text y="{radius + 16:.1f}" class="label">{escape(node["label"])}</text>{share_text}</g></g>'
            )

    metrics = f"|V| = {vertices} · |E| = {edge_count} · density = {density:.3f} · diameter = {diameter}"
    out.append(f'<text x="24" y="{GRAPH_H - 22}" class="note">{metrics}</text>')
    out.append(
        f'<circle cx="{GRAPH_W - 24 - mono_width(footer, 11.5) - 10:.1f}" cy="{GRAPH_H - 26}" r="3.5" '
        f'fill="{colors["green"]}" class="blink"/>'
    )
    out.append(f'<text x="{GRAPH_W - 24}" y="{GRAPH_H - 22}" class="note" text-anchor="end">{escape(footer)}</text>')
    out.append("</svg>")
    return "".join(out)


# ───────────────────────────────────────────────────────────── activity ──

def weekly_totals(days):
    totals = {}
    for day, count in days:
        week_start = day - dt.timedelta(days=(day.weekday() + 1) % 7)  # weeks start on Sunday
        totals[week_start] = totals.get(week_start, 0) + count
    return sorted(totals.items())


def streaks(days, today):
    counts = dict(days)
    cursor = today if counts.get(today, 0) > 0 else today - dt.timedelta(days=1)
    current = 0
    while counts.get(cursor, 0) > 0:
        current += 1
        cursor -= dt.timedelta(days=1)
    longest = run = 0
    for _, count in sorted(days):
        run = run + 1 if count > 0 else 0
        longest = max(longest, run)
    return current, longest


def nice_step(value):
    if value <= 1:
        return 1
    exponent = math.floor(math.log10(value))
    fraction = value / 10 ** exponent
    for nice in (1, 2, 2.5, 5, 10):
        if fraction <= nice:
            return max(1, round(nice * 10 ** exponent))
    return round(10 ** (exponent + 1))


def smooth_path(points):
    """Monotone cubic interpolation (Fritsch-Carlson): smooth, never overshoots."""
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    count = len(points)
    if count < 2:
        return f"M{xs[0]:.1f} {ys[0]:.1f}"
    slopes = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(count - 1)]
    tangents = [slopes[0]]
    for i in range(1, count - 1):
        tangents.append((slopes[i - 1] + slopes[i]) / 2 if slopes[i - 1] * slopes[i] > 0 else 0.0)
    tangents.append(slopes[-1])
    for i in range(count - 1):
        if slopes[i] == 0:
            tangents[i] = tangents[i + 1] = 0.0
            continue
        alpha, beta = tangents[i] / slopes[i], tangents[i + 1] / slopes[i]
        magnitude = alpha * alpha + beta * beta
        if magnitude > 9:
            scale = 3 / math.sqrt(magnitude)
            tangents[i] = scale * alpha * slopes[i]
            tangents[i + 1] = scale * beta * slopes[i]
    path = f"M{xs[0]:.1f} {ys[0]:.1f}"
    for i in range(count - 1):
        h = xs[i + 1] - xs[i]
        path += (
            f"C{xs[i] + h / 3:.1f} {ys[i] + tangents[i] * h / 3:.1f} "
            f"{xs[i + 1] - h / 3:.1f} {ys[i + 1] - tangents[i + 1] * h / 3:.1f} "
            f"{xs[i + 1]:.1f} {ys[i + 1]:.1f}"
        )
    return path


def render_activity(days, theme_name, today):
    theme = THEMES[theme_name]
    colors = theme["colors"]
    width, height = 880, 290
    weeks = weekly_totals(days)[-53:]
    counts = [count for _, count in weeks] or [0, 0]
    total = sum(count for _, count in days)
    current, longest = streaks(days, today)
    best_day, best_count = max(days, key=lambda item: item[1]) if days else (today, 0)

    left, right, top, bottom = 58, width - 30, 112, 236
    step = nice_step(max(counts) / 4)
    y_max = step * 4

    def x_at(index):
        return left + (right - left) * index / max(1, len(counts) - 1)

    def y_at(value):
        return bottom - (bottom - top) * value / y_max

    points = [(x_at(index), y_at(value)) for index, value in enumerate(counts)]
    line = smooth_path(points)
    area = f"{line}L{points[-1][0]:.1f} {bottom}L{points[0][0]:.1f} {bottom}Z"

    css = f"""
.title {{ font: 700 16px {SANS}; fill: {theme['text']}; }}
.sub {{ font: 400 11.5px {MONO}; fill: {theme['muted']}; }}
.value {{ font: 700 21px {SANS}; text-anchor: middle; }}
.key {{ font: 500 10px {MONO}; fill: {theme['muted']}; text-anchor: middle; letter-spacing: .6px; }}
.axis {{ font: 400 10.5px {MONO}; fill: {theme['muted']}; }}
.tag {{ font: 600 11px {MONO}; fill: {theme['text']}; text-anchor: middle;
        paint-order: stroke; stroke: {theme['bg']}; stroke-width: 4px; stroke-linejoin: round; }}
.line {{ stroke-dasharray: 100; animation: draw 2.6s cubic-bezier(.45, 0, .2, 1) .2s both; }}
"""
    out = [svg_open(width, height, "Contribution graph of the last 12 months", css)]
    out.append(
        "<defs>"
        '<linearGradient id="stroke" x1="0" x2="1">'
        f'<stop offset="0" stop-color="{colors["violet"]}"/><stop offset=".5" stop-color="{colors["blue"]}"/>'
        f'<stop offset="1" stop-color="{colors["green"]}"/></linearGradient>'
        '<linearGradient id="area" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{colors["blue"]}" stop-opacity=".32"/>'
        f'<stop offset="1" stop-color="{colors["blue"]}" stop-opacity="0"/></linearGradient>'
        f"{glow_filter(theme)}</defs>"
    )
    out.append(
        f'<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="14" '
        f'fill="{theme["bg"]}" stroke="{theme["border"]}"/>'
    )
    out.append('<text x="28" y="42" class="title">Contribution graph</text>')
    out.append('<text x="28" y="64" class="sub">weekly contributions · last 12 months</text>')

    metrics = [
        (f"{total:,}", "TOTAL", colors["blue"]),
        (f"{current} d", "CURRENT STREAK", colors["green"]),
        (f"{longest} d", "LONGEST STREAK", colors["orange"]),
        (f"{best_count}", f"BEST DAY · {best_day:%b %d}".upper(), colors["violet"]),
    ]
    for index, (value, key, color) in enumerate(metrics):
        center_x = 400 + index * 126
        out.append(
            f'<g class="rise" style="animation-delay:{0.15 + index * 0.12:.2f}s">'
            f'<text x="{center_x}" y="46" class="value" fill="{color}">{escape(value)}</text>'
            f'<text x="{center_x}" y="66" class="key">{escape(key)}</text></g>'
        )

    for level in range(5):
        y = y_at(step * level)
        out.append(
            f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{theme["faint"]}" '
            f'stroke-dasharray="{"0" if level == 0 else "3 5"}"/>'
        )
        out.append(f'<text x="{left - 10}" y="{y + 3.5:.1f}" class="axis" text-anchor="end">{step * level}</text>')

    previous_month = None
    for index, (week_start, _) in enumerate(weeks):
        month = (week_start + dt.timedelta(days=6)).month
        if month != previous_month and previous_month is not None and 30 < x_at(index) < right - 10:
            label = (week_start + dt.timedelta(days=6)).strftime("%b")
            out.append(f'<text x="{x_at(index):.1f}" y="{bottom + 22}" class="axis" text-anchor="middle">{label}</text>')
        previous_month = month

    out.append(f'<path d="{area}" fill="url(#area)" class="fade" style="animation-delay:1.3s"/>')
    out.append(
        f'<path d="{line}" pathLength="100" class="line" fill="none" stroke="url(#stroke)" '
        'stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>'
    )

    if total:
        peak_index = max(range(len(counts)), key=lambda index: counts[index])
        peak_x, peak_y = points[peak_index]
        out.append(
            f'<g class="pop" style="animation-delay:2.4s"><circle cx="{peak_x:.1f}" cy="{peak_y:.1f}" r="4.5" '
            f'fill="{colors["violet"]}" filter="url(#glow)"/>'
            f'<text x="{clamp(peak_x, left + 30, right - 30):.1f}" y="{peak_y - 12:.1f}" class="tag">'
            f"peak week · {counts[peak_index]}</text></g>"
        )
    else:
        out.append(
            f'<text x="{(left + right) / 2}" y="{bottom - 40}" class="sub" text-anchor="middle">'
            "quiet year so far · the graph wakes up with the next commit</text>"
        )
    last_x, last_y = points[-1]
    out.append(
        f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="5" fill="none" stroke="{colors["green"]}" '
        'stroke-width="2" class="halo"/>'
        f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="4" fill="{colors["green"]}" class="pop" '
        'style="animation-delay:2.6s"/>'
    )
    out.append("</svg>")
    return "".join(out)


# ───────────────────────────────────────────────────────── pinned cards ──

CARD_W, CARD_H = 420, 160


def render_card(repo, extra, domains, theme_name, index, today):
    theme = THEMES[theme_name]
    colors = theme["colors"]
    owner, name = repo["full_name"].split("/", 1)
    tags = [domains[tag] for tag in extra.get("tags", []) if tag in domains]
    accents = [colors[tag["color"]] for tag in tags] or [theme["link"]]
    title = fit(extra.get("title") or name, 15, 255, bold=True)
    description = clean(extra.get("description") or repo["description"]) or "No description yet."
    lines = wrap(description, 13, CARD_W - 40, 3)
    language = extra.get("language") or repo["language"] or ""
    language_color = repo.get("language_color") or LANGUAGE_COLORS.get(language) or theme["muted"]
    age = relative_age(repo.get("pushed_at"), today)
    recent = age in ("updated today", "updated yesterday") or (age.endswith("days ago"))

    css = f"""
.title {{ font: 600 15px {SANS}; fill: {theme['link']}; }}
.slug {{ font: 400 11px {MONO}; fill: {theme['muted']}; }}
.desc {{ font: 400 13px {SANS}; fill: {theme['text']}; }}
.meta {{ font: 400 12px {SANS}; fill: {theme['muted']}; }}
.age {{ font: 400 10.5px {MONO}; fill: {theme['muted']}; text-anchor: end; }}
.chip {{ font: 700 10.5px {SANS}; text-anchor: middle; letter-spacing: .3px; }}
"""
    out = [svg_open(CARD_W, CARD_H, f"{repo['full_name']}: {description}", css)]
    stops = "".join(
        f'<stop offset="{position / max(1, len(accents) - 1):.2f}" stop-color="{color}"/>'
        for position, color in enumerate(accents)
    )
    if len(accents) == 1:
        stops = f'<stop offset="0" stop-color="{accents[0]}"/><stop offset="1" stop-color="{accents[0]}" stop-opacity=".15"/>'
    out.append(
        f'<defs><linearGradient id="accent" x1="0" x2="1">{stops}</linearGradient>'
        f'<clipPath id="card"><rect x=".5" y=".5" width="{CARD_W - 1}" height="{CARD_H - 1}" rx="10"/></clipPath></defs>'
    )
    out.append(f'<g class="rise" style="animation-delay:{0.1 + index * 0.12:.2f}s">')
    out.append(
        f'<rect x=".5" y=".5" width="{CARD_W - 1}" height="{CARD_H - 1}" rx="10" '
        f'fill="{theme["bg"]}" stroke="{theme["border"]}"/>'
    )
    out.append(f'<rect width="{CARD_W}" height="3" fill="url(#accent)" clip-path="url(#card)"/>')
    out.append(f'<path transform="translate(20 21)" d="{ICON_REPO}" fill="{theme["muted"]}"/>')
    out.append(f'<text x="44" y="34" class="title">{escape(title)}</text>')
    if age:
        dot_x = CARD_W - 20 - mono_width(age, 10.5) - 9
        dot_color = colors["green"] if recent else theme["muted"]
        out.append(f'<circle cx="{dot_x:.1f}" cy="29.5" r="3.2" fill="{dot_color}" class="{"blink" if recent else ""}"/>')
        out.append(f'<text x="{CARD_W - 20}" y="33" class="age">{escape(age)}</text>')
    out.append(f'<text x="20" y="57" class="slug">{escape(owner)}/{escape(name)}</text>')
    out.append('<text class="desc">')
    for line_index, line in enumerate(lines):
        out.append(f'<tspan x="20" y="{84 + line_index * 18}">{escape(line)}</tspan>')
    out.append("</text>")

    meta_y = CARD_H - 20
    cursor = 20.0
    if language:
        out.append(f'<circle cx="{cursor + 6}" cy="{meta_y - 4}" r="6" fill="{language_color}"/>')
        out.append(f'<text x="{cursor + 18}" y="{meta_y}" class="meta">{escape(language)}</text>')
        cursor += 18 + text_width(language, 12) + 16
    for icon, value in ((ICON_STAR, repo["stars"]), (ICON_FORK, repo["forks"])):
        out.append(
            f'<path transform="translate({cursor:.1f} {meta_y - 12}) scale(.875)" d="{icon}" fill="{theme["muted"]}"/>'
        )
        out.append(f'<text x="{cursor + 19:.1f}" y="{meta_y}" class="meta">{value}</text>')
        cursor += 19 + text_width(str(value), 12) + 16

    chip_x = CARD_W - 20
    for tag in reversed(tags):
        color = colors[tag["color"]]
        chip_w = text_width(tag["short"], 10.5, bold=True) + 18
        chip_x -= chip_w
        out.append(
            f'<rect x="{chip_x:.1f}" y="{meta_y - 14}" width="{chip_w:.1f}" height="19" rx="9.5" '
            f'fill="{color}" fill-opacity=".14" stroke="{color}" stroke-opacity=".55"/>'
            f'<text x="{chip_x + chip_w / 2:.1f}" y="{meta_y - 0.5}" class="chip" fill="{color}">'
            f"{escape(tag['short'])}</text>"
        )
        chip_x -= 6
    out.append("</g></svg>")
    return "".join(out)


def pinned_block(login, pinned):
    base = f"https://raw.githubusercontent.com/{login}/{login}/output"
    lines = ['<p align="center">']
    for index, repo in enumerate(pinned, start=1):
        lines.append(
            f'  <a href="{repo["url"]}"><picture>'
            f'<source media="(prefers-color-scheme: dark)" srcset="{base}/pin-{index}-dark.svg">'
            f'<img alt="{escape(repo["full_name"])}" src="{base}/pin-{index}-light.svg" width="49%">'
            "</picture></a>"
        )
    lines.append("</p>")
    return "\n".join(lines)


def update_readme(readme_path, block):
    original = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(PIN_START) + r".*?" + re.escape(PIN_END), re.S)
    updated = pattern.sub(lambda _: f"{PIN_START}\n{block}\n{PIN_END}", original)
    if updated != original:
        readme_path.write_text(updated, encoding="utf-8", newline="\n")
        print("README pinned block updated")


# ────────────────────────────────────────────────────────────── pac-man ──
#
# One whole game of Pac-Man on the contribution calendar, played while the profile is
# built and replayed as an animation. Every day with a contribution is a dot and the
# busiest days are power pellets.
#
# The ghosts follow fixed rules (the arcade ones: Blinky chases, Pinky ambushes, Inky
# flanks, Clyde keeps his distance), so their answer to any move can be worked out
# beforehand. Pac-Man does exactly that. He follows a short tour through the dots and,
# every few steps, plays the most promising lines of play forward against the ghosts'
# real answers, then walks the start of the best line that survives. If no line
# survives, the last stretch is taken back and another one is tried. The game is played
# several times, the ghosts starting at different points of their rhythm, and the best
# one is published. It is always a perfect run: every dot eaten, never caught, whatever
# the calendar looks like. Should a calendar allow no perfect run against four ghosts,
# three are tried, then two, one and none, which cannot fail.

PAC_COLS, PAC_ROWS = 53, 7
UNIT = 20                       # position units per cell
STEP_TICKS = 4                  # ticks Pac-Man needs per cell; a ghost needs 5, a frightened one 10
PAC_SPEED, GHOST_SPEED, SCARED_SPEED = 5, 4, 2  # units per tick
SAFE_GAP = UNIT                 # Pac-Man never lets a dangerous ghost closer than one cell
EAT_GAP = UNIT // 2             # and swallows a frightened one once they overlap this much
SCATTER_TICKS, CHASE_TICKS = 120, 200
SCARED_TICKS, FLASH_TICKS, RESPAWN_TICKS = 110, 40, 110
LOOKAHEAD = 12                  # steps Pac-Man plays forward before he commits to the first few
KEEP = 24                       # lines of play followed side by side while looking ahead
COMMIT = 4                      # steps of the best line that are played before looking ahead again
STALL = 36                      # steps without a dot after which Pac-Man goes for another one first
PAC_CLOCKS = (0, 53, 107, 160, 213, 267)  # the game is played once from each of these points of the ghosts' rhythm
DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # right, down, left, up
WAIT = 4
GHOST_ORDER = (3, 2, 1, 0)      # the arcade tie-break: up, left, down, right
WAITING, NORMAL, SCARED, DEAD = range(4)
PAC_START = (0, 3)
GHOSTS = (                      # name, colour, first cell, corner to retreat to, tick it sets off
    ("blinky", "red", (52, 3), (52, 0), 0),
    ("pinky", "pink", (50, 1), (0, 0), 40),
    ("inky", "cyan", (50, 5), (52, 6), 80),
    ("clyde", "orange", (48, 3), (0, 6), 120),
)


def calendar_grid(days):
    """The last 53 weeks as grid[column][row] = (date, count); None where the calendar has no day."""
    counts = dict(days)
    if not counts:
        return [[None] * PAC_ROWS for _ in range(PAC_COLS)]
    latest = max(counts)
    week_start = latest - dt.timedelta(days=(latest.weekday() + 1) % 7)  # weeks start on Sunday
    first = week_start - dt.timedelta(weeks=PAC_COLS - 1)
    grid = []
    for column in range(PAC_COLS):
        dates = [first + dt.timedelta(days=column * 7 + row) for row in range(PAC_ROWS)]
        grid.append([(day, counts[day]) if day in counts else None for day in dates])
    return grid


def plan_tour(start, cells):
    """An order in which to visit the cells: nearest first, then 2-opt (turn a stretch of the walk
    around whenever that makes the walk shorter) until nothing improves or the effort runs out."""
    todo = set(cells)
    route = [start]
    while todo:
        x, y = route[-1]
        nearest = min(todo, key=lambda cell: (abs(cell[0] - x) + abs(cell[1] - y), cell))
        todo.remove(nearest)
        route.append(nearest)
    count = len(route)
    for _ in range(2 + 4000 // (count + 20)):
        improved = False
        for i in range(1, count - 1):
            ax, ay = route[i - 1]
            bx, by = route[i]
            for j in range(i + 1, count):
                cx, cy = route[j]
                gain = abs(ax - bx) + abs(ay - by) - abs(ax - cx) - abs(ay - cy)
                if j + 1 < count:
                    ex, ey = route[j + 1]
                    gain += abs(cx - ex) + abs(cy - ey) - abs(bx - ex) - abs(by - ey)
                if gain > 0:
                    route[i:j + 1] = route[i:j + 1][::-1]
                    bx, by = route[i]
                    improved = True
        if not improved:
            break
    return route[1:]


class PacGame:
    """The rules. A state is (tick, x, y, scared_until, pellets, ghosts) with positions in units;
    a ghost is (x, y, heading, status, timer, speed)."""

    def __init__(self, pellets, ghost_count, seed, clock=0):
        self.pellet_bit = {cell: 1 << index for index, cell in enumerate(pellets)}
        self.cast = GHOSTS[:ghost_count]
        self.seed = seed
        self.clock = clock  # where in their retreat/chase rhythm the ghosts begin

    def start(self):
        ghosts = tuple(
            (cell[0] * UNIT, cell[1] * UNIT, WAIT, WAITING, sets_off, GHOST_SPEED)
            for _, _, cell, _, sets_off in self.cast
        )
        return (0, PAC_START[0] * UNIT, PAC_START[1] * UNIT, 0, (1 << len(self.pellet_bit)) - 1, ghosts)

    def tick(self, state, heading, log=None):
        """Everything one tick later, Pac-Man moving in `heading`. None when a ghost gets to him."""
        tick_no, px, py, scared_until, pellets, ghosts = state
        tick_no += 1
        if heading != WAIT:
            px += DIRS[heading][0] * PAC_SPEED
            py += DIRS[heading][1] * PAC_SPEED
        scare = False
        if pellets and px % UNIT == 0 and py % UNIT == 0:
            bit = self.pellet_bit.get((px // UNIT, py // UNIT), 0)
            if pellets & bit:
                pellets ^= bit
                scared_until = tick_no + SCARED_TICKS
                scare = True
                if log is not None:
                    log.append(("pellet", tick_no))
        pac_cell = ((px + UNIT // 2) // UNIT, (py + UNIT // 2) // UNIT)
        moved = []
        for index, (gx, gy, going, status, timer, speed) in enumerate(ghosts):
            if status == WAITING:
                if tick_no >= timer:
                    status = NORMAL
            elif status == DEAD:
                if tick_no >= timer:
                    gx, gy = self.way_back_in(index, pac_cell)
                    going, status, speed = WAIT, NORMAL, GHOST_SPEED
            else:
                if scare and status == NORMAL:
                    status, speed = SCARED, SCARED_SPEED
                    if going != WAIT:
                        going = (going + 2) % 4  # a frightened ghost turns round on the spot
                if gx % UNIT == 0 and gy % UNIT == 0:
                    if status == SCARED and tick_no >= scared_until:
                        status = NORMAL
                    speed = SCARED_SPEED if status == SCARED else GHOST_SPEED
                    going = self.steer(
                        index, gx // UNIT, gy // UNIT, going, status, tick_no, pac_cell, heading, ghosts
                    )
                gx += DIRS[going][0] * speed
                gy += DIRS[going][1] * speed
            if status != DEAD:
                gap = abs(px - gx) + abs(py - gy)
                if status == SCARED:
                    if gap <= EAT_GAP:
                        status, timer = DEAD, tick_no + RESPAWN_TICKS
                        if log is not None:
                            log.append(("ghost", tick_no, gx, gy))
                elif gap < SAFE_GAP:
                    return None
            moved.append((gx, gy, going, status, timer, speed))
        return (tick_no, px, py, scared_until, pellets, tuple(moved))

    def way_back_in(self, index, pac_cell):
        """Where an eaten ghost reappears: its first cell, or the same cell on the far side when Pac-Man is near."""
        x, y = self.cast[index][2]
        if abs(x - pac_cell[0]) + abs(y - pac_cell[1]) < 12:
            x = PAC_COLS - 1 - x
        return x * UNIT, y * UNIT

    def steer(self, index, cx, cy, going, status, tick_no, pac_cell, pac_heading, ghosts):
        """The heading a ghost takes at a cell centre. It never turns back on itself."""
        back = (going + 2) % 4 if going != WAIT else WAIT
        options = []
        for heading in GHOST_ORDER:
            if heading != back:
                x, y = cx + DIRS[heading][0], cy + DIRS[heading][1]
                if 0 <= x < PAC_COLS and 0 <= y < PAC_ROWS:
                    options.append((heading, x, y))
        px, py = pac_cell
        if status == SCARED:  # mostly away from Pac-Man, now and then anywhere
            roll = (tick_no * 2654435761 + index * 40503 + self.seed) >> 5
            if roll % 3 == 0:
                return options[roll % len(options)][0]
            return max(options, key=lambda option: abs(option[1] - px) + abs(option[2] - py))[0]
        name, _, _, corner, _ = self.cast[index]
        if (tick_no + self.clock) % (SCATTER_TICKS + CHASE_TICKS) < SCATTER_TICKS:
            tx, ty = corner
        elif name == "blinky":
            tx, ty = px, py
        else:
            ahead_x, ahead_y = DIRS[pac_heading] if pac_heading != WAIT else (0, 0)
            if name == "pinky":  # four cells in front of Pac-Man
                tx, ty = px + 4 * ahead_x, py + 4 * ahead_y
            elif name == "inky":  # as far beyond the cell in front of Pac-Man as Blinky is short of it
                tx = 2 * (px + 2 * ahead_x) - ghosts[0][0] // UNIT
                ty = 2 * (py + 2 * ahead_y) - ghosts[0][1] // UNIT
            elif (cx - px) ** 2 + (cy - py) ** 2 > 64:  # Clyde chases from afar and backs off when close
                tx, ty = px, py
            else:
                tx, ty = corner
        return min(options, key=lambda option: (option[1] - tx) ** 2 + (option[2] - ty) ** 2)[0]

    def step(self, state, heading, log=None):
        """Pac-Man moves one cell, or waits as long. None when that is off the board or gets him caught."""
        if heading != WAIT:
            x = state[1] // UNIT + DIRS[heading][0]
            y = state[2] // UNIT + DIRS[heading][1]
            if not (0 <= x < PAC_COLS and 0 <= y < PAC_ROWS):
                return None
        for _ in range(STEP_TICKS):
            state = self.tick(state, heading, log)
            if state is None:
                return None
        return state


def pac_lines(game, state, dots, tour, last, effort):
    """Look ahead: follow the most promising lines of play side by side for LOOKAHEAD steps (or as far as
    any of them survives) and return how each surviving line begins, best line first.

    A line is better the more it eats, then the closer it ends to the next dot of the tour, then the
    fewer turns it takes. Every step is played with the ghosts' real answers, so a line that is
    returned is one Pac-Man can actually walk."""
    goals = [cell for cell in tour if cell in dots][:LOOKAHEAD + 2]
    lines = [((0, 0, 0), state, (), frozenset(), 0)]  # rank, state, moves, dots eaten, ghosts eaten
    for _ in range(LOOKAHEAD):
        grown = {}
        for rank, before, moves, eaten, caught in lines:
            previous = moves[-1] if moves else last
            for heading in (0, 1, 2, 3, WAIT):
                effort[0] -= 1
                after = game.step(before, heading)
                if after is None:
                    continue
                cell = (after[1] // UNIT, after[2] // UNIT)
                now_eaten = eaten | {cell} if cell in dots and cell not in eaten else eaten
                now_caught = caught + sum(
                    1 for was, now in zip(before[5], after[5]) if now[3] == DEAD and was[3] != DEAD
                )
                goal = next((goal for goal in goals if goal not in now_eaten), cell)
                new_rank = (
                    -len(now_eaten) - now_caught,
                    abs(cell[0] - goal[0]) + abs(cell[1] - goal[1]),
                    rank[2] + (heading != previous),
                )
                if after[1:] not in grown or new_rank < grown[after[1:]][0]:
                    grown[after[1:]] = (new_rank, after, moves + (heading,), now_eaten, now_caught)
        if not grown:
            break
        lines = sorted(grown.values(), key=lambda line: line[0])[:KEEP]
    openings = []
    for line in lines:
        if line[2] and line[2][:COMMIT] not in openings:
            openings.append(line[2][:COMMIT])
    return openings


def pac_detour(state, dots, pellets):
    """Where to eat first when the next dot of the tour stays out of reach: a power pellet if one is
    left (it turns the tables on the ghosts), else a dot that is close to him and far from them."""
    px, py = state[1] // UNIT, state[2] // UNIT
    threats = [
        ((ghost[0] + UNIT // 2) // UNIT, (ghost[1] + UNIT // 2) // UNIT)
        for ghost in state[5] if ghost[3] in (WAITING, NORMAL)
    ]

    def appeal(cell):
        clear = min((abs(cell[0] - x) + abs(cell[1] - y) for x, y in threats), default=12)
        return min(clear, 12) - 0.5 * (abs(cell[0] - px) + abs(cell[1] - py)), cell

    return max([cell for cell in pellets if cell in dots] or dots, key=appeal)


def play_pacman(game, food, work_limit=400_000):
    """Pac-Man's headings for a perfect game of `game`: every dot eaten, never caught. None when no such
    game is found within the effort allowed."""
    pellets = list(game.pellet_bit)
    dots = set(food) - {PAC_START}
    tour = plan_tour(PAC_START, dots)
    state = game.start()
    # per stretch played: the state before it, its moves, the dots it ate, steps without a dot, openings ruled out
    played = []
    ruled_out = frozenset()
    idle = 0
    effort = [work_limit]
    longest = 6 * len(food) + 600
    while dots:
        if effort[0] <= 0 or sum(len(stretch[1]) for stretch in played) > longest:
            return None
        if idle >= STALL:  # the dot he is after stays guarded: begin the tour somewhere else
            first = pac_detour(state, dots, pellets)
            tour = [first] + plan_tour(first, dots - {first})
            idle = 0
        elif not any(cell in dots for cell in tour):  # a take-back returned dots the tour no longer lists
            tour = plan_tour((state[1] // UNIT, state[2] // UNIT), dots)
        last = played[-1][1][-1] if played else 0
        openings = pac_lines(game, state, dots, tour, last, effort)
        opening = next((moves for moves in openings if moves not in ruled_out), None)
        if opening is None:  # no way on from here: take the last stretch back and rule it out
            if not played:
                return None
            state, moves, eaten, idle, ruled_out = played.pop()
            ruled_out = ruled_out | {moves}
            dots |= eaten
            continue
        before, eaten = state, set()
        for count, heading in enumerate(opening, start=1):
            state = game.step(state, heading)
            cell = (state[1] // UNIT, state[2] // UNIT)
            if cell in dots:
                dots.discard(cell)
                eaten.add(cell)
                if not dots:  # that was the last dot: the game ends here
                    opening = opening[:count]
                    break
        played.append((before, opening, eaten, idle, ruled_out))
        ruled_out = frozenset()
        idle = 0 if eaten else idle + len(opening)
    return [heading for stretch in played for heading in stretch[1]]


def pac_replay(game, headings, counts):
    """Play the chosen moves again from the start and note, tick by tick, everything the animation shows."""
    state = game.start()
    log = []
    eaten_at = {PAC_START: 0} if PAC_START in counts else {}
    pac = [(state[1], state[2])]
    ghosts = [[(ghost[0], ghost[1], ghost[2], ghost[3], False)] for ghost in state[5]]
    for heading in headings:
        for _ in range(STEP_TICKS):
            state = game.tick(state, heading, log)
            if state is None:
                raise RuntimeError("the chosen Pac-Man game does not replay cleanly")
            pac.append((state[1], state[2]))
            fading = state[3] - state[0]
            for track, ghost in zip(ghosts, state[5]):
                flashing = ghost[3] == SCARED and fading <= FLASH_TICKS and (fading // 6) % 2 == 0
                track.append((ghost[0], ghost[1], ghost[2], ghost[3], flashing))
        cell = (state[1] // UNIT, state[2] // UNIT)
        if cell in counts and cell not in eaten_at:
            eaten_at[cell] = state[0]
    if len(eaten_at) != len(counts):
        raise RuntimeError("the chosen Pac-Man game leaves dots uneaten")
    return {
        "headings": headings,
        "pac": pac,
        "ghosts": ghosts,
        "cast": game.cast,
        "eaten_at": eaten_at,
        "ghosts_eaten": [event[1:] for event in log if event[0] == "ghost"],
        "pellet_ticks": [event[1] for event in log if event[0] == "pellet"],
    }


def pacman_run(days):
    """Play today's game; returns everything the animation needs."""
    grid = calendar_grid(days)
    counts = {
        (column, row): cell[1]
        for column, cells in enumerate(grid) for row, cell in enumerate(cells) if cell and cell[1] > 0
    }
    food = sorted(counts)
    pellets = []
    for cell in sorted(food, key=lambda cell: (-counts[cell], cell)):  # the busiest days, kept apart
        if len(pellets) < min(4, len(food) // 8) and all(abs(cell[0] - other[0]) >= 9 for other in pellets):
            pellets.append(cell)
    seed = int(hashlib.sha256(repr(sorted(counts.items())).encode("utf-8")).hexdigest()[:8], 16)

    best = None
    if set(food) - {PAC_START}:
        ghost_count = len(GHOSTS)
        while best is None:  # fewer ghosts until a perfect game exists; without ghosts there always is one
            if ghost_count < 0:
                raise RuntimeError("no Pac-Man game found even without ghosts")
            for clock in PAC_CLOCKS[:1 if ghost_count == 0 else None]:
                game = PacGame(pellets, ghost_count, seed, clock)
                headings = play_pacman(game, food)
                if headings is not None:
                    replay = pac_replay(game, headings, counts)
                    # the quicker the better, and every ghost he eats is worth a short detour
                    worth = len(headings) - 6 * len(replay["ghosts_eaten"])
                    if best is None or worth < best[0]:
                        best = (worth, replay)
            ghost_count -= 1
    else:  # nothing to eat yet: a lap of honour along the middle row
        best = (0, pac_replay(PacGame(pellets, 0, seed), [0] * (PAC_COLS - 1), counts))

    peak = max(counts.values(), default=1)
    run = best[1]
    run.update(
        grid=grid,
        levels={cell: min(4, 1 + (4 * count - 1) // peak) for cell, count in counts.items()},
        pellets=pellets,
    )
    return run


PAC_W, PAC_H = 880, 264
PAC_LEFT, PAC_TOP, PAC_PITCH, PAC_CELL = 46, 108, 15, 11.5
PAC_RADIUS = 6.6
PAC_LOOK = {
    "dark": {
        "empty": "#161b22", "levels": ("#0e4429", "#006d32", "#26a641", "#39d353"),
        "pac": "#ffd33d", "pac_edge": "#ffd33d", "pink": "#f778ba", "scared": "#1f6feb", "flash": "#f0f6fc",
        "flash_eyes": "#da3633", "pupil": "#0d1117",
    },
    "light": {
        "empty": "#ebedf0", "levels": ("#9be9a8", "#40c463", "#30a14e", "#216e39"),
        "pac": "#f7c600", "pac_edge": "#9a6700", "pink": "#e85aad", "scared": "#218bff", "flash": "#afb8c1",
        "flash_eyes": "#cf222e", "pupil": "#1f2328",
    },
}
GHOST_BODY = "M-6.2 6.2V-.4A6.2 6.2 0 0 1 6.2-.4V6.2L4.13 4.1L2.07 6.2L0 4.1L-2.07 6.2L-4.13 4.1Z"


def pac_mouth(angle):
    """Pac-Man facing right, his mouth open by `angle` degrees either side."""
    x = PAC_RADIUS * math.cos(math.radians(angle))
    y = PAC_RADIUS * math.sin(math.radians(angle))
    return f"M0 0L{x:.2f} {y:.2f}A{PAC_RADIUS} {PAC_RADIUS} 0 1 1 {x:.2f} {-y:.2f}Z"


def pac_xy(x, y):
    """Board position in units → the pixel at the centre of that spot."""
    return (
        round(PAC_LEFT + PAC_CELL / 2 + x * PAC_PITCH / UNIT, 2),
        round(PAC_TOP + PAC_CELL / 2 + y * PAC_PITCH / UNIT, 2),
    )


def render_pacman(run, theme_name, today):
    theme = THEMES[theme_name]
    colors = theme["colors"]
    look = PAC_LOOK[theme_name]
    ghost_colors = {"red": colors["red"], "pink": look["pink"], "cyan": colors["cyan"], "orange": colors["orange"]}

    steps = len(run["headings"])
    ticks = steps * STEP_TICKS
    tick_s = clamp(28 / max(1, steps), 0.085, 0.135) / STEP_TICKS  # about half a minute a game, at a sane pace
    intro, outro = 1.0, 2.8
    total = intro + ticks * tick_s + outro

    def at(tick):
        return (intro + clamp(tick, 0, ticks) * tick_s) / total

    def smil(tag, attribute, frames, discrete=False, more=""):
        """An animation over the whole loop from (time 0..1, value) frames."""
        times = ";".join(f"{time:.5f}".rstrip("0").rstrip(".") or "0" for time, _ in frames)
        values = ";".join(str(value) for _, value in frames)
        mode = ' calcMode="discrete"' if discrete else ""
        return (
            f'<{tag} attributeName="{attribute}"{more} dur="{total:.2f}s" repeatCount="indefinite"{mode} '
            f'keyTimes="{times}" values="{values}"/>'
        )

    def changes(samples):
        """(tick, value) for the first sample and for every sample that differs from the one before."""
        return [(tick, value) for tick, value in enumerate(samples) if tick == 0 or value != samples[tick - 1]]

    def travel(points):
        """Position frames for a path given tick by tick, keeping only the ticks where the movement changes."""
        frames = [(0.0, points[0])]
        for tick, point in enumerate(points):
            if 0 < tick < len(points) - 1:
                before, after = points[tick - 1], points[tick + 1]
                if (point[0] - before[0], point[1] - before[1]) == (after[0] - point[0], after[1] - point[1]):
                    continue
            frames.append((at(tick), point))
        frames.append((1.0, points[-1]))
        return [(time, "{} {}".format(*pac_xy(*point))) for time, point in frames]

    css = f"""
.title {{ font: 700 16px {SANS}; fill: {theme['text']}; }}
.sub {{ font: 400 11.5px {MONO}; fill: {theme['muted']}; }}
.value {{ font: 700 21px {SANS}; text-anchor: middle; }}
.key {{ font: 500 10px {MONO}; fill: {theme['muted']}; text-anchor: middle; letter-spacing: .6px; }}
.axis {{ font: 400 10.5px {MONO}; fill: {theme['muted']}; }}
.call {{ font: 700 13px {MONO}; text-anchor: middle; letter-spacing: 3px; paint-order: stroke;
         stroke: {theme['bg']}; stroke-width: 5px; stroke-linejoin: round; }}
.points {{ font: 700 10px {MONO}; fill: {theme['text']}; text-anchor: middle; paint-order: stroke;
           stroke: {theme['bg']}; stroke-width: 3px; stroke-linejoin: round; }}
@keyframes pellet {{ 0%, 100% {{ stroke-opacity: 1; }} 50% {{ stroke-opacity: .2; }} }}
.pellet {{ animation: pellet 1.1s ease-in-out infinite; }}
"""
    out = [svg_open(PAC_W, PAC_H, "Pac-Man eating my contribution graph", css)]
    out.append(
        '<defs><linearGradient id="bar" x1="0" x2="1">'
        f'<stop offset="0" stop-color="{colors["violet"]}"/><stop offset=".5" stop-color="{colors["blue"]}"/>'
        f'<stop offset="1" stop-color="{colors["green"]}"/></linearGradient></defs>'
    )
    out.append(
        f'<rect x=".5" y=".5" width="{PAC_W - 1}" height="{PAC_H - 1}" rx="14" '
        f'fill="{theme["bg"]}" stroke="{theme["border"]}"/>'
    )
    out.append('<text x="28" y="42" class="title">Pac-Man</text>')
    out.append('<text x="28" y="64" class="sub">a perfect game on my contribution calendar</text>')

    dots = len(run["eaten_at"])
    metrics = [
        (f"{dots}", "DOTS EATEN", colors["green"]),
        (f"{len(run['ghosts_eaten'])}", "GHOSTS EATEN", colors["blue"]),
        ("0", "LIVES LOST", colors["orange"]),
        (f"{ticks * tick_s:.0f} s", "CLEAR TIME", colors["violet"]),
    ]
    for index, (value, key, color) in enumerate(metrics):
        center_x = 400 + index * 126
        out.append(
            f'<g class="rise" style="animation-delay:{0.15 + index * 0.12:.2f}s">'
            f'<text x="{center_x}" y="46" class="value" fill="{color}">{escape(value)}</text>'
            f'<text x="{center_x}" y="66" class="key">{escape(key)}</text></g>'
        )

    # the calendar: month names, weekdays and one square per day; a square turns empty when it is eaten
    months = []  # (column, name) where a month begins
    for column, cells in enumerate(run["grid"]):
        day = next((cell[0] for cell in cells if cell), None)
        if day and (not months or day.strftime("%b") != months[-1][1]):
            months.append((column, day.strftime("%b")))
    if len(months) > 1 and months[1][0] - months[0][0] < 3:
        months.pop(0)  # the first month is only a sliver: its name would run into the next one
    for column, name in months:
        out.append(f'<text x="{PAC_LEFT + column * PAC_PITCH}" y="{PAC_TOP - 9}" class="axis">{name}</text>')
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        y = PAC_TOP + row * PAC_PITCH + PAC_CELL - 2.5
        out.append(f'<text x="{PAC_LEFT - 8}" y="{y}" class="axis" text-anchor="end">{name}</text>')
    for column, cells in enumerate(run["grid"]):
        for row, cell in enumerate(cells):
            if cell is None:
                continue
            x, y = PAC_LEFT + column * PAC_PITCH, PAC_TOP + row * PAC_PITCH
            square = f'<rect x="{x}" y="{y}" width="{PAC_CELL}" height="{PAC_CELL}" rx="2.6" '
            level = run["levels"].get((column, row))
            if level is None:
                out.append(f'{square}fill="{look["empty"]}"/>')
                continue
            gone = at(run["eaten_at"][(column, row)] - STEP_TICKS // 2)  # as his mouth closes over it
            fill = look["levels"][level - 1]
            eaten = smil("animate", "fill", [(0, fill), (gone, look["empty"])], True)
            out.append(f'{square}fill="{fill}">{eaten}</rect>')
            if (column, row) in run["pellets"]:
                out.append(
                    f'<rect x="{x - 2}" y="{y - 2}" width="{PAC_CELL + 4}" height="{PAC_CELL + 4}" rx="4.2" '
                    f'fill="none" stroke="{look["pac"]}" stroke-width="1.5" class="pellet">'
                    f'{smil("animate", "opacity", [(0, 1), (gone, 0)], True)}</rect>'
                )

    # how much of the calendar has been eaten so far
    board_w = PAC_COLS * PAC_PITCH - (PAC_PITCH - PAC_CELL)
    bar_y = PAC_TOP + PAC_ROWS * PAC_PITCH + 5
    out.append(f'<rect x="{PAC_LEFT}" y="{bar_y}" width="{board_w}" height="3" rx="1.5" fill="{theme["faint"]}"/>')
    eaten = sorted(run["eaten_at"].values())
    if eaten:
        frames = [(0.0, 0)]
        frames += [(at(tick), round(board_w * (index + 1) / len(eaten), 1)) for index, tick in enumerate(eaten)]
        frames.append((1.0, board_w))
        out.append(
            f'<rect x="{PAC_LEFT}" y="{bar_y}" width="0" height="3" rx="1.5" fill="url(#bar)">'
            f'{smil("animate", "width", frames)}</rect>'
        )

    # the ghosts: where they are, whether they are there at all, their colour and where they look
    translate, rotate = ' type="translate"', ' type="rotate"'

    def timed(pairs, lead=0):
        """(tick, value) pairs → frames; `lead` moves every change that many ticks earlier."""
        return [(at(tick - lead) if tick else 0.0, value) for tick, value in pairs]

    for (name, color, _, _, _), track in zip(run["cast"], run["ghosts"]):
        body = ghost_colors[color]
        present = changes([int(sample[3] != DEAD) for sample in track]) + [(ticks, 0)]  # all gone once the game is won
        paint = changes([
            look["flash"] if sample[4] else look["scared"] if sample[3] == SCARED else body for sample in track
        ])
        calm = changes([int(sample[3] != SCARED) for sample in track])
        eyes = changes([look["flash_eyes"] if sample[4] else "#fff" for sample in track])  # red while he flashes
        gaze = changes([
            "0 0" if sample[2] == WAIT else f"{DIRS[sample[2]][0] * 0.9} {DIRS[sample[2]][1] * 0.9}" for sample in track
        ])
        moving = smil("animateTransform", "transform", travel([sample[:2] for sample in track]), more=translate)
        looking = smil("animateTransform", "transform", timed(gaze, 1), True, translate)
        out.append(
            f'<g id="{name}">{smil("animate", "opacity", timed(present), True)}{moving}'
            f'<path d="{GHOST_BODY}" fill="{body}">{smil("animate", "fill", timed(paint), True)}</path>'
            f'<g fill="#fff">{smil("animate", "fill", timed(eyes), True)}'
            '<ellipse cx="-2.4" cy="-1.5" rx="1.75" ry="2.15"/>'
            '<ellipse cx="2.4" cy="-1.5" rx="1.75" ry="2.15"/></g>'
            f'<g fill="{look["pupil"]}">{smil("animate", "opacity", timed(calm), True)}{looking}'
            '<circle cx="-2.4" cy="-1.5" r=".95"/><circle cx="2.4" cy="-1.5" r=".95"/></g></g>'
        )

    # Pac-Man: where he is, which way he faces, and his mouth
    facing = [(0.0, 0)]
    for step, heading in enumerate(run["headings"]):
        if heading != WAIT and heading * 90 != facing[-1][1]:
            facing.append((at(step * STEP_TICKS), heading * 90))
    moving = smil("animateTransform", "transform", travel(run["pac"]), more=translate)
    turning = smil("animateTransform", "transform", facing, True, rotate)
    chewing = (
        '<animate attributeName="d" dur=".3s" repeatCount="indefinite" '
        f'values="{pac_mouth(38)};{pac_mouth(3)};{pac_mouth(38)}"/>'
    )
    edge = f' stroke="{look["pac_edge"]}" stroke-width=".8"' if look["pac_edge"] != look["pac"] else ""
    out.append(
        f'<g id="pacman">{moving}<g>{turning}'
        f'<path d="{pac_mouth(38)}" fill="{look["pac"]}"{edge}>{chewing}</path></g></g>'
    )

    # the points for each ghost, doubling until the next power pellet as in the arcade
    streak, last_pellet = 0, None
    shown = []  # (until, x, y) of the points drawn so far: later ones are set clear of those still showing
    for tick, gx, gy in run["ghosts_eaten"]:
        pellet = max((eaten for eaten in run["pellet_ticks"] if eaten <= tick), default=0)
        streak = streak + 1 if pellet == last_pellet else 0
        last_pellet = pellet
        x, y = pac_xy(gx, gy)
        start, stop = at(tick), min(0.9999, at(tick) + 0.9 / total)
        aside = 11 if y < PAC_TOP + 2 * PAC_PITCH else -11  # downwards from the top rows, upwards elsewhere
        while any(until > start and abs(x - sx) < 24 and abs(y - sy) < 10 for until, sx, sy in shown):
            y = round(y + aside, 2)
        shown.append((stop, x, y))
        out.append(
            f'<text x="{x}" y="{y + 3.5}" class="points" opacity="0">{200 * 2 ** min(streak, 3)}'
            f'{smil("animate", "opacity", [(0.0, 0), (start, 1), (stop, 0)], True)}</text>'
        )

    centre_x = PAC_LEFT + board_w / 2
    centre_y = PAC_TOP + (PAC_ROWS * PAC_PITCH - (PAC_PITCH - PAC_CELL)) / 2 + 4.5
    out.append(
        f'<text x="{centre_x}" y="{centre_y}" class="call" fill="{look["pac"]}">READY!'
        f'{smil("animate", "opacity", [(0.0, 1), (at(0), 0)], True)}</text>'
    )
    verdict = "NO DOTS YET · THE NEXT COMMIT SERVES BREAKFAST"
    if dots:
        verdict = f"PERFECT RUN · {dots} DOT{'S' if dots != 1 else ''} · 0 LIVES LOST"
    out.append(
        f'<text x="{centre_x}" y="{centre_y}" class="call" fill="{colors["green"]}" opacity="0">{verdict}'
        f'{smil("animate", "opacity", [(0.0, 0), (at(ticks) + 0.35 / total, 1)], True)}</text>'
    )

    # legend and footer
    legend_y = PAC_H - 25
    out.append(f'<text x="{PAC_LEFT}" y="{legend_y + 9}" class="axis">Less</text>')
    for index, fill in enumerate((look["empty"],) + look["levels"]):
        x = PAC_LEFT + 34 + index * 14
        out.append(f'<rect x="{x}" y="{legend_y}" width="10.5" height="10.5" rx="2.4" fill="{fill}"/>')
    out.append(f'<text x="{PAC_LEFT + 108}" y="{legend_y + 9}" class="axis">More</text>')
    if run["pellets"]:
        out.append(
            f'<rect x="{PAC_LEFT + 160}" y="{legend_y}" width="10.5" height="10.5" rx="2.4" '
            f'fill="{look["levels"][3]}" stroke="{look["pac"]}" stroke-width="1.5"/>'
            f'<text x="{PAC_LEFT + 178}" y="{legend_y + 9}" class="axis">power pellet · my busiest days</text>'
        )
    out.append(
        f'<text x="{PAC_LEFT + board_w}" y="{legend_y + 9}" class="axis" text-anchor="end">'
        f"live · replayed {today:%Y-%m-%d}</text>"
    )
    out.append("</svg>")
    return "".join(out)


# ─────────────────────────────────────────────────────────────── header ──

HEADER = {
    "name": "AMiR Mohammad Mofateh",
    "subtitle": "Computer Engineering Student · Isfahan University of Technology",
    "chips": [("Artificial Intelligence", "violet"), ("Cybersecurity", "green"), ("Graphs & Algorithms", "blue")],
}


def render_header(theme_name):
    theme = THEMES[theme_name]
    colors = theme["colors"]
    width, height = 880, 250
    rng = random.Random(1403)
    palette = [colors[name] for name in ("violet", "blue", "green", "cyan", "violet", "blue")]

    points = []
    attempts = 0
    while len(points) < 95 and attempts < 30000:
        attempts += 1
        x, y = rng.uniform(12, width - 12), rng.uniform(12, height - 12)
        if all((x - px) ** 2 + (y - py) ** 2 > 44 ** 2 for px, py in points):
            points.append((x, y))

    def visibility(x, y):
        """0 behind the title block, rising to 1 towards the edges."""
        dx, dy = (x - width / 2) / 345, (y - 128) / 98
        return clamp((math.hypot(dx, dy) - 0.62) / 0.5, 0.0, 1.0)

    edges = set()
    for i, (x, y) in enumerate(points):
        nearest = sorted(range(len(points)), key=lambda j: (points[j][0] - x) ** 2 + (points[j][1] - y) ** 2)
        for j in nearest[1:3]:
            if (points[j][0] - x) ** 2 + (points[j][1] - y) ** 2 < 100 ** 2:
                edges.add((min(i, j), max(i, j)))

    css = f"""
.name {{ font: 800 44px {SANS}; text-anchor: middle; letter-spacing: .5px; }}
.sub {{ font: 500 16.5px {SANS}; fill: {theme['text']}; text-anchor: middle; opacity: .86; }}
.chip {{ font: 700 12.5px {SANS}; text-anchor: middle; letter-spacing: .3px; }}
.tw {{ animation: blink 3s ease-in-out infinite; }}
@keyframes scan {{ from {{ transform: translateX(-200px); }} to {{ transform: translateX({width + 200}px); }} }}
.scan {{ animation: scan 7s linear infinite; }}
"""
    out = [svg_open(width, height, f"{HEADER['name']}: AI, security and graphs", css)]
    out.append(
        "<defs>"
        '<linearGradient id="name" x1="0" x2="1">'
        f'<stop offset="0" stop-color="{colors["violet"]}"/><stop offset=".5" stop-color="{colors["blue"]}"/>'
        f'<stop offset="1" stop-color="{colors["green"]}"/></linearGradient>'
        '<radialGradient id="aura" cx=".5" cy=".5" r=".5">'
        f'<stop offset="0" stop-color="{colors["violet"]}" stop-opacity="{.16 if theme_name == "dark" else .07}"/>'
        f'<stop offset="1" stop-color="{colors["violet"]}" stop-opacity="0"/></radialGradient>'
        '<linearGradient id="scan" x1="0" x2="1">'
        f'<stop offset="0" stop-color="{colors["green"]}" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="{colors["green"]}" stop-opacity="{.08 if theme_name == "dark" else .06}"/>'
        f'<stop offset="1" stop-color="{colors["green"]}" stop-opacity="0"/></linearGradient>'
        f'<clipPath id="frame"><rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="14"/></clipPath>'
        f"{glow_filter(theme)}</defs>"
    )
    out.append(
        f'<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="14" '
        f'fill="{theme["bg"]}" stroke="{theme["border"]}"/>'
    )
    out.append(f'<g clip-path="url(#frame)"><ellipse cx="{width / 2}" cy="128" rx="380" ry="120" fill="url(#aura)"/>')

    pulse_candidates = []
    for i, j in sorted(edges):
        (x1, y1), (x2, y2) = points[i], points[j]
        seen = min(visibility(x1, y1), visibility(x2, y2))
        color = palette[(i + j) % len(palette)]
        out.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
            f'stroke-opacity="{0.05 + 0.33 * seen:.2f}" stroke-width="1.1" pathLength="100" class="draw" '
            f'style="animation-delay:{rng.uniform(0, 0.8):.2f}s"/>'
        )
        if seen > 0.75:
            pulse_candidates.append((x1, y1, x2, y2, color))
    rng.shuffle(pulse_candidates)
    for x1, y1, x2, y2, color in pulse_candidates[:22]:
        out.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="2.2" '
            f'pathLength="100" class="pulse" style="animation-delay:{-rng.uniform(0, 3.4):.2f}s;'
            f'animation-duration:{rng.uniform(2.6, 4.4):.2f}s"/>'
        )
    for index, (x, y) in enumerate(points):
        seen = visibility(x, y)
        radius = 1.6 + 2.6 * rng.random()
        color = palette[index % len(palette)]
        out.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{color}" fill-opacity="{0.08 + 0.8 * seen:.2f}" '
            f'class="tw" style="animation-delay:{-rng.uniform(0, 3):.2f}s;animation-duration:{rng.uniform(2.2, 4.8):.2f}s"/>'
        )
    out.append(f'<rect class="scan" x="0" y="0" width="200" height="{height}" fill="url(#scan)"/></g>')

    out.append(
        f'<text x="{width / 2}" y="112" class="name rise" fill="url(#name)" '
        f'filter="url(#glow)">{escape(HEADER["name"])}</text>'
    )
    out.append(
        f'<text x="{width / 2}" y="148" class="sub rise" style="animation-delay:.25s">{escape(HEADER["subtitle"])}</text>'
    )
    chip_widths = [text_width(label, 12.5, bold=True) + 30 for label, _ in HEADER["chips"]]
    cursor = width / 2 - (sum(chip_widths) + 12 * (len(chip_widths) - 1)) / 2
    for index, ((label, color_name), chip_w) in enumerate(zip(HEADER["chips"], chip_widths)):
        color = colors[color_name]
        out.append(
            f'<g class="pop" style="animation-delay:{0.55 + index * 0.15:.2f}s">'
            f'<rect x="{cursor:.1f}" y="168" width="{chip_w:.1f}" height="28" rx="14" fill="{color}" '
            f'fill-opacity=".13" stroke="{color}" stroke-opacity=".7"/>'
            f'<text x="{cursor + chip_w / 2:.1f}" y="186.5" class="chip" fill="{color}">{escape(label)}</text></g>'
        )
        cursor += chip_w + 12
    out.append("</svg>")
    return "".join(out)


# ───────────────────────────────────────────────────────────────── main ──

def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", help="GitHub login")
    parser.add_argument("--out", default="dist", help="folder for the generated SVGs")
    parser.add_argument("--readme", help="README whose PINNED block should follow the pinned repositories")
    parser.add_argument("--header", metavar="DIR", help="only render the static banner into DIR")
    args = parser.parse_args()

    if args.header:
        for theme_name in THEMES:
            write(Path(args.header) / f"header-{theme_name}.svg", render_header(theme_name))
        return 0
    if not args.user:
        parser.error("--user is required")

    token = os.environ.get("GITHUB_TOKEN") or None
    out_dir = Path(args.out)
    today = dt.datetime.now(dt.timezone.utc).date()
    skills = tomllib.loads((HERE / "skills.toml").read_text(encoding="utf-8"))
    projects = tomllib.loads((HERE / "projects.toml").read_text(encoding="utf-8"))
    domains = {domain["id"]: domain for domain in skills["domains"]}
    failures = 0

    pinned, days = fetch_profile(args.user, token)
    print(f"{len(pinned)} pinned repositories, {len(days)} calendar days")

    try:
        own = f"{args.user}/".lower()
        extra = [repo["full_name"] for repo in pinned if not repo["full_name"].lower().startswith(own)]
        language_bytes, repo_count = fetch_language_bytes(args.user, token, extra)
        nodes, edges = prepare_skill_graph(skills, language_bytes)
        footer = f"live · rebuilt {today:%Y-%m-%d} from {repo_count} repositories"
        for theme_name in THEMES:
            write(out_dir / f"skill-graph-{theme_name}.svg", render_skill_graph(nodes, edges, theme_name, footer))
    except Exception:
        traceback.print_exc()
        failures += 1

    try:
        if not days:
            raise RuntimeError("no contribution data")
        for theme_name in THEMES:
            write(out_dir / f"activity-{theme_name}.svg", render_activity(days, theme_name, today))
    except Exception:
        traceback.print_exc()
        failures += 1

    try:
        if not days:
            raise RuntimeError("no contribution data")
        run = pacman_run(days)
        for theme_name, suffix in (("light", ""), ("dark", "-dark")):
            write(out_dir / f"pacman-contribution-graph{suffix}.svg", render_pacman(run, theme_name, today))
    except Exception:
        traceback.print_exc()
        failures += 1

    try:
        for index, repo in enumerate(pinned, start=1):
            extra_info = projects.get(repo["full_name"], {})
            for theme_name in THEMES:
                card = render_card(repo, extra_info, domains, theme_name, index - 1, today)
                write(out_dir / f"pin-{index}-{theme_name}.svg", card)
        if args.readme and pinned:
            update_readme(Path(args.readme), pinned_block(args.user, pinned))
    except Exception:
        traceback.print_exc()
        failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
