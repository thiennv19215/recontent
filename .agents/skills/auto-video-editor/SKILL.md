---
name: auto-video-editor
description: >-
  Dựng video dọc TikTok, Reels và Shorts từ video nguồn. Chọn hook, viết lời
  theo cảnh, tạo giọng, căn thẻ Thien Review hoặc Thu Review và xuất thành phẩm.
---

# Biên tập video trực tiếp

Áp dụng [quy tắc của repo](../../../AGENTS.md) về phạm vi, thông tin đầu vào và bàn giao. Các mặc định dưới đây dành cho Agent.

## 1. Chọn cảnh và tính thời lượng

- Xem trực tiếp hoặc xem ảnh trích 1 khung hình mỗi giây phủ hết từng nguồn. Đánh dấu mốc thao tác rõ, phản ứng, chi tiết sản phẩm và kết quả. Cắt nhẹ phần rung, mờ, lặp, khoảng lặng hoặc động tác thừa.
- Lấy 2,4 giây đắt giá ở giữa hoặc cuối làm hook, tránh lấy từ giây 0. Loại đoạn đã dùng khỏi phần thân. Chuyển sang góc khác bằng `zoomin` dài 0,6 giây, bắt đầu ở giây 1,8 và kết thúc ở giây 2,4. Khi cộng thời lượng, trừ phần chồng hình một lần.
- Ưu tiên 2–3 nguồn khác cảnh cho video 18–25 giây. Với video bán hàng, nhắm tối thiểu 15 giây khi đủ hình. Một nguồn khoảng 10 giây thì giữ độ dài tự nhiên, thường 10–14 giây hoặc ngắn hơn nếu cần. Rút lời cho vừa cảnh, kể cả ở chế độ review.
- Giữ thứ tự các bước và cảnh trước–sau. Có thể đổi từng cặp khi có từ 4 cảnh độc lập. **Mặc định là có cắt nhanh** ở phần thân theo nhịp `1.2–2.3` giây/cảnh (biến thiên tự nhiên: xen kẽ chuyển cảnh `1.2–1.4` giây với thao tác `1.8–2.3` giây đúng lúc đổi góc/xong thao tác, không cắt đều tăm tắp). Nếu người dùng bảo **không cần cắt** thì giữ nguyên cảnh gốc không cắt nhỏ; nếu chỉ tắt cắt nhanh thì giữ nhịp tự nhiên `2.5–4.5` giây/cảnh. Với góc tĩnh dài (khi đang bật cắt), chia nhịp và xen phóng nhẹ 8%, tối đa 1,22×. Không cắt ngang thao tác, phóng sát mặt hoặc tạo rung.
- Tốc độ mục tiêu cho phần thân có thoại và giọng đọc là 1,3×. Có thể hạ tốc độ hình về 1,04–1,25× để giữ thao tác. Video thường không thoại dùng 1,2×. Đo thời lượng sau chuyển cảnh và chỉnh tốc độ trước khi chốt số từ.

## 2. Viết lời theo hình

Xem nhanh các thành phẩm gần nhất của cùng kênh trong thư mục ngày để đổi góc kể, cách xưng hô, thẻ và câu kết. Với lời tự viết, dùng giọng kể đời thường kiểu Bim Beauty (mở theo góc nhìn người mua tò mò/nghi ngờ đi test thử rồi bất ngờ vì kết quả, dẫn chứng liền mạch `trước khi dùng → thao tác → kết quả rõ rệt`, nói tự nhiên như người thật chia sẻ — cảnh chuyển/cầm sản phẩm lướt `1.2–2.3s`, cảnh thử giữ đủ nhịp thấy kết quả rồi mới cắt) và rà theo [khung chống văn AI](references/khung-viet-tu-nhien.md).

