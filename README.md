# MacroPulse VN & Global

Bảng theo dõi vĩ mô cá nhân cho 4 nhóm tài sản: chứng khoán Việt Nam, chứng khoán quốc tế, crypto và bất động sản Việt Nam.

- Số liệu lấy tự động từ nguồn công khai, mỗi con số có nguồn, ngày số liệu và trạng thái.
- Nhận định, cảnh báo, kịch bản và phân bổ tham khảo sinh theo quy tắc cố định (`config/rules.json`), không dùng AI.
- Chạy miễn phí trên GitHub Actions lúc 07:30 (mọi ngày) và 15:30 (thứ 2–6) giờ Việt Nam. Trang web nằm trên GitHub Pages.

> Không phải tư vấn đầu tư. Chỉ dùng để tham khảo.

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| `index.html` | Giao diện (giữ thiết kế bản gốc), đọc số từ `data/*.json` |
| `collector/collect.py` | Lấy số, kiểm tra chất lượng, lưu lịch sử, rồi gọi phân tích và lịch sự kiện |
| `collector/analyze.py` | Chấm điểm, nhận định, cảnh báo, kịch bản, phân bổ → `data/analysis.json` |
| `collector/events.py` | Lịch Fed, BOJ, BEA, FRED, Cục Thống kê → `data/events.json` |
| `config/indicators.json` | Danh mục chỉ số, nguồn chính và nguồn dự phòng |
| `config/rules.json` | Toàn bộ quy tắc và ngưỡng (sửa ở đây, không cần sửa mã) |
| `data/manual.json` | Số nhập tay; bắt buộc có giá trị, ngày, tên nguồn, link |
| `data/events_manual.json` | (tùy chọn) Sự kiện nhập tay: `{"events": [{"date", "title", "source", "url", "impact", "region"}]}` |
| `data/history/*.csv` | Lịch sử từng chỉ số (giữ 3 năm) |
| `.github/workflows/update.yml` | Lịch chạy tự động và triển khai GitHub Pages |
| `tests/run_tests.py` | Test không cần mạng |

## Cài đặt lần đầu trên GitHub (chủ kho tự làm)

1. Tạo kho **công khai** tên `macropulse` trên github.com, rồi đẩy thư mục này lên nhánh `main`.
2. **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `FRED_API_KEY`
   - Value: khóa miễn phí lấy tại https://fredaccount.stlouisfed.org/apikeys
   - Không có khóa thì app vẫn chạy, nhưng thiếu khoảng 10 chỉ số Mỹ: PCE, M2, chênh lệch HY…
3. **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. **Settings → Actions → General → Workflow permissions: Read and write permissions**.
5. Vào tab **Actions → Cập nhật số liệu → Run workflow** để chạy lần đầu. Khoảng 2–4 phút sau, trang có ở `https://<tên-tài-khoản>.github.io/macropulse/`.

Nút **Cập nhật ngay** trong app mở trang Run workflow. Nếu muốn bấm là chạy luôn:

1. Tạo mã fine-grained, chỉ cấp cho kho này, quyền **Actions: Read and write**.
2. Dán mã vào mục "Cài đặt nút Cập nhật ngay" trong hộp "Nhập số liệu tay".
3. Mã chỉ lưu trong trình duyệt của bạn.

## Chạy trên máy

```
python -I collector/collect.py          # lấy số + phân tích + lịch
python -I collector/analyze.py --set fed_upper=2,dxy=96 --out _tam/thu.json   # thử giả định
python -I tests/run_tests.py
python -I -m http.server 8765           # rồi mở http://localhost:8765
```

Khóa FRED trên máy đặt ở `.secrets/fred_key.txt`. Thư mục này không bao giờ được đẩy lên kho.
