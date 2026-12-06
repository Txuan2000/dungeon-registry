# dungeon-registry

Chỉ mục gói của ngôn ngữ [Dungeon](https://github.com/Txuan2000/dungeon-lang) (`dng`). Repo chỉ chứa file JSON tĩnh;
`dng` đọc chúng qua `https://raw.githubusercontent.com/Txuan2000/dungeon-registry/main/`.

## Dùng gói

```toml
# dng.toml
[deps]
"@chu/ten" = "^1.2"     # cũng nhận: "1.2", "~1.2", "=1.2.3", ">=1.2, <2"
```

`dng build` chọn phiên bản thấp nhất thỏa mọi yêu cầu (MVS), kiểm SHA-256 của tarball trước khi giải nén và ghi vào
`dng.lock`. `dng update` nâng lên phiên bản mới nhất thỏa yêu cầu. `dng audit` đối chiếu `dng.lock` với `advisories/`.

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

  Tarball có đúng một thư mục gốc, bên trong là `dng.toml` (`[package] name` = `<tên>`, `version`) và `src/`.
  `deps` chỉ gồm gói registry và phải trùng `[deps]` trong `dng.toml` của tarball.

- `advisories/<chủ>/<tên>.json` — cảnh báo bảo mật (dạng OSV rút gọn):

  ```json
  {"advisories": [
    {"id": "DNG-2026-0001", "summary": "...", "severity": "high",
     "affected": ["<1.2.0"], "fixed": "1.2.0"}
  ]}
  ```

- `advisories/git.json` — cảnh báo cho gói lấy qua git; mỗi mục có thêm `"url"` khớp url tarball trong `dng.lock`.

## Quy tắc

- Namespace = tên tài khoản/tổ chức GitHub: `@<chủ>/<tên>`. Mỗi người chỉ đăng gói dưới namespace của mình.
- Tên dành riêng: `@std`, `@dng`, `@dungeon`.
- Phiên bản đã đăng không bị sửa hay xóa; gói có vấn đề được đánh dấu `"yanked": true`.
- Hiện đăng gói bằng PR thêm/sửa file JSON. `dng publish`, chữ ký Ed25519 và kiểm tự động bằng GitHub Actions sẽ có sau.
