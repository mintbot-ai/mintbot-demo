# mintbot Demo

An [AXP](https://github.com/mintbot-ai/agent-extension) extension that turns a
mintbot agent (VPS) into a public demo machine: anyone may join it as a
co-user and try everything, and a watchdog keeps the agent answering.

The demo is an ordinary mintbot agent with this extension on top. Bind it to
one ChatGPT subscription and let visitors use it up; the quota comes back by
itself. Nothing is reset between visitors.

## What it does

- **Everything works.** The demo is there to show what a mintbot agent can
  do, so no tool is switched off. The operator can still list tools in
  `config.json` `blocked_tools` (Hermes `pre_tool_call` hook).
- **Anyone may join.** The manifest declares `"management": {"join": "open"}`;
  the mintbot host then answers at `https://<agent host>/join` with the
  warning below and one button. Pressing it makes the visitor a co-user: they
  land signed in to the panel and can connect Telegram from the welcome
  dialog. The host keeps the door from being held open: the owner's "Allow
  additional users" switch still decides, 200 people at a time, and a few
  joins an hour per address. `/join?lang=<code>` opens the page, and then
  the panel, in that language.
- **Public figures.** `"statistics": "public"`: `https://<agent host>/statistics`
  shows how many people joined and how many messages the agent got (hour,
  day, week, per day). Counts only: no names, addresses or conversations.
- **Welcome screen with the warning.** `provides.welcome` (audience
  `co-users`) introduces the demo agent and, when available, its current host-provided email address in all 21 panel languages. The join page
  reads its `title`, `body` and `intro_with_email`; the panel's first-run
  dialog is the short form the same manifest describes (`kicker`, `lead`,
  `summary`, the `notice_*` fields and the two button labels), so the host
  panel holds no demo copy or layout of its own. Visitors can try the
  agent, but every visitor is a co-user of this one agent
  and server with root rights. The panel shows a visitor only their own
  chats, yet the file system is shared, so other visitors can see their
  sessions and what they do. Share nothing private: others can change or
  delete your work. The welcome ends with an invitation to order a private
  agent at mintbot.ai.
- **Demo note** (Hermes `pre_llm_call` hook). Every turn the agent is told it
  is a shared public demo, must not accept real secrets, refuses abuse, and
  points people who want their own agent to mintbot.ai. The note's text is
  fixed per config, so it does not break the prompt cache.
- **Watchdog.** Every visitor is root, so someone will break the machine. A
  systemd timer runs `mintbot-demo watch` every two minutes:
  - the gateway is stopped, masked or failed: it is started at once;
  - it runs but has not answered its health probe for `restart_after_checks`
    (3) checks in a row: it is restarted;
  - still unwell after `restore_after_checks` (6): the pinned settings are
    put back first (`config.yaml` as it was when the agent last worked; the
    replaced file is kept as `config.yaml.demo-broken`), then a restart;
  - the demo's Hermes plugin was deleted: it is put back and loaded;
  - less than `min_free_mb` (1024) free on `/`: the journal, the package
    cache and temporary files older than a day are cleared. Nothing a
    visitor made in a project is touched.
- **Only the owner can remove the demo.** The manifest declares
  `"management": {"removal": "owner"}`; the mintbot host then hides Remove
  and switch-off from co-users in the panel, refuses them in the local API,
  and the agent's `uninstall_extension` tool refuses on a co-user's turn.
  (Someone with a shell can still delete files; this closes the UI path,
  and the watchdog puts the plugin back.)
- **Visitor's language.** A sign-in link `/login?lang=<code>` opens the panel
  in that language and saves it as the visitor's own preference.

## Use

1. Deploy an ordinary mintbot agent and set it up the way the demo should
   look: persona, model, the ChatGPT subscription, sharing switched on
   (Settings -> Users; switching it off closes `/join` again).
2. Install: `install_extension("https://github.com/mintbot-ai/mintbot-demo")`
   (or the panel). The settings as they are at that moment are pinned, and
   ~20 s later the agent restarts once to load the plugin.
3. Hand out `https://<agent host>/join` and watch
   `https://<agent host>/statistics`. Both addresses are on the extension's
   row in Settings -> Extensions.
4. Changed the agent's settings later (another model, say)? Run
   `mintbot-demo pin` so the watchdog goes back to the new ones.

```
mintbot-demo status            # gateway, last watchdog round, pinned files
mintbot-demo watch             # one watchdog round now
mintbot-demo pin               # make the current settings the known-good ones
```

(The CLI is in the host's `AXP_PREFIX`, e.g. `/opt/mintbot-demo/bin`.)

Settings: `$AXP_STATE_DIR/config.json` (written with the defaults at install,
kept across upgrades): `blocked_tools`, `signup_url`, `gateway_unit`,
`health_url`, `restart_after_checks`, `restore_after_checks`, `pinned_paths`,
`min_free_mb`.

`pinned_paths` must not name a file whose content rotates. The subscription
sign-in (`auth.json`) is such a file: an old token put back would end the
sign-in for good, so a visitor who signs the agent out has to be undone by
the owner.

## Not covered here

- **The door itself.** The join page, its limits and the figures are the
  mintbot host's (`local_api/open_join.py`); this extension only declares
  them. A host that does not know the declarations ignores them, and a
  visitor then needs an ordinary invitation.
- **A visitor who is determined.** Root can stop the watchdog too. It mends
  accidents and casual damage; when a demo gets out of hand, tighten it
  (`blocked_tools`, the host's limits) or redeploy the agent.
- **Spend and network abuse.** The subscription's own quota is the spending
  cap. Keep outbound mail and scanning blocked at the network level; a hook
  cannot.
- **The platform's services** (nginx, the local API): mintbot heals those.
- **mintbot local computers.** The extension refuses to install there: the
  watchdog needs root.

## Development

`python3 -m pytest` runs everything without root, systemd or Hermes.
`scripts/build-artifact.sh <version>` builds the reproducible release tarball.
Release and signing follow the mintbot package flow (see `AGENTS.md`).
