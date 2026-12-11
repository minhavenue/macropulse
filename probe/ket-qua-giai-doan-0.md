# Kết quả Giai đoạn 0: thử nguồn dữ liệu từ máy của Minh

**Chạy lúc:** 11/12/2026, khoảng 15:30 giờ VN · **Script:** `probe_sources.py`, `probe_sources_2.py`, `probe_crosscheck.py` · **Dữ liệu thô:** `ket-qua-thu-nguon.json`, `ket-qua-thu-nguon-2.json`

## 1. Tổng quan

| Nhóm | Dùng được | Ghi chú |
|---|---|---|
| Mỹ, qua FRED | ⚠️ Cần khóa API | Kiểu tải CSV công khai của FRED **rất chậm hoặc bị ngắt** từ mạng này (1/22 lần thành công, mất 15 giây). API chính thức phản hồi trong 0,6 giây, chỉ thiếu khóa. → Cần Minh đăng ký **khóa FRED miễn phí**. |
| Mỹ, nguồn chính thức thay thế | ✅ 4/4 | Bộ Tài chính Mỹ (lợi suất, lãi suất thực), NY Fed (EFFR, SOFR), BLS (thất nghiệp). Dùng làm **nguồn chính hoặc nguồn đối chiếu** cho FRED. |
| Thị trường, qua Yahoo | ✅ 7/7 | DXY, Brent, vàng, S&P 500, USD/JPY, USD/CNY, cả VN-Index |
| Crypto | ✅ 9/9 | CoinGecko, Binance, OKX, Bybit, Fear & Greed, Farside (trang tải được, còn phải viết phần đọc bảng) |
| Việt Nam | ✅ 9/11 | Tỷ giá VCB (2 endpoint), SJC, VN-Index (VCI, VNDirect), khối ngoại (VNDirect, CafeF), NHNN, Cục Thống kê. TCBS đã ngừng (404). **P/E chưa có nguồn**: endpoint VNDirect trả rỗng. |
| Bất động sản VN | ✅ 8/11 | VNREAL và cổ phiếu BĐS lấy tốt. Báo cáo DKRA, Savills, Batdongsan, HNX trái phiếu tải được. CBRE chặn bot (403). Bộ Xây dựng lỗi chứng chỉ SSL. Link VBMA sai đường dẫn. |

## 2. Đối chiếu số liệu (ngày 10–11/12/2026)

| Chỉ số | Nguồn 1 | Nguồn 2 / tin tức | Đánh giá |
|---|---|---|---|
| VN-Index | 1.660,10 (VNDirect) | 1.660,1 (VCI), 1.660,1 (Yahoo) | ✅ 3 nguồn khớp |
| USD/VND, giá VCB bán ra | 26.270 (API mới) | 26.270 (XML cũ) | ✅ Khớp. Lưu ý: thấp hơn mức 26.530 ngày 3/12, tức tỷ giá đã hạ nhiệt |
| US10Y | 4,93% (Bộ Tài chính, 10/12) | App cũ: 4,96% | ✅ Gần khớp |
| US2Y | 4,78% (Bộ Tài chính) | App cũ: 4,81% | ✅ |
| US30Y | 5,30% (Bộ Tài chính) | — | ✅ Mới bổ sung |
| **Lãi suất thực 10Y** | **2,80%** (lợi suất TIPS, Bộ Tài chính) | App cũ: 2,27% | ⚠️ **App cũ dùng một chỉ số ước tính khác** (mô hình Cleveland Fed, theo tháng). Bản mới sẽ dùng lợi suất TIPS thị trường, cập nhật hằng ngày. |
| Lãi suất Fed | EFFR 3,89%, dải 3,75–4,00% (NY Fed, **ngày 9/12**) | Fed quyết định ngày 9/12, hiệu lực 10/12 → 4,00–4,25% | ✅ Hợp lý. Số của NY Fed trễ 1 ngày. |
| Thất nghiệp Mỹ | 4,0%, tháng 11 (BLS) | Tin tức: 4,0% | ✅ |
| DXY | 105,14 (Yahoo) | Tin tức: khoảng 105 | ✅ |
| Brent | 85,79 USD (Yahoo, 11/12) | App cũ: 89,7. Đầu tháng 12: khoảng 95 | ⚠️ Giá đã giảm. Cần đối chiếu EIA khi có khóa FRED. |
| Vàng thế giới | 3.733,8 USD/oz (Yahoo) | App cũ: 3.783 | ✅ Xác nhận vàng đã giảm sâu so với đầu năm |
| Vàng SJC | 131,3 / 135,3 triệu/lượng (sjc.com.vn) | Quy đổi giá thế giới: 118,2 triệu | ✅ **Chênh lệch khoảng 17,1 triệu/lượng** |
| BTC | 46.693 USD (CoinGecko) | 46.248 (lần thử trước) | ✅ |
| Khối ngoại HOSE, 11/12 | **Bán ròng 734,7 tỷ đồng** (VNDirect) | CafeF: số liệu 10/12, đơn vị chưa rõ | ⚠️ Dùng VNDirect làm nguồn chính. Đơn vị của CafeF cần xác minh trước khi dùng để đối chiếu. |
| VNREAL (chỉ số ngành BĐS) | 3.176,44 (VNDirect) | — | ✅ |
| Fear & Greed crypto | 5 (Sợ hãi cực độ) | — | ✅ |