| Phần | Cách viết |
|---|---|
| Hook | Một câu 7–10 từ, đọc vừa 2,4 giây. Chọn một chi tiết gây tò mò, nỗi phiền cụ thể hoặc kết quả bất ngờ có trên hình. Không chào hỏi hay gán xu hướng thiếu căn cứ. |
| Demo | Nối ngay bằng ý mới. Tả thao tác đang diễn ra, tập trung vào 1–2 lợi ích thấy được. Chỉ so sánh khi có cơ sở. |
| Kết quả | Cho thấy điều thay đổi sau thao tác. Đừng bịa trải nghiệm, độ bền hay liệt kê thông số như mô tả trên sàn. |
| CTA | Kết bằng 1 câu hỏi mềm (Soft CTA) gợi đồng cảm/tò mò để kích thích bình luận và xem lại; chỉ thay bằng CTA giỏ hàng khi người dùng yêu cầu chốt giỏ hàng trực tiếp. |

### Cấu trúc kịch bản lời thoại (Form PAS + Soft CTA)
Viết lời thoại khẩu ngữ tự nhiên, nhịp liền mạch (16–22 giây) theo đúng 5 nhịp sau, câu nào nói tới đâu thì khớp đúng cảnh quay tới đó:

1. **Hook tình huống / nỗi đau (0–3s, dưới 3 giây):** Mở đầu bằng 1 câu hỏi hoặc nhận xét đánh trúng bất tiện đời thường (lười, chật, vướng, lạnh, mất thời gian…) khiến người xem thấy mình trong đó.
2. **Giải pháp ngắn (2s):** Chuyển thẳng sang sản phẩm bằng 1 câu ngắn gọn (ví dụ: *"Có ngay [tên ngắn sản phẩm] này là gọn ngay."*).
3. **Demo tính năng cốt lõi (7–10s):** Nêu 2–3 điểm thực tế nhìn thấy được trong clip (chất liệu, kích thước, cơ chế dùng, độ chắc chắn…). Mỗi ý tương ứng đúng 1–2 cảnh cắt nhanh (1.2–2.0s/cảnh).
4. **Ngữ cảnh dùng & lợi ích cảm xúc (2–3s):** Kể ngắn sản phẩm hợp dùng ở đâu (phòng ngủ, bàn làm việc, mang đi làm/du lịch…) và mang lại cảm giác gì (gọn, rảnh tay, yên tâm, đỡ phiền).
5. **Kết câu hỏi mềm / Soft CTA (2–3s):** Kết bằng 1 câu hỏi vui, gợi đồng cảm hoặc tò mò để kích thích bình luận và xem lại; tránh hô thúc ép mua hàng lộ liễu.

**Ràng buộc lời thoại:**
- Giữ quy tắc sạch quảng cáo: lọc giá số, ví von giá, từ chỉ giá ("rẻ", "đắt", "hời", "cành", "xu", "tiết kiệm"), khuyến mãi/freeship, đường dẫn, số điện thoại, mã QR và lời mời liên hệ ngoài sàn.
- Tránh khẳng định tuyệt đối, phóng đại y tế, so sánh nhất và từ sáo rỗng: "siêu phẩm", "chân ái", "nâng tầm", "hỗ trợ", "cá nhân mình thấy", "dùng khá tiện", "các bạn", "bạn nào" (hạn chế "các bác"; có thể vào thẳng cảnh hoặc gọi "mọi người", "chị em", "anh em").
- Dùng tiếng Việt dễ đọc, tránh tiếng Anh và viết tắt; phiên âm số và đơn vị bằng chữ để TTS đọc tự nhiên (ví dụ: "hai mươi oát", "hai cổng", "một trăm phần trăm").
- Nếu người dùng có yêu cầu chốt giỏ hàng trực tiếp thì mới thay nhịp 5 bằng CTA giỏ hàng.

Ước lượng 3,8–4,3 từ/giây sau chỉnh tốc độ. Lấy thời gian thực còn lại sau giọng hook và nhịp thở để tính cả thân lẫn CTA. Ưu tiên câu ngắn, một ý mỗi nhịp, xen câu dài hơn khi nói tự nhiên. Khi dư lời, bỏ câu dẫn, cảm thán và ý trùng trước khi rút phần demo.

- **Review trực diện** khi được yêu cầu. Nhắm 22–30 giây, phần thân 65–85 từ nếu đủ cảnh. Vào thẳng thử nghiệm, nhận xét 1–2 điểm cụ thể, chốt một câu mời bấm giỏ hàng góc trái. Không mở bằng “Chia buồn”.
- **Viết lại nhẹ** khi được yêu cầu. Nghe và bóc thoại gốc, đổi khoảng 20–30% cách diễn đạt, giữ cấu trúc và nhịp.

