# mintbot Demo - agent onboarding

mintbot Demo is an AXP extension published by mintbot.ai. The release flow
(dev builds, signing keys, Beaver journey, promote gate) is written up once, in
the mintbot repository: `developer_tools/agent_skills/axp_package_release.md`.
Read it before cutting a release.

- Code, comments and commit messages are English.
- `python3 -m pytest` before every push. Tests never need root, systemd or
  Hermes: `systemctl`, the clock and the subprocess runner are injected.
- Not yet wired (needs the publisher machine, agent 1091): the dev signing key
  `mintbot.ai-mintbot-demo-dev-2026`, `scripts/release-dev.sh`,
  `scripts/release.sh`, `.github/workflows/dev-build.yml` (copy them from
  mintbot-desktop), and the Beaver journey
  `beaver/journeys/axp_packages/test_mintbot_demo.py`. Until then
  `agent-extension.json` is an unsigned template and its artifact digest is a
  placeholder.
- The watchdog acts on a live machine as root. It may start and restart the
  gateway, put back the pinned files (`config.resolve_paths` refuses relative
  paths, `..` and top-level dirs) and clear caches. Never let it delete what
  a visitor made, never pin a file whose content rotates (`auth.json`), and
  leave the platform's own services to mintbot.
