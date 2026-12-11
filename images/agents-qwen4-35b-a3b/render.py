#!/usr/bin/env python3
# render.py TEMPLATE OUT --model DIR --app DIR --b0 DIR --log DIR --cards N --host H --port P [--api-key-env VAR]
# Fills the B0 config template: one replica per visible card (HIP indices 0..N-1), paths substituted.
# The same file as the b0-1x-v3.6 bundle's render.py (radeon-engine4).
import argparse, json
p = argparse.ArgumentParser()
for k in ("template", "out"): p.add_argument(k)
for k in ("--model", "--app", "--b0", "--log", "--host"): p.add_argument(k, required=True)
p.add_argument("--cards", type=int, required=True); p.add_argument("--numa-cpus", default=""); p.add_argument("--port", type=int, required=True)
a = p.parse_args()
s = open(a.template).read()
for t, v in (("@MODEL@", a.model), ("@APP@", a.app), ("@B0@", a.b0), ("@LOG@", a.log)): s = s.replace(t, v)
c = json.loads(s)
c["host"], c["port"] = a.host, a.port
if a.numa_cpus: c["env"]["STRATA_NUMA_CPUS"] = a.numa_cpus
c["gpu"] = list(range(a.cards)); c["gpus_asked"] = True
if a.cards > 1: c["replicas"] = [{"gpus": [i]} for i in range(a.cards)]
json.dump(c, open(a.out, "w"), indent=1)
print("render: %d card(s), %s:%d -> %s" % (a.cards, a.host, a.port, a.out))