## 3. Căn hình và thẻ

Dùng `config.json` và nền được chọn trong thư mục mẫu ở `assets/templates/`. Font nằm tại `assets/fonts/`. Lấy bảng xanh làm chuẩn chung cho thẻ sản phẩm của cả hai kênh trên khung 1080×1920. **Dùng cố định 1 thẻ sản phẩm xuyên suốt từ đầu đến hết video** (không tạo và không chuyển sang thẻ CTA riêng); Soft CTA chỉ nằm trong lời thoại voiceover. Giữ thẻ tại x=68–1012, y=1160–1590 (944×430 px chưa tính bóng), chuyển dần sang nền từ y=925 đến y=1160, căn giữa và dàn dòng cân đối. Khi được yêu cầu chỉ hiện hook, làm mờ dần từ giây 1,9 đến 2,4.

- **Thien Review** mặc định dùng `mau_1_xanh/`. Chọn ngẫu nhiên một trong 2 nền `bg_variants` trong `config.json` (`bg_overlay_1_ice_mint_aura.png`, `bg_overlay_5_lavender_sky.png`) cùng bộ màu thẻ tương ứng một lần cho mỗi video. Giữ thẻ chuẩn chung x=68–1012, y=1160–1590, nhãn vàng `THIEN REVIEW` và thanh nhấn góc phải. Tầng 1 ghi tên ngắn sản phẩm IN HOA, đặt 2–4 từ khóa hook trong `{...}` để tô màu nổi bật theo biến thể; sau `||`, tầng 2 bổ sung chi tiết mới.
- **Thu Review** dùng `mau_4_vang_kem/`. Chọn ngẫu nhiên một trong 2 nền `bg_variants` trong `config.json` (`bg_overlay_4_aura_blur.png`, `bg_overlay_9_soft_clouds.png`) cùng bộ màu tương ứng một lần cho mỗi video. Giữ nền đã chọn, thẻ chuẩn chung, nhãn `THU REVIEW` và hai chibi. Đặt nội dung thành một khối 3–4 dòng căn giữa trong thẻ.
- **28 Entertainment** chỉ khi được yêu cầu. Theo `assets/templates/reference_layout_28_entertainment.md`, thay nội dung mẫu bằng nội dung video.
- **Chia đôi** khi được yêu cầu (`split_2`). Hai ô 539×1310, rãnh 2 px `#0B0E14`. Giữ thẻ chuẩn chung y=1160–1590, phần cuối hai ô nằm sau nền. Căn nội dung chính mỗi bên gần y=600. Nếu chỉ có một clip, dùng hai nửa khác nhau, lật ngang nửa phải. Dùng màu `natural_warm`.

Đưa tâm sản phẩm về gần y=600. Với khung cơ sở 1120×1992, cắt 1080×1500 rồi đệm thành 1080×1920. Dịch dọc 20–100 px khi chủ thể ở cao, 160–320 px khi ở giữa, 420–680 px khi ở thấp. Tăng tỷ lệ 1,12–1,22× nếu cần để không hở viền. Với chữ Trung phía dưới thẻ xanh, giữ `cn_sub_y_pct * scale_h - shift_y >= 1220`. Nếu có logo ở mép trên, dịch ít nhất 6% chiều cao đã co giãn. Kiểm tra thực tế để giữ trọn chủ thể và che chữ theo đúng mẫu. Trước khi phủ thẻ, đảo nguồn và **mặc định lật ngang (`hflip`) xen kẽ từng cảnh** (hoặc luân phiên mỗi 4 giây khi giữ nguyên cảnh gốc), nhưng **giữ nguyên chiều** các cảnh cận chữ thương hiệu, bao bì, bàn phím hoặc đồng hồ; cũng giữ nguyên khi người dùng yêu cầu hoặc cảnh phụ thuộc thứ tự thao tác. Cắt sạch chữ thừa trên clip gốc, đẩy chủ thể lên gọn trong vùng sáng `y = 0–925 px`. Để chống trùng lặp hình ảnh ở nửa trên (`y = 0–925 px`): khi có 2–3 video nguồn, **chia đều và xen kẽ cảnh từ các nguồn**, tránh dồn quá 50–60% thời lượng vào 1 nguồn duy nhất; biến thiên nhẹ mức zoom (`1.04×–1.18×`) và góc/tốc độ khác nhau giữa các cảnh liên tiếp để phá bố cục tĩnh; nếu có cảnh thay thế sạch hơn, ưu tiên né các cảnh có vật thể nền hoặc logo/tranh thương hiệu bên thứ ba quá nổi bật.

