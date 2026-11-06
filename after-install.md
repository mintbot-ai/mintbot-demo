# mintbot Demo is installed

In about 20 seconds the agent restarts once. The machine as it is at that
moment becomes the demo snapshot: every reset puts it back to exactly that.

- Change the demo starting state later: prepare it, then run
  `mintbot-demo snapshot`.
- Settings (idle/max minutes, blocked tools, reset paths):
  `config.json` in the extension's state directory.
- A reset deletes everything visitors created in the reset paths. Do not
  install this on an agent whose data you want to keep.
