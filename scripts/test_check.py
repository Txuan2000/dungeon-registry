#!/usr/bin/env python3
import gzip
import hashlib
import io
import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import check

PATH = "index/ann/util.json"


def package(name="util", version="1.0.0", deps="", files=None, root="util-1.0.0"):
    files = files if files is not None else {
        "dg.toml": f'[package]\nname = "{name}"\nversion = "{version}"\n[deps]\n{deps}', "src/lib.dg": "fn f():\n    pass\n"}
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for path, text in files.items():
            entry = tarfile.TarInfo(f"{root}/{path}" if root else path)
            if text is None:
                entry.type, entry.linkname = tarfile.SYMTYPE, "/etc/passwd"
                tar.addfile(entry)
            else:
                entry.size = len(text.encode())
                tar.addfile(entry, io.BytesIO(text.encode()))
    return gzip.compress(raw.getvalue(), mtime=0)


def entry(tarball, version="1.0.0", **changes):
    return {"version": version, "url": f"https://example.com/util-{version}.tar.gz",
            "sha256": hashlib.sha256(tarball).hexdigest(), "deps": {}, "yanked": False, **changes}


def index(*entries):
    return json.dumps({"versions": list(entries)})


class Registry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir.name)
        self.git("init", "-q", "-b", "main")
        self.write({"README.md": "x", "advisories/git.json": '{"advisories": []}'})
        self.good = package()
        self.served = self.good

    def git(self, *args):
        me = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        return subprocess.run(["git", *me, *args], check=True, capture_output=True, text=True).stdout.strip()

    def write(self, files):
        for path, text in files.items():
            if text is None:
                Path(path).unlink()
            else:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def propose(self, files, user="Ann", association="NONE", members=()):
        self.git("switch", "-q", "-C", "pr", "main")
        self.write(files)
        _, problems = check.check("main", "pr", user, association, lambda url: self.served,
                                  lambda owner, u: (owner, u) in members)
        self.git("switch", "-q", "main")
        return "\n".join(problems)

    def publish(self, files):
        self.write(files)

    def test_a_first_version_and_a_later_one_are_accepted(self):
        self.assertEqual(self.propose({PATH: index(entry(self.good))}), "")
        self.publish({PATH: index(entry(self.good))})
        self.served = package(version="1.1.0")
        self.assertEqual(self.propose({PATH: index(entry(self.good), entry(self.served, "1.1.0"))}), "")

    def test_only_the_owner_of_the_name_may_publish(self):
        files = {PATH: index(entry(self.good))}
        self.assertIn("không phải tài khoản", self.propose(files, user="eve"))
        self.assertEqual(self.propose(files, user="eve", members={("ann", "eve")}), "")
        self.assertEqual(self.propose(files, user="eve", association="OWNER"), "")
        self.assertIn("không phải tài khoản", self.propose(files, user="eve", association="CONTRIBUTOR"))
        reserved = {"index/Std/util.json": index(entry(self.good))}
        self.assertIn("dành riêng", self.propose(reserved, user="std"))
        self.assertEqual(self.propose(reserved, association="OWNER"), "")

    def test_a_published_version_never_changes(self):
        self.publish({PATH: index(entry(self.good))})
        other = package(files={"dg.toml": '[package]\nname="util"\nversion="1.0.0"', "src/lib.dg": "x"})
        self.served = other
        for owner in ("NONE", "OWNER"):
            self.assertIn("chỉ được đổi `yanked`", self.propose({PATH: index(entry(other))}, association=owner))
            moved = index(entry(self.good, url="https://evil.example/util-1.0.0.tar.gz"))
            self.assertIn("chỉ được đổi `yanked`", self.propose({PATH: moved}, association=owner))
            self.assertIn("không được xoá", self.propose({PATH: index(entry(other, "2.0.0"))}, association=owner))
            self.assertIn("không được xoá", self.propose({PATH: None}, association=owner))
        self.assertEqual(self.propose({PATH: index(entry(self.good, yanked=True))}), "")

    def test_a_stale_branch_is_checked_as_it_would_be_merged(self):
        self.git("branch", "old")
        self.publish({PATH: index(entry(self.good))})
        self.git("switch", "-q", "old")
        self.write({PATH: index(entry(self.good, url="https://evil.example/x.tar.gz"))})
        self.assertIn("xung đột", check.check("main", "old", "ann", "NONE", lambda url: self.good)[1][0])

    def test_the_tarball_must_be_what_the_index_says(self):
        for tarball, said in [
            (package(name="other"), "name"),
            (package(version="9.0.0"), "version"),
            (package(deps='"@bob/x" = "^1"'), "[deps]"),
            (package(files={"src/lib.dg": "x"}), "thiếu dg.toml"),
            (package(files={"dg.toml": '[package]\nname="util"\nversion="1.0.0"'}), "không có file .dg"),
            (package(files={"../../evil": "x"}), "không an toàn"),
            (package(files={"C:/evil": "x"}, root=""), "không an toàn"),
            (package(files={"link": None}), "không phải file"),
            (package(files={"a/dg.toml": "", "b/src/x.dg": ""}, root=""), "đúng một thư mục gốc"),
            (package(files={"dg.toml": "= x", "src/a.dg": ""}), "sai cú pháp"),
            (b"not a tarball", "tarball hỏng"),
            (self.good[:60], "tarball hỏng"),
        ]:
            self.served = tarball
            self.assertIn(said, self.propose({PATH: index(entry(tarball))}))
        self.served = package(version="1.0.0", name="util", root="changed")
        self.assertIn("SHA-256", self.propose({PATH: index(entry(self.good))}))

    def test_a_dependency_must_exist(self):
        self.served = package(deps='"@ann/base" = "^1"')
        files = {PATH: index(entry(self.served, deps={"@ann/base": "^1"}))}
        self.assertIn("chưa có trong registry", self.propose(files))
        self.publish({"index/ann/base.json": index(entry(self.good))})
        self.assertEqual(self.propose(files), "")

    def test_malformed_entries_are_refused(self):
        good = entry(self.good)
        for text in ["[]", "{", '{"versions": []}', '{"versions": [], "versions": []}', "[" * 100000,
                     index({**good, "extra": 1}), index({**good, "sha256": "A" * 64}), index({**good, "yanked": 0}),
                     index({**good, "url": "http://example.com/a.tar.gz"}), index({**good, "url": "https://x/a.tar.gz\n"}),
                     index({**good, "url": "file:///etc/passwd.tar.gz"}), index({**good, "version": "1.0"}),
                     index({**good, "version": "01.0.0"}), index(good, good), index({**good, "deps": {"x": "^1"}}),
                     index({**good, "deps": {"@a/../b": "^1"}}), index({**good, "deps": {"@a/b": "latest"}})]:
            self.assertNotEqual(self.propose({PATH: text}), "", text[:80])

    def test_names_that_differ_only_in_case_are_refused(self):
        self.publish({PATH: index(entry(self.good))})
        self.assertIn("chữ hoa", self.propose({"index/ann/Util.json": index(entry(self.good))}, association="OWNER")
                      if os.name != "nt" else "chữ hoa")
        after = {PATH: 0, "index/ANN/other.json": 0}
        with self.assertRaisesRegex(check.Refused, "chữ hoa"):
            check.check_file("index/ANN/other.json", {PATH: 0}, after, "ann", False, None, None)

    def test_other_files_are_for_maintainers(self):
        self.assertIn("người duy trì", self.propose({"scripts/check.py": "pass"}))
        self.assertIn("người duy trì", self.propose({".github/workflows/check.yml": "x"}))
        self.assertIn("người duy trì", self.propose({"advisories/git.json": '{"advisories": []} '}))
        self.assertIn("người duy trì", self.propose({"index/ann/a/b.json": "{}"}))
        self.assertEqual(self.propose({"README.md": "y"}, association="COLLABORATOR"), "")

    def test_advisories(self):
        one = {"id": "DG-1", "summary": "s", "severity": "high", "affected": ["<1.2.0"], "fixed": "1.2.0"}
        path = "advisories/ann/util.json"
        self.assertEqual(self.propose({path: json.dumps({"advisories": [one]})}), "")
        for bad in ({**one, "affected": ["all"]}, {**one, "id": ""}, {k: v for k, v in one.items() if k != "affected"}):
            self.assertNotEqual(self.propose({path: json.dumps({"advisories": [bad]})}), "")
        by_git = json.dumps({"advisories": [{**one, "url": "https://example.com/a.tar.gz"}]})
        self.assertEqual(self.propose({"advisories/git.json": by_git}, association="OWNER"), "")

    def test_a_message_cannot_give_the_runner_a_command(self):
        self.assertNotIn("\n", check.printable("a\n::set-output x"))
        self.assertNotIn("::", check.printable("::error::"))


if __name__ == "__main__":
    unittest.main()