## 4. Giọng và âm thanh

- **Giọng mặc định cho cả hai kênh** (Thien Review và Thu Review): khóa giọng nữ **`Zephyr`** (`vi-VN`), đọc nhấn nhá tự nhiên, có cảm xúc, chèn `<short pause>` ở các nhịp chuyển ý. Chỉ đổi giọng khi người dùng yêu cầu.
- Cho giọng vào ngay khung đầu, nối thân sau hook 0,15–0,25 giây, không ngắt quá 0,5 giây. Nghe lại để không chồng giọng hoặc mất câu cuối.
- **Xử lý giọng bằng FFmpeg tách 2 bước riêng biệt** (không gộp `silenceremove` và `rubberband` chung một chuỗi `-af` để tránh lỗi `R2Stretcher`):
  1. Bước 1: `silenceremove=start_periods=1:start_duration=0.05:start_threshold=-40dB:stop_periods=-1:stop_duration=0.18:stop_threshold=-38dB`, xuất WAV 48kHz mono.
  2. Bước 2: `atempo=1.32,rubberband=pitch=1.03,volume=1.35,alimiter=limit=0.92:level=disabled`. Riêng video kể chuyện/lãng mạn dùng `atempo=1.28,rubberband=pitch=1.02`.
- Tắt tiếng nguồn toàn bộ. **Nhạc nền mặc định:** luôn trộn thêm 1 bản nhạc nền an toàn trong `assets/music/` ở mức âm lượng **20%** (**22%** cho video lãng mạn/nhẹ nhàng), fade-in `0.4s` và fade-out `0.8s`. Trộn bằng `amix` với `normalize=0`.

## 5. Màu và xuất file

Đặt `fps=30` trước bộ lọc nặng. Dùng một trong hai cấu hình sau rồi thêm `noise=alls=4:allf=t+u`.

**dark_matte** mặc định

```text
eq=contrast=1.08:brightness=-0.03:saturation=0.92:gamma=0.94,
colorbalance=rs=-0.02:gs=-0.02:bs=0.01:rm=-0.02:gm=-0.02:bm=0.01,
drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.05:t=fill,
unsharp=lx=3:ly=3:la=0.50,vignette=PI/12
```

**natural_warm** cho màu sáng tự nhiên khi yêu cầu hoặc khi chia đôi

```text
eq=contrast=1.05:brightness=0.048:saturation=1.13:gamma=1.02,
colorbalance=rs=-0.004:gs=0.006:bs=0.010:rm=0.004:gm=0.006:bm=0.004,
unsharp=lx=3:ly=3:la=0.50,vignette=PI/12
```

- Khóa thời lượng bằng `-t <duration>`. Dùng `format=yuv420p` sau `xfade` và `overlay`.
- **Xuất chất lượng cao nhất** 1080×1920 với `-r 30 -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k -movflags +faststart` (bỏ giới hạn `maxrate 6000k`). Bàn giao trực tiếp file MP4 chất lượng gốc; tuyệt đối không tự nén nhỏ dưới 7 MB để đẩy lên Drive.
- Bỏ metadata và chương bằng `-map_metadata -1 -map_chapters -1 -fflags +bitexact -flags:v +bitexact -flags:a +bitexact`.
- **Kiểm tra QC bắt buộc trước khi bàn giao:** xem thumbnail, lưới 3x3 toàn bộ khung hình (hình đầu, chuyển cảnh, demo, khung cuối) và nghe lại file audio đã trộn, đối chiếu MP3 với MP4 rồi mới bàn giao theo quy tắc repo.
