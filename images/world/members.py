#!/usr/bin/python3 -I -S
"""Refuse a build input tar unless every member stays inside the directories it is for. Reads the listing of the
base image's own tar (LC_ALL=C TZ=UTC tar --numeric-owner --utc -tvf X), so this checks what that tar extracts.

  members.py --root / --dir /opt/venv [--dir ...] [--link /opt/venv/bin/python3.12=/usr/bin/python3.12] < listing

Each member must be a file, directory, symlink or hard link, without setuid/setgid; its name must be relative, without
`..`, inside a --dir once joined to --root, listed once, and not under a symlink of the tar. A symlink must resolve,
following the tar's own symlinks the way the kernel does, inside a --dir, or be one of the exact --link pairs (the
venv's interpreter is the base's). A hard link must name an earlier regular file of the tar. ` -> ` and ` link to `
may appear only between a link's name and target, and a backslash only as one of the listing's escapes.
Runs with the base's /usr/bin/python3 -I -S: nothing from the tar is imported or executed.
"""
import argparse, re, sys

LINE = re.compile(r"^(?P<mode>\S{10}) \d+/\d+ +\S+ \d{4}-\d\d-\d\d \d\d:\d\d (?P<rest>.*)$")
ESCAPE = re.compile(r"\\(?:[\\abfnrtv]|([0-3][0-7]{2}))|\\")


def escaped(s):
    """Whether every backslash in `s` starts an escape GNU tar's listing uses: \\\\, a letter, or three octal digits of
    a byte that is not printable ASCII. Then `/`, `.`, ` -> ` only ever appear as themselves and two names are the
    same in the listing exactly when they are the same in the tar."""
    for m in ESCAPE.finditer(s):
        if m[0] == "\\" or (m[1] and 0x20 <= int(m[1], 8) <= 0x7e):
            return False
    return True


def inside(path, dirs):
    return any(path == d or path.startswith(d + "/") for d in dirs)


def ancestor(path, dirs):
    return any(d.startswith(path.rstrip("/") + "/") for d in dirs)


def join(base, rel):
    return "/" + "/".join(p for p in (base.strip("/") + "/" + rel).split("/") if p not in ("", "."))


def resolve(start, target, links, dirs, allowed):
    """Where `target` (a symlink at `start`) ends up, following the tar's symlinks. Raises ValueError if it ever
    leaves the --dirs other than through their ancestors (anything else outside is the base's, which may hold
    symlinks of its own), or loops."""
    cur = [p for p in start.split("/") if p][:-1]
    todo = target.split("/")
    if target.startswith("/"):
        cur = []
    hops = 0
    while todo:
        p = todo.pop(0)
        if p in ("", "."):
            continue
        if p == "..":
            cur = cur[:-1]
        else:
            cur.append(p)
        path = "/" + "/".join(cur)
        if path in allowed and not [q for q in todo if q not in ("", ".")]:
            return path
        if not inside(path, dirs) and not ancestor(path, dirs):
            raise ValueError(path)
        if path in links:
            hops += 1
            if hops > 40:
                raise ValueError(f"{path} (symlink loop)")
            nxt = links[path]
            cur = [] if nxt.startswith("/") else cur[:-1]
            todo = nxt.split("/") + todo
    path = "/" + "/".join(cur)
    if not inside(path, dirs):
        raise ValueError(path)
    return path


def check(lines, root, dirs, allowed):
    errors, seen, regular, links, members = [], set(), set(), {}, []
    for n, line in enumerate(lines, 1):
        m = LINE.match(line)
        if not m:
            errors.append(f"line {n}: not a tar -tv line: {line!r}")
            continue
        mode, rest = m["mode"], m["rest"]
        kind, target = mode[0], None
        if kind not in "-dlh":
            errors.append(f"{rest}: type {kind!r} (only files, directories, symlinks and hard links)")
            continue
        if mode[3] in "sS":
            errors.append(f"{rest}: setuid")
        if mode[6] in "sS":
            errors.append(f"{rest}: setgid")
        sep = {"l": " -> ", "h": " link to "}.get(kind)
        if [s for s in (" -> ", " link to ") for _ in range(rest.count(s))] != ([sep] if sep else []):
            errors.append(f"{rest}: can't tell the name from the link target")
            continue
        if sep:
            rest, target = rest.split(sep)
        if not escaped(rest) or (target is not None and not escaped(target)):
            errors.append(f"{line}: a backslash not as GNU tar escapes it")
            continue
        name = rest
        if name.startswith("/"):
            errors.append(f"{name}: absolute name")
            continue
        if ".." in name.split("/"):
            errors.append(f"{name}: .. in the name")
            continue
        path = join(root, name)
        if not inside(path, dirs):
            errors.append(f"{name}: {path} is outside {' '.join(dirs)}")
            continue
        if path in seen:
            errors.append(f"{name}: listed twice")
            continue
        seen.add(path)
        if kind == "-":
            regular.add(path)
        elif kind == "l":
            links[path] = target
        elif kind == "h":
            hard = join(root, target)
            if target.startswith("/") or ".." in target.split("/") or hard not in regular:
                errors.append(f"{name}: hard link to {target}, not an earlier regular file of the tar")
        members.append((name, path, kind, target))
    if not members and not errors:
        errors.append("no members")
    exact = {p for p, t in allowed.items() if links.get(p) == t}
    for name, path, kind, target in members:
        parts = path.split("/")
        under = [q for q in ("/".join(parts[:i]) for i in range(2, len(parts))) if q in links]
        if under:
            errors.append(f"{name}: extracted through the symlink {under[0]}")
        if kind == "l" and path not in exact:
            try:
                resolve(path, target, links, dirs, exact)
            except ValueError as e:
                errors.append(f"{name} -> {target}: leaves {' '.join(dirs)} at {e}")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", required=True, help="the directory tar extracts into (-C)")
    ap.add_argument("--dir", action="append", required=True, help="a directory the members may be in")
    ap.add_argument("--link", action="append", default=[], help="PATH=TARGET: a symlink allowed to point outside")
    a = ap.parse_args()
    dirs = [join("/", d) for d in a.dir]
    allowed = dict(l.split("=", 1) for l in a.link)
    lines = sys.stdin.buffer.read().decode("utf-8", "surrogateescape").splitlines()
    errors = check(lines, a.root, dirs, allowed)
    for e in errors[:50]:
        print("members.py:", e, file=sys.stderr)
    if errors:
        print(f"members.py: refused, {len(errors)} problem(s) in {len(lines)} members", file=sys.stderr)
        return 1
    print(f"members.py: {len(lines)} members, all inside {' '.join(dirs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
