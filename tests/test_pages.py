"""Package owns public rendering, language chrome, usage aggregation and watch projection."""
import json
from pathlib import Path
import re
import sqlite3
import time

import pytest
from mintbot_demo import pages

ROOT = Path(__file__).resolve().parents[1]
WELCOME = json.loads((ROOT / 'agent-extension.json').read_text())['provides']['welcome']
CHROME = json.loads(pages.asset('chrome.json'))


def test_all_locales_render_safe_text_and_one_private_site_link():
    langs = {code: dict(native=code, region='gb', rtl=code=='fa') for code in CHROME}
    assert len(langs) == 21 and set(langs) == {'en', *WELCOME['localized']}
    for code in langs:
        text = WELCOME if code == 'en' else WELCOME['localized'][code]
        payload = dict(name='A&B', host='demo.invalid', notice='', languages=langs,
                       texts=text, lang=code, picker_label='Language')
        page = pages.join(payload)
        assert 'agent1234@mintbot.ai' not in page and 'mailto:' not in page
        for address in ('agent8215@mintbot.dev', 'agent1234@mintbot.ai'):
            rendered = pages.join({**payload, 'agent_email': address})
            assert f'href="mailto:{address}"' in rendered and '{agent_email}' not in rendered
            assert text['intro_with_email'].split('{agent_email}')[0] in rendered
        assert pages.join({**payload, 'agent_email':'x@y.test?bcc=other'}) == page
        assert page.count('href="https://mintbot.ai"') == 1, code
        marketing = 'https://mintbot.ai/' + ('' if code == 'en' else code + '/')
        assert page.count('hreflang=') == 21 and '<form' not in page
        assert f'href="{marketing}"' in page and text['button'] not in page
        for state in ('closed', 'busy', 'full'):
            closed = pages.join({**payload, 'notice': state})
            assert CHROME[code]['join.' + state] in closed and '<form ' not in closed
    assert pages._plain('<b>e&f</b> other@mintbot.ai mintbot.ai.evil') == '<p>&lt;b&gt;e&amp;f&lt;/b&gt; other@mintbot.ai mintbot.ai.evil</p>'


def _state_db(path, rows):
    conn = sqlite3.connect(path)
    conn.executescript("CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT);"
                       "CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,"
                       " content TEXT, timestamp REAL);")
    sources = {session: source for session, source, _, _ in rows}
    conn.executemany("INSERT INTO sessions VALUES (?,?)", sources.items())
    conn.executemany("INSERT INTO messages (session_id, role, content, timestamp) VALUES (?,?,?,?)",
                     [(session, role, "a private sentence", stamp) for session, _, role, stamp in rows])
    conn.commit()
    conn.close()
    return path


NOW = 1_800_000_000.0  # 2027-01-15 08:00 UTC


def test_usage_counts_what_people_sent_and_nothing_else(tmp_path):
    db = _state_db(tmp_path / "state.db", [
        ("old", "api_server", "user", NOW - 20 * 86400),      # before the window
        ("a", "api_server", "user", NOW - 3 * 86400),
        ("a", "api_server", "assistant", NOW - 3 * 86400 + 5),
        ("job", "cron", "user", NOW - 7200),                   # no person sent it
        ("b", "telegram", "user", NOW - 7000),
        ("b", "telegram", "tool", NOW - 6990),
        ("b", "telegram", "user", NOW - 1800),
        ("c", None, "user", NOW - 60),
        ("c", None, "user", NOW + 500),                        # a clock that ran ahead
    ])
    figures = pages.usage(db, now=NOW)
    assert (figures["hour"], figures["day"], figures["week"]) == (2, 3, 4)
    assert (figures["conversations_day"], figures["conversations_week"]) == (2, 3)
    assert figures["last_message_at"] == NOW - 60
    assert len(figures["days"]) == pages.HISTORY_DAYS
    assert figures["days"]["2027-01-15"] == 3 and figures["days"]["2027-01-12"] == 1
    assert sum(figures["days"].values()) == 4


