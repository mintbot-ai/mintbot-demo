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
        return "less than a minute ago"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} days ago"


def _table(rows) -> str:
    return "<table>" + "".join(
        f'<tr><th scope="row">{html.escape(label)}</th><td class="n">{html.escape(str(value))}</td></tr>'
        for label, value in rows) + "</table>"


def _bars(rows) -> str:
    """Counts as rows with a bar each, the largest count filling the width."""
    rows = list(rows)
    most = max((count for _, count in rows), default=0) or 1
    return "<table>" + "".join(
        f'<tr><th scope="row">{html.escape(str(label))}</th>'
        f'<td><span class="bar" style="width:{100 * count // most}%"></span></td>'
        f'<td class="n">{count}</td></tr>' for label, count in rows) + "</table>"


def _languages(visitors) -> str:
    """The panel languages of the people with access, as the host counted and
    named them. An older host sends none: the section is then left out."""
    rows = [(row["name"], row["count"]) for row in visitors.get("languages") or ()
            if isinstance(row, dict) and isinstance(row.get("name"), str)
            and type(row.get("count")) is int and row["count"] > 0]
    if not rows:
        return ""
    return '<section class="bars"><h2>Panel languages of people with access now</h2>' + _bars(rows) + "</section>"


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
    data['at'], messages = _cached_usage
    last = messages["last_message_at"]
    state = ('<span class="up">answering</span>' if data["answering"]
             else '<span class="down">not answering</span>')
    body = f"<p>The agent is {state}."
    if not data["sharing"]:
        body += " It is not taking new visitors because sharing is turned off."
    elif full:
        body += " It is not taking new visitors because all places are occupied or reserved by pending invitations."
    else:
        body += " Sharing is open to new visitors."
    def utc(stamp):
        return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    labels = {"healthy": "Healthy", "stale": "Check overdue", "degraded": "Needs attention", "unknown": "Unknown"}
    body += f'</p><section class="watch"><h2>Watchdog · {labels[watch.state]}</h2>'
    if watch.checked is None:
        body += '<p>No valid check is available.</p>'
    else:
        body += f'<p>Last check: {utc(watch.checked)} · Failed checks in a row: {watch.strikes}</p>'
        if watch.action_at:
            body += f'<p>Last action: {watch.action} · {utc(watch.action_at)}</p>'
    body += '</section><div class="grid"><section><h2>People</h2>' + _table((
        ("Have access now", visitors["joined"]),
        ("Joined in the last 24 hours", visitors["joined_day"]),
        ("Joined in the last 7 days", visitors["joined_week"]),
        ("Connected Telegram", visitors["telegram"]),
        ("Places left", max(0, data["limit"] - visitors["joined"] - visitors["pending"])),
    )) + "</section><section><h2>Messages to the agent</h2>" + _table((
        ("Last hour", messages["hour"]),
        ("Last 24 hours", messages["day"]),
        ("Last 7 days", messages["week"]),
        ("Conversations in the last 24 hours", messages["conversations_day"]),
        ("Conversations in the last 7 days", messages["conversations_week"]),
        ("Latest message", _ago(data["at"] - last) if last else "none yet"),
    ))
    body += "</section></div>" + _languages(visitors)
    body += (f'<details><summary>Messages per day, last {HISTORY_DAYS} days (UTC)</summary>'
             + _bars(messages["days"].items()) + "</details>")
    body += ('<p class="host">Counts only: no names, addresses or conversations. '
             f'Updated {_ago(time.time() - data["at"])}; refreshes every minute.</p>')
    title = html.escape(data['name']) + ': usage'
    host = html.escape(data['host'])
    return ('<!doctype html><html lang="en" data-theme="light"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="refresh" content="60"><meta name="robots" content="noindex">'
            f'<title>{title}</title><link rel="icon" href="/assets/img/icon.svg">'
            '<link rel="stylesheet" href="/assets/css/base.css">'
            f'<style>{asset("statistics.css")}</style><main><p class="host">{host}</p>'
            f'<h1>{title}</h1>{body}</main></html>')