## 3. Việc còn phải xử lý ở Giai đoạn 1

1. **Khóa FRED:** Minh đăng ký miễn phí. Trong lúc chờ, dùng các nguồn thay thế của Bộ Tài chính Mỹ, NY Fed và BLS.
2. **P/E VN-Index:** tìm endpoint khác (VCI hoặc VNDirect), hoặc tự tính.
3. **Đọc số từ trang web:**
   - NHNN: tỷ giá trung tâm, lãi suất liên ngân hàng.
   - Cục Thống kê: báo cáo tháng.
   - Farside: bảng dòng tiền ETF.
   - Lãi suất vay mua nhà của các ngân hàng.
4. **Bộ Xây dựng (lỗi SSL):** bổ sung chứng chỉ trung gian cho riêng trang này. Không tắt kiểm tra SSL.
5. **VBMA:** tìm đúng đường dẫn báo cáo. **CBRE** chặn bot, nên bỏ và dùng Savills, DKRA, Batdongsan thay thế.
6. **Thử lại toàn bộ từ máy chủ GitHub**, sau khi có kho. Rủi ro chính: các nguồn VN chặn IP nước ngoài, Binance chặn IP Mỹ (đã có OKX và Bybit dự phòng).

## 4. Nguồn đề xuất cho mảng Bất động sản

| Chỉ số | Nguồn | Tần suất | Loại |
|---|---|---|---|
| Chỉ số ngành BĐS VNREAL | VNDirect | Ngày | 🟡 tự động |
| Rổ cổ phiếu BĐS: dân cư (VHM, VIC, NVL, KDH, DXG, NLG, PDR, DIG), khu công nghiệp (KBC, IDC, BCM) | VNDirect | Ngày | 🟡 tự động |
| Lãi suất vay mua nhà (Big 4 và vài ngân hàng tư nhân) | Trang ngân hàng | Tuần | 🟡 đọc web, nhập tay dự phòng |
| Lãi suất liên ngân hàng, tăng trưởng tín dụng chung | NHNN | Ngày/tháng | 🟡 / 🔵 |
| Dư nợ tín dụng BĐS | NHNN (công bố theo quý) | Quý | 🔵 |
| Trái phiếu DN BĐS: phát hành, đáo hạn, chậm trả | HNX (cbonds.hnx.vn), VBMA | Tháng | 🟡 / 🔵 |
| Nguồn cung, tỷ lệ hấp thụ, giá sơ cấp HN/HCM | DKRA, Savills, Batdongsan, Bộ Xây dựng | Quý | 🔵 nhập tay, kèm link báo cáo |
| Chỉ số giá nhà ở và vật liệu xây dựng trong CPI | Cục Thống kê | Tháng | 🟡 / 🔵 |
| FDI vào BĐS và khu công nghiệp | Cục Thống kê / Bộ Tài chính | Tháng | 🔵 |
| Chính sách: Luật Đất đai, bảng giá đất, thuế BĐS, tháo gỡ dự án | Văn bản chính thức | Sự kiện | 🔵 |
| Giải ngân đầu tư công (hạ tầng) | Bộ Tài chính / Cục Thống kê | Tháng | 🔵 |