def test_usage_of_an_agent_without_history_is_all_zeros(tmp_path):
    figures = pages.usage(tmp_path / "absent.db", now=NOW)
    assert figures["week"] == 0 and figures["last_message_at"] is None
    (tmp_path / "broken.db").write_text("not a database")
    assert pages.usage(tmp_path / "broken.db", now=NOW)["week"] == 0


@pytest.mark.parametrize('age,well,strikes,state', [(0,True,0,'healthy'),(0,False,0,'degraded'),
    (0,True,2,'degraded'),(301,True,0,'stale'),(-500,True,0,'unknown'),(0,True,False,'unknown')])
def test_watch_projection_does_not_read_history_or_expose_reports(tmp_path, monkeypatch, age, well, strikes, state):
    monkeypatch.setenv('AXP_STATE_DIR', str(tmp_path))
    checked = time.time() - age
    (tmp_path/'watch.json').write_text(json.dumps(dict(checked=checked, well=well, strikes=strikes,
        last_actions=['put back the pinned /private-token'], last_action_at=checked)))
    data = dict(health_only=True, visitors=dict(joined=0,pending=0,joined_day=0,joined_week=0,telegram=0),
                limit=200,sharing=True,answering=True,name='Demo',host='demo.invalid')
    monkeypatch.setattr(pages, 'usage', lambda **kw: pytest.fail('health must not scan history'))
    assert json.loads(pages.statistics(data)) == dict(watchdog=state,at_capacity=False,sharing=True,answering=True)
    monkeypatch.setattr(pages, '_cached_usage', None)
    reads = []
    def usage(now):
        reads.append(now)
        return dict(hour=0,day=0,week=0,conversations_day=0,conversations_week=0,last_message_at=None, days={'2026-01-01':0})
    monkeypatch.setattr(pages, 'usage', usage)
    html = pages.statistics({**data, 'health_only':False})
    assert 'Last 14 days' in html and 'private-token' not in html
    if state == 'healthy':
        assert 'Restored settings' in html
    pages.statistics({**data, 'health_only':False})
    assert len(reads) == 1


def test_public_pages_take_their_look_from_the_panel_stylesheet(tmp_path, monkeypatch):
    monkeypatch.setenv('AXP_STATE_DIR', str(tmp_path))
    monkeypatch.setattr(pages, '_cached_usage', None)
    monkeypatch.setattr(pages, 'usage', lambda now: dict(
        hour=0, day=0, week=0, conversations_day=0, conversations_week=0,
        last_message_at=None, days={'2026-01-01': 0}))
    figures = pages.statistics(dict(
        health_only=False, visitors=dict(joined=0, pending=0, joined_day=0, joined_week=0, telegram=0),
        limit=200, sharing=True, answering=True, name='Demo', host='demo.invalid'))
    welcome = pages.join(dict(name='Demo', host='demo.invalid', notice='', texts=WELCOME, lang='en',
                              languages={'en': dict(native='English', region='gb')}, picker_label='Language'))
    for page in (figures, welcome):
        # The panel's light theme, and its stylesheet ahead of the page's own layout.
        assert '<html lang="en" data-theme="light">' in page
        assert page.index('<link rel="stylesheet" href="/assets/css/base.css">') < page.index('<style>')
        assert '<script' not in page
    # The join sheet is layout only.
    css = pages.asset('join.css')
    assert 'color-scheme' not in css and not re.search(r'(?<![\w-])--[\w-]+\s*:', css)
    # The figures repeat only panel tokens, each as a light/dark pair, and only
    # where the browser can switch them; the rest of the sheet is layout.
    css = pages.asset('statistics.css')
    supported = css[css.index('@supports (color: light-dark(#000, #fff))'):css.index('html, body {')]
    declared = re.findall(r'(?<![\w-])(--[\w-]+)\s*:([^;]*);', css)
    assert declared and all(name in supported and 'light-dark(' in value for name, value in declared)
    assert not re.search(r'#[0-9a-fA-F]{3,8}\b', css.replace(supported, ''))


