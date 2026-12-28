# dungeon-registry

Chỉ mục gói của ngôn ngữ [Dungeon](https://github.com/Txuan2000/dungeon-lang) (`dg`). Repo chỉ chứa file JSON tĩnh;
`dg` đọc chúng qua `https://raw.githubusercontent.com/Txuan2000/dungeon-registry/main/`.

## Dùng gói

```toml
# dg.toml
[deps]
"@chu/ten" = "^1.2"     # cũng nhận: "1.2", "~1.2", "=1.2.3", ">=1.2, <2"
```

`dg build` chọn phiên bản thấp nhất thỏa mọi yêu cầu (MVS), kiểm SHA-256 của tarball trước khi giải nén và ghi vào
`dg.lock`. `dg update` nâng lên phiên bản mới nhất thỏa yêu cầu. `dg audit` đối chiếu `dg.lock` với `advisories/`.

## Cấu trúc

- `index/<chủ>/<tên>.json` — các phiên bản của gói `@<chủ>/<tên>`:

  ```json
  {"versions": [
    {"version": "1.2.0",
     "url": "https://github.com/<chủ>/<repo>/releases/download/v1.2.0/<tên>-1.2.0.tar.gz",
     "sha256": "<64 ký tự hex: SHA-256 của file .tar.gz>",
     "deps": {"@khac/goi": "^1"},
     "yanked": false}
  ]}
  ```

  Tarball có đúng một thư mục gốc, bên trong là `dg.toml` (`[package] name` = `<tên>`, `version`) và `src/`.
  `deps` chỉ gồm gói registry và phải trùng `[deps]` trong `dg.toml` của tarball.

- `advisories/<chủ>/<tên>.json` — cảnh báo bảo mật (dạng OSV rút gọn):

  ```json
  {"advisories": [
    {"id": "DG-2026-0001", "summary": "...", "severity": "high",
     "affected": ["<1.2.0"], "fixed": "1.2.0"}
  ]}
  ```

- `advisories/git.json` — cảnh báo cho gói lấy qua git; mỗi mục có thêm `"url"` khớp url tarball trong `dg.lock`.

## Quy tắc

- Namespace = tên tài khoản/tổ chức GitHub: `@<chủ>/<tên>`. Mỗi người chỉ đăng gói dưới namespace của mình.
- Tên dành riêng cho người duy trì: `@std`, `@dg`, `@dng`, `@dungeon`, `@dungeon2k`.
- Phiên bản đã đăng không bị sửa hay xoá; gói có vấn đề được đánh dấu `"yanked": true`.

## Đăng gói

1. Trong project, chạy `dg publish @<chủ>/<tên> --url https://…/<tên>-1.2.0.tar.gz`. Lệnh ghi tarball và file index vào `build/publish/`.
2. Tải tarball lên đúng địa chỉ đó (ví dụ GitHub release).
3. Mở pull request thêm file index vào repo này.

Mỗi pull request được `scripts/check.py` kiểm tự động:

- `@<chủ>` là tài khoản mở pull request, hoặc tổ chức mà tài khoản đó là thành viên công khai;
- phiên bản đã đăng không đổi, trừ `yanked`;
- tarball tải được, đúng SHA-256, đúng tên, phiên bản và `[deps]`, không có symlink hay đường dẫn thoát ra ngoài;
- gói phụ thuộc đã có trong registry, và không có tên chỉ khác chữ hoa, chữ thường.

Bộ kiểm không đọc nội dung mã của gói. Người duy trì vẫn là người gộp, và chỉ gộp khi PR đăng gói không đụng file nào ngoài `index/`:
PR sửa `.github/` có thể tắt chính bộ kiểm này.
