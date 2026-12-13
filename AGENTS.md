# mintbot Demo - agent onboarding

mintbot Demo is an AXP extension published by mintbot.ai. The release flow
(dev builds, signing keys, Beaver journey, promote gate) is written up once, in
the mintbot repository: `developer_tools/agent_skills/axp_package_release.md`.
Read it before cutting a release.

## AXP ownership boundary (mandatory)

An extension owns its screens, layout, styling, copy, translations and flows. Ship
those in its signed package, not the shared panel, its startup graph, templates,
locales or deployment bundle. A feature flag, a generic name or a lazy import of
package-specific code is **not** isolation. A change to one package's presentation
must require only a package release. This applies to first-run screens too.

The host owns security, accessibility, lifecycle, shared components and narrowly
scoped capabilities (e.g. applying the signed-in user's language). Keep host
contracts package-neutral. Never run publisher JS or inject publisher HTML or
stylesheets in the panel origin. Use isolated AXP views for executable content.
For review: exercise the package and a clean panel without it, verify no package
asset or layout ships or loads there, and add a regression test for the boundary.

### Editing the welcome

Edit `provides.welcome.layout` in `agent-extension.json`. Its nodes, translation
keys, responsive sizing, disclosure, chosen-language mark and actions travel in
the signed manifest, not in the host or a post-install patch. Keep plain title,
body and action labels for older hosts. Test the actual manifest with the host
browser and bridge tests before release. Never ask the host to recognize one
of our fields, CSS classes or package names.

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