def _figures(tmp_path, monkeypatch, days=None, **visitors):
    monkeypatch.setenv('AXP_STATE_DIR', str(tmp_path))
    monkeypatch.setattr(pages, '_cached_usage', None)
    monkeypatch.setattr(pages, 'usage', lambda now: dict(
        hour=1, day=2, week=3, conversations_day=1, conversations_week=1,
        last_message_at=now - 300, days=days or {'2026-01-01': 0}))
    return pages.statistics(dict(
        health_only=False, limit=200, sharing=True, answering=True, name='Demo', host='demo.invalid',
        visitors=dict(joined=8, pending=0, joined_day=0, joined_week=0, telegram=0, **visitors)))


def test_the_theme_switch_needs_no_script_and_keeps_the_figures_still(tmp_path, monkeypatch):
    figures = _figures(tmp_path, monkeypatch)
    # The chosen theme lives in the address's fragment: an empty anchor each,
    # and the switch is two plain links to them.
    assert '<i id="light" hidden></i><i id="dark" hidden></i>' in figures
    assert 'href="#dark"' in figures and 'href="#light"' in figures
    # A refresh would only move to the fragment and never reload, so there is none.
    assert 'http-equiv="refresh"' not in figures and 'Reload the page' in figures
    # The old watchdog box with its coloured edge is gone.
    assert 'class="watch"' not in figures and 'border-inline-start' not in pages.asset('statistics.css')


def test_messages_per_day_are_columns_against_the_busiest_day(tmp_path, monkeypatch):
    figures = _figures(tmp_path, monkeypatch, days={
        '2026-12-08': 40, '2026-12-06': 0, '2026-12-07': 1, '2026-12-09': 10})
    columns = re.findall(r'<li tabindex="0" style="--h:(\d+)%">(.*?)</li>', figures)
    # Oldest first; a quiet day keeps a sliver, an empty one draws nothing.
    assert [height for height, _ in columns] == ['0', '2', '100', '25']
    assert 'Tue 8 Dec: 40 messages' in columns[2][1] and 'Mon 7 Dec: 1 message<' in columns[1][1]
    # Only the peak carries its number on the chart.
    assert re.findall(r'<span class="cap" aria-hidden="true">(\d+)</span>', figures) == ['40']
    assert 'Last 14 days · 6 Dec – 9 Dec, UTC' in figures
    # Nobody wrote yet: zero columns, no peak, nothing divided by zero.
    quiet = _figures(tmp_path, monkeypatch, days={'2026-12-09': 0})
    assert 'class="cap"' not in quiet and '--h:0%' in quiet


def test_statistics_list_the_panel_languages_the_host_counted(tmp_path, monkeypatch):
    monkeypatch.setenv('AXP_STATE_DIR', str(tmp_path))
    monkeypatch.setattr(pages, '_cached_usage', None)
    monkeypatch.setattr(pages, 'usage', lambda now: dict(
        hour=0, day=0, week=0, conversations_day=0, conversations_week=0,
        last_message_at=None, days={'2026-01-01': 0}))
    heading = 'Panel languages'

    def page(**visitors):
        return pages.statistics(dict(
            health_only=False, limit=200, sharing=True, answering=True, name='Demo', host='demo.invalid',
            visitors=dict(joined=8, pending=0, joined_day=0, joined_week=0, telegram=0, **visitors)))

    figures = page(languages=[dict(name='English', count=6), dict(name='<Estonian>', count=3),
                              dict(name='Empty', count=0), dict(name='Text', count='2'), 'fr', dict(count=1)])
    section = figures[figures.index(heading):]
    # The host's order, each bar against the most used language; nothing malformed is drawn.
    assert re.findall(r'<li><span>(.*?)</span><span class="fill" style="--w:(\d+)%"></span>'
                      r'<span class="n">(\d+)</span></li>', section) == [('English', '100', '6'), ('&lt;Estonian&gt;', '50', '3')]
    # An older host counts no languages, and a demo nobody joined has none.
    assert heading not in page() and heading not in page(languages=[])


@pytest.mark.parametrize('raw', [b'{', b'[]', b'x' * 32769])
def test_invalid_watch_is_unknown(tmp_path, raw):
    (tmp_path / 'watch.json').write_bytes(raw)
    assert pages.read_watch(tmp_path, time.time()).state == 'unknown'
