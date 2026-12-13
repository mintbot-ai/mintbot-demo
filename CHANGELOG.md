# Changelog

## 0.1.2

- Own the welcome layout, disclosure, responsive language grid and actions in the signed manifest.
- Offer the panel language picker on arrival, with a label in every supported language. Older panels keep the original welcome.

## 0.1.0

- First version: an ordinary agent that anyone may join as a co-user. Tool
  guard and demo note hooks, welcome screen with the shared-server warning,
  owner-only removal, a watchdog that keeps the gateway answering
  (`mintbot-demo watch`, `pin`, `status`), AXP lifecycle hooks.
- Open join and public usage figures, declared in the manifest
  (`management.join`, `management.statistics`) and served by the host at
  `/join` and `/statistics`.
- The public figures list the panel languages of the people with access now,
  when the host counts them.
- The public figures are drawn like the agent panel: four headline figures,
  messages per day as columns, health and people as plain rows, the whole
  page in one view on a large screen, and a dark/light switch that needs no
  script. The page no longer refreshes itself; it says when it was updated.
- Dropped before release: the snapshot and the idle/max reset. The demo is
  not reset between visitors.
