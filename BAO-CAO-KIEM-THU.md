# Báo cáo kiểm thử MacroPulse (D-042) – 11/12/2026

**Kết luận:** 8/9 tiêu chí của PRD đạt trên máy.

- Tiêu chí 9 (tự chạy trên GitHub) đã có workflow nhưng chưa chạy thật, vì cần kho GitHub của Minh.
- Test tự động: **37/37 đạt** (`python -I tests/run_tests.py`).

## 1. Tiêu chí nghiệm thu

| # | Tiêu chí | Kết quả | Bằng chứng |
|---|---|---|---|
| 1 | `data/latest.json` có value, asOf, source, url, status cho mỗi chỉ số | ĐẠT | 98 chỉ số; chạy đủ 4–18 giây, 46–69 lần gọi mạng |
| 2 | Đối chiếu số ngày 11/12 | ĐẠT (xem ghi chú) | Bảng mục 2 |
| 3 | Nguồn hỏng: vẫn chạy xong, dùng dự phòng hoặc báo `error` | ĐẠT | Test `Pipeline` (dự phòng; mọi nguồn hỏng; bộ đọc bị lỗi). Chạy thật: 10 chỉ số FRED thiếu khóa đều báo `error`, phần còn lại vẫn chạy, đầu trang hiện "61/71 nguồn OK" |
| 4 | Số ngoài ngưỡng/nhảy bất thường → `suspect`, không dùng | ĐẠT | Test `Quality`, test `Pipeline` (điểm nghi sai không vào lịch sử), test `Engine.test_unusable_status_ignored` (cảnh báo không dùng số `suspect`) |
| 5 | Số quá hạn → `stale` | ĐẠT | Test `Quality` (ngày > 5, tháng > 50 ngày) |
| 6 | Nhập tay thiếu link/ngày bị loại | ĐẠT | Test `Manual` |
| 7 | Đổi Fed 2%, DXY 96, BTC 95k, Brent 65 → điểm và câu đổi; có số căn cứ | ĐẠT | Test `Engine.test_prd_inputs_change_conclusions` và chạy trên số thật: chỉ số tổng hợp 53,7 → 64,8; Chính sách tiền tệ "Thắt chặt" → "Nới lỏng"; crypto chuyển sang "vĩ mô và thị trường cùng thuận"; kịch bản tích cực 16% → 30% |
| 8 | Giao diện không còn số gõ cứng; có ⓘ, chấm độ mới, giờ cập nhật | ĐẠT | Dò `index.html` không còn số liệu cố định nào. Thử trên trình duyệt: ⓘ hiện nguồn, ngày số liệu, giờ lấy, link; chấm xanh/xanh dương/vàng/đỏ; đầu trang "Cập nhật lúc 16:53 11/12/2026 · 61/71 nguồn OK" |
| 9 | Tự chạy 07:30 và 15:30; nút "Cập nhật ngay" | CHỜ | `.github/workflows/update.yml` (cron 00:30 và 08:30 UTC, có nút chạy tay). Chạy thử thật khi có kho GitHub |

## 2. Đối chiếu số với nguồn (11/12/2026)

| Chỉ số | App | Nguồn đối chiếu | Kết quả |
|---|---|---|---|
| VN-Index | 1.660,1 | VNDirect = Vietcap | Khớp |
| Tỷ giá trung tâm | 25.689 | Trang NHNN | Khớp |
| VCB bán | 26.250 | Trang VCB lúc chạy | Khớp. PRD ghi 26.270 là số tại thời điểm khác trong ngày |
| SJC bán | 135,3 tr/lượng | Trang SJC | Khớp |
| US10Y (10/12) | 4,93% | U.S. Treasury | Khớp |
| CPI VN tháng 11 so cùng kỳ | 3,14% | Báo cáo Cục Thống kê | Khớp |
| BTC | 46.793 | CoinGecko và Yahoo | Lệch 0,05%, trong ngưỡng 2% |
| Dòng tiền ETF BTC 20 phiên | -4.933 tr USD | Farside (cộng tay 20 dòng) | Khớp |

## 3. Kịch bản cực đoan

Đặt US10Y 5,6%, Brent 120, VIX 40, USD/VND 27.000, funding 0,08%. Kết quả:

- Chỉ số tổng hợp giảm từ 53,8 xuống 40,6 ("Bất lợi").
- Bật 4 cảnh báo nguy hiểm: tỷ giá sát trần, US10Y, sốc dầu, VIX hoảng loạn.
- Kịch bản tiêu cực dẫn đầu, sau khi thêm 3 tín hiệu cực đoan vào `rules.json`. Lần thử đầu, kịch bản cơ sở vẫn nhỉnh hơn (47% so với 46%) nên đã sửa quy tắc.
- Tỷ trọng tiền mặt tăng: khẩu vị Cân bằng từ 49% lên 53%, Thận trọng từ 60% lên 64%.
- Có test riêng: `Engine.test_extreme_stress_turns_bearish`.

Cảnh báo "Đòn bẩy crypto quá nóng" chưa đánh giá được. Nó cần thêm 7 ngày lịch sử open interest; số này tích lũy dần qua mỗi lần chạy.

## 4. Giao diện (thử trên trình duyệt)

- **Chế độ sáng và tối:** đúng ở cả 5 tab. Đã chuyển sang `dark:` của Tailwind, sửa lỗi bản cũ có thẻ không đổi màu.
- **Khổ điện thoại 375px:** thẻ xếp 1 cột. Đầu trang không dính trên điện thoại để không che nội dung.
- **Chèn mã độc vào ghi chú:** đã thử `<img onerror>` và link `javascript:`. Cả hai đều bị vô hiệu: mọi chữ đều được thoát ký tự, và link chỉ nhận `http(s)`.
- **Định dạng số Việt Nam:** 26.250; 4,93; -14.212 tỷ đồng.
- **Nhập số tay:** form tạo đúng đoạn JSON kèm nguồn, link và ngày, rồi mở `data/manual.json` trên GitHub để dán.
- **Lỗi đã sửa trong lúc thử:**
  - tab đang chọn mất chữ khi rê chuột;
  - đổi tab mà không cuộn lên đầu trang.

## 5. Hạn chế còn lại

1. **10 chỉ số Mỹ cần khóa FRED** (D-042-F). Nhóm này gồm PCE, M2, chênh lệch HY, bảng cân đối Fed, RRP, TGA và GDP Mỹ, cùng lịch CPI và NFP Mỹ trong lịch sự kiện (trang BLS chặn truy cập tự động).
2. **15 chỉ số chỉ nhập tay được**, chưa có số:
   - lãi suất liên ngân hàng, lãi suất huy động 12 tháng;
   - tín dụng, dự trữ ngoại hối, GDP quý;
   - lãi suất vay mua nhà, tín dụng BĐS;
   - cung, hấp thụ và giá căn hộ.

   Thiếu nhóm này nên phần BĐS đang báo "chưa đủ dữ liệu".
3. **P/E thị trường VN** chưa có nguồn miễn phí ổn định.
4. **Nguồn Việt Nam có thể chặn máy chủ GitHub ở nước ngoài.** Phải xác nhận ở lần chạy đầu. Nếu bị chặn, các chỉ số đó báo `error` và hiện số gần nhất. Phương án dự phòng là chạy `collect.py` trên máy rồi đẩy lên.
5. **Lịch Cục Thống kê** là ước tính theo lệ công bố ngày 6 hằng tháng, đã ghi rõ trên giao diện.
6. **Thẻ "Pháp lý crypto"** chưa làm: không có số đo định lượng miễn phí. Có thể ghi sự kiện tay vào `data/events_manual.json`.
