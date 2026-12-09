"""Read-only page renderer. Inputs are explicit public fields, not an HTTP request."""
from __future__ import annotations

import html
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from .public_watch import read_watch

ASSETS = Path(__file__).parent
JOIN_PATH = '/join'
HISTORY_DAYS = 14
MAX_MESSAGES_READ = 200_000
STATISTICS_TTL_S = 60
log = logging.getLogger(__name__)

@lru_cache(maxsize=3)
def asset(name):
    return (ASSETS / name).read_text(encoding='utf-8')


def _inline(text):
    # Keep email addresses as text; only the standalone first-party site links.
    pattern = r'(?<![\w@./:+-])(mintbot\.ai)(?![\w@/:+-]|\.[\w])'
    return ''.join('<a href="https://mintbot.ai" target="_blank" rel="noopener noreferrer">mintbot.ai</a>'
                   if i % 2 else html.escape(v) for i, v in enumerate(re.split(pattern, text)))


def _plain(text: str) -> str:
    """A welcome body as the panel draws it (extension_welcome.js): plain
    text, paragraphs split on a blank line, ``- `` lines as a list."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        items: list[str] = []
        lines: list[str] = []

        def flush() -> None:
            if lines:
                out.append("<p>" + "<br>".join(lines) + "</p>")
                lines.clear()
            if items:
                out.append("<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>")
                items.clear()

        for line in block.split("\n"):
            if line.startswith("- "):
                if lines:
                    flush()
                items.append(_inline(line[2:].strip()))
            else:
                if items:
                    flush()
                lines.append(_inline(line.strip()))
        flush()
    return "".join(out)


def _picker(languages: dict, lang: str, label: str) -> str:
    def option(code):
        spec = languages[code]
        flag = html.escape(spec["region"])
        return (f'<img alt="" width="20" height="15" src="/assets/flags/{flag}.svg">'
                f'<bdi lang="{code}">{html.escape(spec["native"])}</bdi>')

    links = []
    for code in languages:
        current = ' aria-current="true"' if code == lang else ''
        links.append(f'<a href="{JOIN_PATH}?lang={code}" hreflang="{code}"{current}>{option(code)}</a>')
    return (f'<details><summary aria-label="{html.escape(label)}: {html.escape(languages[lang]["native"])}">'
            f'{option(lang)}</summary><nav aria-label="{html.escape(label)}">{"".join(links)}</nav></details>')


def join(payload):
    lang, languages, texts = (payload[key] for key in ('lang', 'languages', 'texts'))
    strings = json.loads(asset('chrome.json')).get(lang) or json.loads(asset('chrome.json'))['en']
    name, host, notice = (payload[key] for key in ('name', 'host', 'notice'))
    title = html.escape(texts.get("title") or name)
    direction = ' dir="rtl"' if languages[lang].get("rtl") else ''
    picker = _picker(languages, lang, payload["picker_label"])
    body = _plain(texts.get("body") or "")
    address = payload.get('agent_email')
    intro = texts.get('intro_with_email') or ''
    if (isinstance(address, str) and re.fullmatch(r'[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+', address)
            and intro.count('{agent_email}') == 1):
        before, after = intro.split('{agent_email}')
        link = f'<a dir="ltr" href="mailto:{address}">{address}</a>'
        body = '<p>' + html.escape(before) + link + html.escape(after) + '</p>' + _plain(
            (texts.get('body') or '').partition('\n\n')[2])
    domain = 'mintbot.dev' if host == 'agent8215.mintbot.dev' else 'mintbot.ai'
    marketing = f'https://{domain}/' + ('' if lang == 'en' else lang + '/')
    back = strings['join.back'].format(domain=domain)
    action = f'<p class="notice" role="status">{html.escape(strings["join." + notice])}</p>' if notice else ''
    action += f'<a class="btn-primary" href="{marketing}">{html.escape(back)}</a>'
    return (
        f'<!doctype html><html lang="{lang}"{direction} data-theme="light"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title} · mintbot</title><link rel="icon" href="/assets/img/icon.svg">'
        '<link rel="stylesheet" href="/assets/css/base.css">'
        f'<style>{asset("join.css")}</style></head><body><main class="card">'
        '<header dir="ltr"><img class="brand" src="/assets/img/icon.svg" alt="mintbot" width="48" height="48">'
        f'<div class="identity"><strong dir="auto">{html.escape(name)}</strong><small>{html.escape(host)}</small></div>'
        f'{picker}</header><article><h1>{title}</h1>{body}</article><footer>{action}</footer>'
        '</main></body></html>')


def usage(db_path: Path | None = None, now: float | None = None) -> dict:
    """Messages people sent the agent, from Hermes' own state.db (read-only):
    counts for the last hour, day and week, conversations with one in the
    last day and week, the newest one's time and a count per UTC day. Cron
    prompts and subagent goals are no person's (activity_report). Counts
    only -- no text, session id or sender leaves this function."""
    now = time.time() if now is None else now
    today = datetime.fromtimestamp(now, timezone.utc).date()
    days = {(today - timedelta(days=back)).isoformat(): 0 for back in range(HISTORY_DAYS)}
    out = {"hour": 0, "day": 0, "week": 0, "conversations_day": 0, "conversations_week": 0,
           "last_message_at": None, "days": days}
    db_path = db_path or Path(os.environ["AXP_HERMES_HOME"]) / "state.db"
    if not Path(db_path).is_file():
        return out
    oldest = now - HISTORY_DAYS * 86400
    conversations: dict[str, set] = {"day": set(), "week": set()}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
    except sqlite3.Error:
        return out
    try:
        rows = conn.execute(
            "SELECT m.role, m.timestamp, m.session_id, s.source FROM messages m "
            "LEFT JOIN sessions s ON s.id = m.session_id ORDER BY m.id DESC LIMIT ?", (MAX_MESSAGES_READ,))
        for role, stamp, session_id, source in rows:
            if not isinstance(stamp, (int, float)) or stamp > now:
                continue
            if stamp < oldest:
                break
            if role != "user" or (source or "") in ("cron", "kanban", "subagent", "tool"):
                continue
            if out["last_message_at"] is None:
                out["last_message_at"] = float(stamp)
            day = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
            if day in days:
                days[day] += 1
            for span, seconds in (("hour", 3600), ("day", 86400), ("week", 7 * 86400)):
                if stamp > now - seconds:
                    out[span] += 1
                    if span in conversations:
                        conversations[span].add(session_id)
    except sqlite3.Error:
        log.debug("open join: usage read failed", exc_info=True)
    finally:
        conn.close()
    out["conversations_day"] = len(conversations["day"])
    out["conversations_week"] = len(conversations["week"])
    return out


def _ago(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} days ago"


def _utc(stamp: float, *, dated: bool = False) -> str:
    moment = datetime.fromtimestamp(stamp, timezone.utc)
    return (f"{_short_date(moment)}, " if dated else "") + f"{moment:%H:%M} UTC"


def _short_date(day) -> str:
    return f"{day.day} {day:%b}"


def _rows(rows) -> str:
    """Label and figure pairs; a figure is safe HTML (escaped by the caller)."""
    return '<dl class="rows">' + "".join(
        f"<div><dt>{html.escape(label)}</dt><dd>{value}</dd></div>" for label, value in rows) + "</dl>"


def _tile(label: str, value, note: str) -> str:
    return (f'<div class="tile"><dt>{html.escape(label)}</dt>'
            f'<dd>{html.escape(str(value))}<small>{html.escape(note)}</small></dd></div>')


def _lamp(kind: str, text: str) -> str:
    return f'<span class="lamp"><span class="led {kind}"></span>{html.escape(text)}</span>'


def _days(days: dict) -> str:
    """Messages per UTC day, oldest first, as columns against the busiest day."""
    days = sorted(days.items())
    most = max((count for _, count in days), default=0)
    peak = next((day for day, count in days if most and count == most), None)
    columns = []
    for key, count in days:
        day = datetime.strptime(key, "%Y-%m-%d")
        # The smallest non-zero day still shows a sliver above the baseline.
        height = max(2, 100 * count // most) if count else 0
        unit = "message" if count == 1 else "messages"
        cap = f'<span class="cap" aria-hidden="true">{count}</span>' if key == peak else ""
        columns.append(
            f'<li tabindex="0" style="--h:{height}%"><span class="plot"><span class="bar"></span>{cap}'
            f'<span class="tip">{day:%a} {_short_date(day)}: {count} {unit}</span></span>'
            f'<span class="day" aria-hidden="true">{day.day}</span></li>')
    return '<ol class="days">' + "".join(columns) + "</ol>"


def _languages(visitors) -> str:
    """The panel languages of the people with access, as the host counted and
    named them. An older host sends none: the section is then left out."""
    rows = [(row["name"], row["count"]) for row in visitors.get("languages") or ()
            if isinstance(row, dict) and isinstance(row.get("name"), str)
            and type(row.get("count")) is int and row["count"] > 0]
    if not rows:
        return ""
    most = max(count for _, count in rows)
    return ('<section class="card"><div class="head"><h2>Panel languages</h2>'
            '<p>People with access now</p></div><ul class="share">' + "".join(
                f'<li><span>{html.escape(name)}</span><span class="fill" style="--w:{100 * count // most}%"></span>'
                f'<span class="n">{count}</span></li>' for name, count in rows) + "</ul></section>")


_SUN = ('<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2'
        'M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>')
_MOON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>'
_WATCH = {"healthy": ("on", "Healthy"), "stale": ("warn", "Check overdue"),
          "degraded": ("err", "Needs attention"), "unknown": ("", "Unknown")}

_cached_usage = None


def statistics(data):
    global _cached_usage
    visitors = data['visitors']
    watch = read_watch(Path(os.environ['AXP_STATE_DIR']), time.time())
    full = visitors['joined'] + visitors['pending'] >= data['limit']
    if data['health_only']:
        return json.dumps(dict(watchdog=watch.state, answering=data['answering'],
                               sharing=data['sharing'], at_capacity=full))
    now = time.time()
    if _cached_usage is None or now - _cached_usage[0] >= STATISTICS_TTL_S:
        _cached_usage = now, usage(now=now)
    at, messages = _cached_usage
    last = messages["last_message_at"]
    places = max(0, data["limit"] - visitors["joined"] - visitors["pending"])
    name, host = html.escape(data['name']), html.escape(data['host'])

    answering = ("on", "Answering") if data["answering"] else ("err", "Not answering")
    if not data["sharing"]:
        door = "Closed: sharing is turned off"
    elif full:
        door = "Closed: every place is taken or reserved"
    else:
        door = "Open"
    lamp, verdict = _WATCH[watch.state]
    health = [("New visitors", html.escape(door)), ("Watchdog", _lamp(lamp, verdict))]
    if watch.checked is not None:
        failed = f"{watch.strikes} failed in a row" if watch.strikes else "No failed checks"
        health.append(("Last check", f'{_utc(watch.checked)}<small>{failed}</small>'))
        if watch.action_at:
            health.append(("Last action", f'{html.escape(watch.action)}<small>{_utc(watch.action_at, dated=True)}</small>'))

    keys = sorted(messages["days"])
    span = (f'{_short_date(datetime.strptime(keys[0], "%Y-%m-%d"))} – '
            f'{_short_date(datetime.strptime(keys[-1], "%Y-%m-%d"))}, UTC') if keys else ""
    unit = "conversation" if messages["conversations_week"] == 1 else "conversations"

    body = (
        '<header class="top"><img src="/assets/img/icon.svg" alt="" width="32" height="32">'
        f'<div class="who"><strong dir="auto">{name}</strong><small>{host}</small></div>'
        f'<span class="state" title="{answering[1]}"><span class="led {answering[0]}"></span>'
        f'<span class="label">{answering[1]}</span></span>'
        f'<a class="theme to-dark" href="#dark" title="Dark theme" aria-label="Dark theme">{_MOON}</a>'
        f'<a class="theme to-light" href="#light" title="Light theme" aria-label="Light theme">{_SUN}</a></header>'
        '<div class="intro"><h1>Usage</h1>'
        '<p>How much this agent is used. Counts only: no names, addresses or conversations.</p></div>'
        '<dl class="tiles">'
        + _tile("People with access", visitors["joined"], f'{places} of {data["limit"]} places left')
        + _tile("Messages · 24 h", messages["day"], f'{messages["hour"]} in the last hour')
        + _tile("Conversations · 24 h", messages["conversations_day"],
                f'{messages["conversations_week"]} in the last 7 days')
        + _tile("Latest message", _ago(at - last) if last else "None yet",
                _utc(last, dated=True) if last else "Nobody has written yet")
        + '</dl><div class="board"><div class="column"><section class="card"><div class="head"><h2>Messages per day</h2>'
        f'<p>{messages["week"]} in the last 7 days · {messages["conversations_week"]} {unit}</p></div>'
        + _days(messages["days"]) + f'<p class="axis">Last {HISTORY_DAYS} days · {span}</p></section>'
        + _languages(visitors)
        + '</div><div class="column"><section class="card"><h2>Health</h2>' + _rows(health)
        + '</section><section class="card"><h2>People</h2>' + _rows((
            ("Joined in the last 24 hours", visitors["joined_day"]),
            ("Joined in the last 7 days", visitors["joined_week"]),
            ("Connected Telegram", visitors["telegram"]),
            ("Places left", places),
        )) + '</section></div></div>'
        + f'<footer>Updated {_utc(at)}. Reload the page for newer figures.</footer>')
    return ('<!doctype html><html lang="en" data-theme="light"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex">'
            f'<title>{name}: usage</title><link rel="icon" href="/assets/img/icon.svg">'
            '<link rel="stylesheet" href="/assets/css/base.css">'
            f'<style>{asset("statistics.css")}</style></head><body>'
            '<i id="light" hidden></i><i id="dark" hidden></i>'
            f'<main>{body}</main></body></html>')
