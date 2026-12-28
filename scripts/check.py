#!/usr/bin/env python3
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tomllib
import urllib.error
import urllib.request

RESERVED = {"std", "dg", "dng", "dungeon", "dungeon2k"}
MAINTAINERS = {"OWNER", "MEMBER", "COLLABORATOR"}
NAME = r"[A-Za-z0-9_-]+"
ENTRY = re.compile(rf"(index|advisories)/({NAME})/({NAME})\.json")
VERSION = re.compile(r"(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})")
REQUIREMENT = re.compile(r"\s*(\^|~|=|>=|>|<=|<)?\s*\d{1,9}(\.\d{1,9}){0,2}\s*")
FIELDS = {"version", "url", "sha256", "deps", "yanked"}
MAX_JSON = 1 << 20
MAX_TARBALL = 100 << 20
MAX_UNPACKED = 1 << 30


class Refused(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Refused(message)


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def tree(commit):
    found = {}
    for line in git("ls-tree", "-r", "-z", "-l", commit).decode("utf-8", "replace").split("\0"):
        if line:
            meta, path = line.split("\t", 1)
            mode, _, blob, size = meta.split()
            found[path] = (mode, blob, size)
    return found


def merged(main, head):
    done = subprocess.run(["git", "merge-tree", "--write-tree", main, head], capture_output=True, text=True)
    need(done.returncode == 0, "PR xung đột với nhánh main: hãy cập nhật nhánh rồi đẩy lại")
    return done.stdout.split()[0]


def unique(pairs):
    out = dict(pairs)
    need(len(out) == len(pairs), "JSON có khoá lặp lại")
    return out


def read_json(files, path):
    mode, blob, size = files[path]
    need(mode == "100644", "phải là file thường, không phải symlink hay file chạy được")
    need(int(size) <= MAX_JSON, "file lớn hơn 1 MB")
    try:
        value = json.loads(git("cat-file", "blob", blob).decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError) as e:
        raise Refused(f"không phải JSON hợp lệ: {e}") from None
    need(isinstance(value, dict), "phải là một object JSON")
    return value


def requirement(text):
    return isinstance(text, str) and all(REQUIREMENT.fullmatch(part) for part in text.split(","))


def versions(value):
    listed = value.get("versions")
    need(set(value) == {"versions"} and isinstance(listed, list) and listed, "phải có đúng một mảng `versions` không rỗng")
    out = {}
    for v in listed:
        need(isinstance(v, dict) and isinstance(v.get("version"), str), "một mục thiếu `version`")
        name = v["version"]
        need(VERSION.fullmatch(name), f"phiên bản `{name}` phải có dạng 1.2.3")
        need(name not in out, f"phiên bản {name} xuất hiện hai lần")
        need(set(v) == FIELDS, f"{name}: phải có đúng các field {', '.join(sorted(FIELDS))}")
        need(isinstance(v["url"], str) and re.fullmatch(r"https://[!-~]+\.tar\.gz", v["url"]),
             f"{name}: `url` phải là địa chỉ https:// của file .tar.gz")
        need(isinstance(v["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", v["sha256"]),
             f"{name}: `sha256` phải là 64 ký tự hex viết thường")
        need(isinstance(v["yanked"], bool), f"{name}: `yanked` phải là true hoặc false")
        need(isinstance(v["deps"], dict), f"{name}: `deps` phải là object")
        for dep, wanted in v["deps"].items():
            need(re.fullmatch(rf"@{NAME}/{NAME}", dep), f"{name}: tên gói phụ thuộc `{dep}` không hợp lệ")
            need(requirement(wanted), f"{name}: yêu cầu phiên bản của `{dep}` không hợp lệ")
        out[name] = v
    return out


class HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        need(newurl.startswith("https://"), "địa chỉ chuyển hướng ra ngoài https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    try:
        with urllib.request.build_opener(HttpsOnly).open(url, timeout=60) as reply:
            data = reply.read(MAX_TARBALL + 1)
    except (OSError, ValueError) as e:
        raise Refused(f"không tải được {url}: {e}") from None
    need(len(data) <= MAX_TARBALL, "tarball lớn hơn 100 MB")
    return data


def manifest_in(tarball):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(tarball)) as f:
            plain = f.read(MAX_UNPACKED + 1)
        need(len(plain) <= MAX_UNPACKED, "tarball giải nén lớn hơn 1 GB")
        roots, manifest, sources = set(), None, 0
        with tarfile.open(fileobj=io.BytesIO(plain), mode="r:") as tar:
            for entry in tar:
                parts = entry.name.split("/")
                need(entry.isreg() or entry.isdir(), f"tarball có mục không phải file hay thư mục: `{entry.name}`")
                need(not re.search(r"[\\:\0]", entry.name) and not {"", ".", ".."} & set(parts),
                     f"tarball có đường dẫn không an toàn: `{entry.name}`")
                roots.add(parts[0])
                if entry.isreg() and parts[1:] == ["dg.toml"]:
                    need(manifest is None and entry.size <= MAX_JSON, "dg.toml lặp lại hoặc quá lớn")
                    manifest = tar.extractfile(entry).read()
                sources += entry.isreg() and parts[1:2] == ["src"] and entry.name.endswith(".dg")
    except (OSError, EOFError, tarfile.TarError) as e:
        raise Refused(f"tarball hỏng: {e}") from None
    need(len(roots) == 1, "tarball phải có đúng một thư mục gốc")
    need(manifest is not None, "tarball thiếu dg.toml ở thư mục gốc")
    need(sources, "tarball không có file .dg nào trong `src/`")
    try:
        return tomllib.loads(manifest.decode("utf-8"))
    except (ValueError, RecursionError) as e:
        raise Refused(f"dg.toml trong tarball sai cú pháp: {e}") from None


def check_new(name, v, files, fetch):
    tarball = fetch(v["url"])
    actual = hashlib.sha256(tarball).hexdigest()
    need(actual == v["sha256"], f"SHA-256 của tarball là {actual}, khác `sha256` trong index")
    manifest = manifest_in(tarball)
    package = manifest.get("package")
    need(isinstance(package, dict) and package.get("name") == name, f"dg.toml phải có `[package] name = \"{name}\"`")
    need(package.get("version") == v["version"], f"dg.toml phải có `version = \"{v['version']}\"`")
    need(manifest.get("deps", {}) == v["deps"], "`deps` trong index khác `[deps]` trong dg.toml")
    need(not v["yanked"], "phiên bản mới không thể đã yank")
    for dep in v["deps"]:
        need(f"index/{dep[1:]}.json" in files, f"gói phụ thuộc `{dep}` chưa có trong registry")


def check_index(name, before, after, files, fetch):
    old = versions(before) if before else {}
    new = versions(after)
    for number, v in old.items():
        need(number in new, f"phiên bản {number} đã đăng thì không được xoá; đặt `yanked: true` thay vào đó")
        same = {k: x for k, x in new[number].items() if k != "yanked"} == {k: x for k, x in v.items() if k != "yanked"}
        need(same, f"phiên bản {number} đã đăng thì chỉ được đổi `yanked`")
    for number, v in new.items():
        if number not in old:
            try:
                check_new(name, v, files, fetch)
            except Refused as e:
                raise Refused(f"{number}: {e}") from None


def check_advisories(value, with_url):
    listed = value.get("advisories")
    need(set(value) == {"advisories"} and isinstance(listed, list), "phải có đúng một mảng `advisories`")
    seen = set()
    for a in listed:
        need(isinstance(a, dict), "mỗi cảnh báo phải là object")
        for field in ["id", "summary", "severity"] + ["url"] * with_url:
            need(isinstance(a.get(field), str) and a[field], f"một cảnh báo thiếu `{field}`")
        need(a["id"] not in seen, f"cảnh báo {a['id']} xuất hiện hai lần")
        seen.add(a["id"])
        affected = a.get("affected", [] if with_url else None)
        need(isinstance(affected, list) and all(map(requirement, affected)), f"{a['id']}: `affected` không hợp lệ")
        need(a.get("fixed") is None or isinstance(a["fixed"], str), f"{a['id']}: `fixed` phải là chuỗi")


def in_organization(owner, user):
    request = urllib.request.Request(f"https://api.github.com/orgs/{owner}/public_members/{user}",
                                     headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status == 204
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


def check_file(path, before, after, user, maintainer, fetch, member):
    if path == "advisories/git.json" and maintainer:
        need(path in after, "không được xoá file này")
        return check_advisories(read_json(after, path), True)
    found = ENTRY.fullmatch(path)
    if not found:
        return need(maintainer, "chỉ người duy trì registry được sửa file này")
    kind, owner, name = found.groups()
    need(maintainer or owner.lower() not in RESERVED, f"`@{owner}` là tên dành riêng")
    need(name != "src", "`src` không dùng làm tên gói được")
    need(maintainer or owner.lower() == user.lower() or member(owner, user),
         f"`@{owner}` không phải tài khoản của @{user}; nếu là tổ chức, hãy để công khai tư cách thành viên")
    need(path in after, "gói đã đăng thì không được xoá hay đổi tên")
    twins = {p for p in after if p.lower() == path.lower() or p.lower().startswith(f"{kind}/{owner}/".lower())
             and p.split("/")[1] != owner}
    need(twins == {path}, f"đã có tên chỉ khác chữ hoa, chữ thường: {', '.join(sorted(twins - {path}))}")
    value = read_json(after, path)
    if kind == "advisories":
        return check_advisories(value, False)
    check_index(name, read_json(before, path) if path in before else None, value, after, fetch)


def check(main, head, user, association, fetch=download, member=in_organization):
    try:
        before, after = tree(main), tree(merged(main, head))
    except Refused as e:
        return 0, [str(e)]
    problems = []
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    for path in changed:
        try:
            check_file(path, before, after, user, association in MAINTAINERS, fetch, member)
        except Refused as e:
            problems.append(f"{path}: {e}")
    return len(changed), problems or ([] if changed else ["PR không đổi file nào"])


def printable(text):
    return re.sub(r"[^\x20-\x7e\u00a0-\u1eff]", "?", text).replace("::", ": :")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    count, problems = check(sys.argv[1], sys.argv[2], os.environ["PR_USER"], os.environ["PR_ASSOCIATION"])
    for problem in problems:
        print(f"::error::{printable(problem)}")
    if not problems:
        print(f"{count} file hợp lệ")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
