# The public pages

The AXP archive contains the renderer, the private statistics/watchdog projection,
layout styles and the direct-visit link and join-state notices for every panel locale. Nothing is
fetched from another site. Both pages take their colors, type and radii from the
agent's regular panel stylesheet (`/assets/css/base.css`, light theme); `join.css` is
layout only. The statistics page also has a dark theme and a switch for it, with no
script (the host's CSP forbids one): it follows the visitor's system until the links
`#dark` / `#light` make an empty anchor the `:target`, so the choice stays in the
address. base.css ties its light values to `data-theme="light"`, which CSS cannot
change, so `statistics.css` repeats the panel tokens the page uses as `light-dark()`
pairs (base.css's light value, then its dark one) and defines nothing else. A
refresh would only move to the fragment and never reload, so the page has none; it
says when its figures were taken. Join also
uses the panel's logo, flag SVGs and language registry; the signed installed record supplies plain-text
welcome fields. `body` is complete localized copy without an address, including on an older host.
The same manifest describes the panel's first-run dialog (`kicker`, `lead`, `summary`, `notice_*`,
`button`, `telegram_button`): the host draws that short form for any package and names none.
When the host supplies `agent_email` from `mail_store.address()`, `intro_with_email`
replaces the first paragraph; its single `{agent_email}` becomes a mailto link.
Missing or unsafe addresses leave the ordinary body intact. No mailbox messages
or credentials are requested or passed. The only other prose link is mintbot.ai.
Direct GET visitors return to the marketing site in their selected language;
this page has no invitation form.

Install and upgrade place `mintbot-demo-pages.service` beside the watchdog. It
listens only on `/run/mintbot-demo-pages/renderer.sock` (root-private directory),
with a read-only system, no Linux capabilities, a private network and only Unix
sockets. It reads a capped watchdog record and message metadata (not message
text); only counts, timestamps and allowlisted action categories are public.
The host sends selected welcome fields, public labels and aggregate member
counts, never the incoming HTTP request or credentials. Among the counts are the
panel languages of the people with access now, by English name; a host that
sends none gets the figures without that section. All HTML is scriptless.
Only the host can issue an invitation, enforce sharing, capacity and rate limits,
or access the panel session. Disable stops the renderer; uninstall removes it.

## Rollout

Update the signed package on demo agents and confirm its service is active before
rolling out the host boundary. The earlier host can still serve its own pages.
A new host with an old or stopped renderer fails closed (503); no invitation is
issued and marketing readiness stays off. Missing/disabled package: 404. Watchdog
config and pins are preserved on upgrade. Non-demo hosts install no renderer.
For service supervision inspect `systemctl status mintbot-demo-pages.service`.

## Cross-repository browser smoke

With both checkouts available, build the test artifact into the host worktree's
`.demo-smoke` directory, copy the matching `agent-extension.json` there, then run
`bash developer_tools/run_tests.sh mintbot_tests/agent/test_demo_package_browser.py`
from the host checkout. Remove the two disposable inputs afterward. The sandbox
runs a renderer from that artifact on a temporary Unix socket, drives the actual
host routes and checks desktop, mobile, RTL, flag selection, safe links, marketing return
locale, health, statistics history and disabled state without contacting a VPS.
