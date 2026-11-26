# mintbot Demo is installed

In about 20 seconds the agent restarts once to load the demo plugin.

- Every visitor you let in is a co-user with root rights on this server, and
  visitors can see each other's files and sessions. The welcome screen tells
  them so. Do not install this on an agent that holds anything private.
- A watchdog checks the agent every two minutes: it starts or restarts it
  when it stops answering and, if that does not help, puts the settings back
  as they were at install.
- Changed the agent's settings later (another model, say)? Run
  `mintbot-demo pin` so the watchdog goes back to the new ones.
- Settings (blocked tools, watchdog thresholds): `config.json` in the
  extension's state directory.
