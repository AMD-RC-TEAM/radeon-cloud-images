#!/usr/bin/env python3
# b0_serve.py: the engine's serve/server.py main(), plus an eager heal of dead replicas (radeon-engine4, B0 v2).
# The server restarts a dead replica only from route(), i.e. when a request arrives (serve/replicas.py). Here a daemon
# thread per ReplicaEngine calls its own heal() every B0_HEAL_EVERY_S (15 s); heal() keeps the server's 60 s cooldown and
# starts the engine in the background while the other replicas serve. No change to the server's files.
# The same file as the b0-1x-v3.6 bundle's b0_serve.py; re6/y-ship's serve/replicas.py has the same heal() and alive().
import os, sys, threading, time
sys.path.insert(0, os.getcwd())          # run from the control dir, as server.py is
import serve.replicas as rp

_init = rp.ReplicaEngine.__init__
def _init_heal(self, *a, **k):
    _init(self, *a, **k)
    every = float(os.environ.get("B0_HEAL_EVERY_S", "15"))
    def loop():
        while True:
            time.sleep(every)
            try:
                if any(not e.alive() for e in self.engines): self.heal()
            except Exception as x:   # noqa: BLE001 - never take the server down from here
                print(f"[b0] eager heal check failed: {x}", flush=True)
    threading.Thread(target=loop, name="b0-heal", daemon=True).start()
    print(f"[b0] eager heal on: every {every:g} s, {len(self.engines)} replicas", flush=True)
rp.ReplicaEngine.__init__ = _init_heal

import serve.server as srv
sys.argv[0] = "serve/server.py"
sys.exit(srv.main())
