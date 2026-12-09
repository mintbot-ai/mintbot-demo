# Changelog

## 0.1.0 (unreleased)

- First version: an ordinary agent that anyone may join as a co-user. Tool
  guard and demo note hooks, welcome screen with the shared-server warning,
  owner-only removal, a watchdog that keeps the gateway answering
  (`mintbot-demo watch`, `pin`, `status`), AXP lifecycle hooks.
- Open join and public usage figures, declared in the manifest
  (`management.join`, `management.statistics`) and served by the host at
  `/join` and `/statistics`.
- The public figures list the panel languages of the people with access now,
  when the host counts them.
- Dropped before release: the snapshot and the idle/max reset. The demo is
  not reset between visitors.
