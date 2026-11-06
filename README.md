# mintbot Demo

An [AXP](https://github.com/mintbot-ai/agent-extension) extension that turns a
mintbot agent (VPS) into a public demo machine: visitors may try anything, and
once they are done the machine is put back exactly as it was.

## What it does

- **Tool guard** (Hermes `pre_tool_call` hook). Blocks the tools a public demo
  must not offer: `invite_user`, `install_extension`, `uninstall_extension`,
  `send_feedback`, `set_model`, `set_agent_name`, `update_persona`,
  `manage_connections`, `browser_vault`, `cronjob`, `cronjob_manage`,
  `wallclock_job`. The agent gets a message it can relay to the visitor.
- **Demo note** (Hermes `pre_llm_call` hook). Every turn the agent is told it
  is a resettable demo, must not accept real secrets, and should point people
  who want to keep an agent to mintbot.ai. The note's text is fixed per
  config, so it does not break the prompt cache.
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
