#!/usr/bin/env python3
"""members.py against tars listed by GNU tar the way the Dockerfile lists them: python3 -I images/world/test_members.py"""
import io, os, subprocess, sys, tarfile, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = ["--root", "/", "--dir", "/opt/venv", "--dir", "/opt/sglang-src", "--dir", "/opt/abot-world",
           "--link", "/opt/venv/bin/python3.12=/usr/bin/python3.12"]
HK = ["--root", "/opt/world-hk", "--dir", "/opt/world-hk"]


def entry(name, kind=tarfile.REGTYPE, target="", mode=0o644, data=b""):
    ti = tarfile.TarInfo(name)
    ti.type, ti.linkname, ti.mode = kind, target, mode
    if kind == tarfile.REGTYPE:
        ti.size = len(data)
    return ti, data


def check(entries, args=RUNTIME):
    """List a tar of `entries` with the base's flags, run members.py on the listing; (exit code, output)."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.tar")
        with tarfile.open(path, "w", format=tarfile.GNU_FORMAT) as t:
            for ti, data in entries:
                t.addfile(ti, io.BytesIO(data) if ti.type == tarfile.REGTYPE else None)
        listing = subprocess.run(["tar", "--numeric-owner", "--utc", "-tvf", path], check=True, capture_output=True,
                                 env={"LC_ALL": "C", "TZ": "UTC", "PATH": os.environ["PATH"]}).stdout
    return run(listing, args)


def run(listing, args):
    r = subprocess.run([sys.executable, "-I", "-S", os.path.join(HERE, "members.py"), *args], input=listing,
                       capture_output=True)
    return r.returncode, (r.stdout + r.stderr).decode()


def listed(lines, args=RUNTIME):
    """members.py on listing lines GNU tar would never print, after the listing of VENV."""
    return run(("\n".join(VENV_LINES + lines) + "\n").encode(), args)


VENV_LINES = ["drwxr-xr-x 0/0               0 1970-01-01 00:00 opt/venv/",
              "drwxr-xr-x 0/0               0 1970-01-01 00:00 opt/venv/bin/",
              "drwxr-xr-x 0/0               0 1970-01-01 00:00 opt/venv/lib/"]


VENV = [entry("opt/venv/", tarfile.DIRTYPE, mode=0o755), entry("opt/venv/bin/", tarfile.DIRTYPE, mode=0o755),
        entry("opt/venv/lib/", tarfile.DIRTYPE, mode=0o755)]


class Members(unittest.TestCase):
    def ok(self, entries, args=RUNTIME):
        code, out = check(entries, args)
        self.assertEqual(code, 0, out)

    def refused(self, entries, why, args=RUNTIME):
        code, out = check(entries, args)
        self.assertEqual(code, 1, out)
        self.assertIn(why, out)

    def test_the_runtime_shape_passes(self):
        self.ok(VENV + [
            entry("opt/venv/bin/python3.12", tarfile.SYMTYPE, "/usr/bin/python3.12"),
            entry("opt/venv/bin/python3", tarfile.SYMTYPE, "python3.12"),
            entry("opt/venv/bin/accelerate", mode=0o755, data=b"#!/opt/venv/bin/python3\n"),
            entry("opt/venv/lib64", tarfile.SYMTYPE, "lib"),
            entry("opt/venv/lib/a b.txt", data=b"x"),
            entry("opt/venv/lib/\u00e9.txt", data=b"x"),
            entry("opt/venv/lib/FONLY__\uff0abf16.aks2", data=b"x"),
            entry("opt/venv/lib/hard", tarfile.LNKTYPE, "opt/venv/lib/\u00e9.txt"),
            entry("opt/sglang-src/", tarfile.DIRTYPE, mode=0o755),
            entry("opt/sglang-src/up", tarfile.SYMTYPE, "../abot-world/x"),
            entry("opt/abot-world/", tarfile.DIRTYPE, mode=0o755)])

    def test_an_empty_listing_is_refused(self):
        self.refused([], "no members")

    def test_a_path_outside_the_three_dirs_is_refused(self):
        self.refused(VENV + [entry("etc/ld.so.preload", data=b"/opt/venv/x.so\n")], "outside")
        self.refused(VENV + [entry("opt/venvx/a", data=b"x")], "outside")
        self.refused([entry("opt/", tarfile.DIRTYPE, mode=0o755)], "outside")

    def test_absolute_names_and_dotdot_are_refused(self):
        self.refused(VENV + [entry("/opt/venv/a", data=b"x")], "absolute")
        self.refused(VENV + [entry("opt/venv/../../usr/bin/tar", data=b"x")], "..")

    def test_a_symlink_resolving_outside_is_refused(self):
        self.refused(VENV + [entry("opt/venv/bin/sh", tarfile.SYMTYPE, "/bin/sh")], "at /bin")
        self.refused(VENV + [entry("opt/venv/x", tarfile.SYMTYPE, "../../etc")], "at /etc")
        self.refused(VENV + [entry("opt/venv/x", tarfile.SYMTYPE, "../rocm/lib")], "at /opt/rocm")

    def test_a_symlink_through_other_symlinks_is_resolved_like_the_kernel(self):
        # lexically d/d/../.. is /opt/venv; through d -> . twice it is /
        self.refused(VENV + [entry("opt/venv/d", tarfile.SYMTYPE, "."),
                             entry("opt/venv/x", tarfile.SYMTYPE, "d/d/../..")], "at /\n")
        self.refused(VENV + [entry("opt/venv/up", tarfile.SYMTYPE, "../../lib"),
                             entry("opt/venv/x", tarfile.SYMTYPE, "up/x")], "leaves")

    def test_a_member_under_a_symlink_is_refused(self):
        self.refused(VENV + [entry("opt/venv/lib64", tarfile.SYMTYPE, "lib"),
                             entry("opt/venv/lib64/x.so", data=b"x")], "through the symlink")

    def test_the_allowed_link_is_exact(self):
        self.refused(VENV + [entry("opt/venv/bin/python3.12", tarfile.SYMTYPE, "/usr/bin/python3")], "leaves")
        self.refused(VENV + [entry("opt/venv/bin/python3.12", tarfile.SYMTYPE, "/usr/bin/python3.12"),
                             entry("opt/venv/bin/x", tarfile.SYMTYPE, "python3.12/../../../../etc")], "leaves")

    def test_hardlinks_must_name_an_earlier_regular_member_inside(self):
        self.refused(VENV + [entry("opt/venv/h", tarfile.LNKTYPE, "etc/shadow")], "hard link")
        self.refused(VENV + [entry("opt/venv/s", tarfile.SYMTYPE, "lib"),
                             entry("opt/venv/h", tarfile.LNKTYPE, "opt/venv/s")], "hard link")

    def test_devices_fifos_and_setid_bits_are_refused(self):
        self.refused(VENV + [entry("opt/venv/null", tarfile.CHRTYPE, mode=0o666)], "type")
        self.refused(VENV + [entry("opt/venv/fifo", tarfile.FIFOTYPE, mode=0o644)], "type")
        self.refused(VENV + [entry("opt/venv/bin/su", mode=0o4755, data=b"x")], "setuid")
        self.refused(VENV + [entry("opt/venv/bin/sg", mode=0o2755, data=b"x")], "setgid")

    def test_a_name_listed_twice_is_refused(self):
        self.refused(VENV + [entry("opt/venv/a", data=b"x"), entry("opt/venv/a", tarfile.SYMTYPE, "/etc")], "twice")

    def test_tar_escapes_are_accepted_and_anything_else_with_a_backslash_is_refused(self):
        self.ok(VENV + [entry("opt/venv/a\\b", data=b"x"), entry("opt/venv/c\nd", data=b"x"),
                        entry("opt/venv/e\x7f\x1b", data=b"x"), entry("opt/venv/l", tarfile.SYMTYPE, "a\\b")])
        for name in ("opt/venv/a\\x", "opt/venv/\\056\\056/x", "opt/venv/\\057etc", "opt/venv/a\\", "opt/venv/\\12"):
            code, out = listed([f"-rw-r--r-- 0/0               1 1970-01-01 00:00 {name}"])
            self.assertEqual(code, 1, name)
            self.assertIn("not as GNU tar escapes it", out)
        code, out = listed(["lrwxrwxrwx 0/0               0 1970-01-01 00:00 opt/venv/l -> \\056\\056/\\056\\056/etc"])
        self.assertEqual(code, 1, out)
        self.assertIn("not as GNU tar escapes it", out)

    def test_an_arrow_outside_the_link_field_is_refused(self):
        self.refused(VENV + [entry("opt/venv/a -> b", data=b"x")], "can't tell the name from the link target")
        self.refused(VENV + [entry("opt/venv/a link to b", data=b"x")], "can't tell the name from the link target")
        self.refused(VENV + [entry("opt/venv/d -> e/", tarfile.DIRTYPE, mode=0o755)], "can't tell")
        self.refused(VENV + [entry("opt/venv/a link to b", tarfile.SYMTYPE, "c")], "can't tell")
        self.refused(VENV + [entry("opt/venv/f", data=b"x"),
                             entry("opt/venv/a -> b", tarfile.LNKTYPE, "opt/venv/f")], "can't tell")

    def test_hk_pin_stays_under_its_dir(self):
        self.ok([entry("./", tarfile.DIRTYPE, mode=0o755), entry("./autotune/", tarfile.DIRTYPE, mode=0o700),
                 entry("./autotune/k.json", data=b"{}")], HK)
        self.refused([entry("./", tarfile.DIRTYPE, mode=0o755), entry("./x", tarfile.SYMTYPE, "../venv")], "leaves",
                     HK)
        self.refused([entry("../world-hk2/x", data=b"x")], "..", HK)


if __name__ == "__main__":
    unittest.main()
