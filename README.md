# mintbot Demo

An [AXP](https://github.com/mintbot-ai/agent-extension) extension that turns a
mintbot agent (VPS) into a public demo machine: visitors may try anything, and
once they are done the machine is put back exactly as it was.

## What it does

- **Everything works.** The demo is there to show what a mintbot agent can
  do, so no tool is switched off. The operator can still list tools in
  `config.json` `blocked_tools` (Hermes `pre_tool_call` hook).
- **Only the owner can remove the demo.** The manifest declares
  `"management": {"removal": "owner"}`; the mintbot host then hides Remove
  and switch-off from co-users in the panel, refuses them in the local API,
  and the agent's `uninstall_extension` tool refuses on a co-user's turn.
  (Someone with a shell can still delete files; this closes the UI path.)
- **Welcome screen.** `provides.welcome` (audience `co-users`, in en, et, ru,
  de): play freely, but every visitor shares this one agent and can see the
  others' chats, so share nothing private, and no mischief. Shown once per
  browser, in the panel's language.
- **Visitor's language.** A sign-in link `/login?lang=<code>` (e.g. from the
  mintbot.ai "Try it" button, carrying the homepage language) opens the panel
  in that language and saves it as the visitor's own preference.
- **Demo note** (Hermes `pre_llm_call` hook). Every turn the agent is told it
  is a shared, resettable demo, must not accept real secrets, refuses abuse,
  and points people who want their own agent to mintbot.ai. The note's text is
  fixed per config, so it does not break the prompt cache.
- **Reset**. A snapshot of the demo state is taken once. A systemd timer checks
  every two minutes; when a visitor has been quiet for `idle_minutes` (20), or
  `max_minutes` (120) after their first turn, the Hermes gateway is stopped
  (which also ends every process the visitor started from the terminal), the
  configured paths are restored from the snapshot, and the gateway starts again.

Restored by default: Hermes chat history (`state.db*`, `sessions/`), memory,
skills, cron jobs, `/root/projects`, `/root/mintbot-users`, uploads, shared
files (`/opt/mintbot-agent/files`) and the public web root. Everything else
(nginx, the local API, the Hermes install, `config.yaml`, `env`) is the
platform's and is healed by mintbot itself, not by this extension.

## Use

1. Prepare the agent the way the demo should start (persona, a sample
   project, skills ...).
2. Install: `install_extension("https://github.com/mintbot-ai/mintbot-demo")`
   (or the panel). ~20 s later the agent restarts once and that state becomes
   the snapshot.
3. Changed the demo state later? `/opt/mintbot-demo/bin/mintbot-demo snapshot`
   (path: the host's `AXP_PREFIX`).

```
mintbot-demo status            # snapshot, last reset, whether one is due
mintbot-demo reset             # put the machine back now
mintbot-demo snapshot          # make the current state the demo state
```

Settings: `$AXP_STATE_DIR/config.json` (written with the defaults at install,
kept across upgrades): `idle_minutes`, `max_minutes`, `blocked_tools`, `paths`,
`gateway_unit`, `signup_url`.

## Not covered here

- **Who gets in.** Handing each visitor a sign-in (and one visitor at a time)
  is central's job: a "Try it" button on mintbot.ai that gives the visitor a
  one-time panel link to a free demo agent from a pool. This extension only
  makes a machine safe to hand out and puts it back afterwards.
- **Panel settings.** The guard sees tool calls, not panel clicks. A visitor
  with a panel session can still open Settings; the demo panel session should
  be a restricted one (central side).
- **Spend and network abuse.** Cap the demo agent's credit centrally and keep
  outbound mail/scanning blocked at the network level; a hook cannot.
- **mintbot local computers.** The extension refuses to install there: the
  reset needs root.

## Development

`python3 -m pytest` runs everything without root, systemd or Hermes.
`scripts/build-artifact.sh <version>` builds the reproducible release tarball.
Release and signing follow the mintbot package flow (see `AGENTS.md`).
