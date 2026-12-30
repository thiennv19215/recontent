---
name: auto-video-editor
description: >-
  Dựng video dọc TikTok, Reels và Shorts từ video nguồn. Chọn hook, viết lời
  theo cảnh, tạo giọng, căn thẻ Thien Review hoặc Thu Review và xuất thành phẩm.
---

# Biên tập video trực tiếp

File nguồn duy nhất chứa toàn bộ quy tắc dựng video của repo. Phạm vi repo nằm ở [AGENTS.md](../../../AGENTS.md). Nếu có xung đột, ưu tiên yêu cầu trực tiếp của người dùng.

Xem toàn bộ hình ảnh và **bắt buộc nghe thoại gốc của các video nguồn** (nếu nguồn có tiếng, trích audio ra nghe) trước khi dựng để **lọc ra câu hook đắt giá cùng đúng tên, chất liệu, công dụng và thông tin thực tế của sản phẩm**, tuyệt đối **tránh đoán mò thông tin**. Nếu nguồn có câu hook hay hoặc câu thoại đắt giá thì **có thể giữ/bê nguyên**, nhưng **tránh bê nguyên toàn bộ kịch bản của chỉ 1 video nguồn** (chắt lọc và phối hợp ý từ các nguồn hoặc biến tấu tự nhiên). Tự xử lý khi thiếu mô tả. Chỉ hỏi **Nhập thông tin sản phẩm** hay **Bỏ qua** khi người dùng bật chế độ hỏi. Lấy tên, chất liệu, công dụng và không gian sử dụng từ thông tin người dùng cung cấp và từ thoại/hình ảnh đã nghe xem trong video nguồn. Nếu có kịch bản sẵn, giữ đúng lời và ý đồ, điều chỉnh nhịp dựng theo kịch bản. Đừng thêm một câu mở đầu khác.

## 1. Chọn cảnh và tính thời lượng

- Xem trực tiếp hoặc xem ảnh trích 1 khung hình mỗi giây phủ hết từng nguồn. Đánh dấu mốc thao tác rõ, phản ứng, chi tiết sản phẩm và kết quả. Cắt nhẹ phần rung, mờ, lặp, khoảng lặng hoặc động tác thừa.
- Lấy 2,4 giây đắt giá ở giữa hoặc cuối làm hook, tránh lấy từ giây 0. Loại đoạn đã dùng khỏi phần thân. Chuyển sang góc khác bằng `zoomin` dài 0,6 giây, bắt đầu ở giây 1,8 và kết thúc ở giây 2,4. Khi cộng thời lượng, trừ phần chồng hình một lần.
- Độ dài thống nhất **14–26 giây**: **14–18s** cho món đơn giản ít góc, **19–26s** cho món nhiều tính năng/bối cảnh (ưu tiên 2–3 nguồn khác cảnh). Một nguồn khoảng 10 giây thì giữ độ dài tự nhiên, thường 10–14 giây hoặc ngắn hơn nếu cần. Rút lời cho vừa cảnh, kể cả ở chế độ review.
- Khi có 2–3 video nguồn, ưu tiên xáo thứ tự thời gian trong từng clip và đan xen luân phiên 1–1 giữa các nguồn (`A → B → A → B` hoặc `A → B → C`). **Mặc định là có cắt nhanh** ở phần thân theo nhịp random tự nhiên `1.4–2.2` giây/cảnh (xen kẽ cảnh lướt `1.4–1.7s` với cảnh thao tác rõ `1.8–2.2s` đúng lúc đổi góc/xong thao tác, không cắt đều tăm tắp). Nếu người dùng bảo **không cần cắt** thì giữ nguyên cảnh gốc không cắt nhỏ; nếu chỉ tắt cắt nhanh thì giữ nhịp tự nhiên `2.5–4.5` giây/cảnh. Với góc tĩnh dài (khi đang bật cắt), chia nhịp và xen phóng nhẹ 8%, tối đa 1,22×. Không cắt ngang thao tác, phóng sát mặt hoặc tạo rung.
- **Tạo giọng trước, dựng hình sau (Voice-first):** viết kịch bản → tạo giọng **ElevenLabs TTS** (dùng `ELEVENLABS_API_KEY` trong `.env`) → xử lý FFmpeg 2 bước tách biệt (`silenceremove` rồi mới `atempo` + `rubberband`, xem mục 4) → đo chính xác `voice_dur` → khóa `total_dur = voice_dur + 0.35s` rồi mới chia thời lượng từng cảnh khớp câu thoại, tránh cụt câu cuối hoặc đứng hình cuối.
- Giọng đọc xử lý ở `atempo=1.25`. Tốc độ hình linh hoạt `1.04–1.25×` khi cần khớp nhịp hoặc giữ thao tác. Video thường không thoại dùng 1,2×.

## 2. Viết lời theo hình

Xem nhanh các thành phẩm gần nhất của cùng kênh trong thư mục ngày để đổi góc kể, cách xưng hô, thẻ và câu kết. Với lời tự viết, dùng giọng kể đời thường kiểu Bim Beauty (mở theo góc nhìn người mua tò mò/nghi ngờ đi test thử rồi bất ngờ vì kết quả, dẫn chứng liền mạch `trước khi dùng → thao tác → kết quả rõ rệt`, nói tự nhiên như người thật chia sẻ — cảnh chuyển/cầm sản phẩm lướt `1.4–1.7s`, cảnh thử giữ đủ nhịp thấy kết quả rồi mới cắt) và rà theo [khung chống văn AI](references/khung-viet-tu-nhien.md).

| Phần | Cách viết |
|---|---|
| Hook | Một câu 7–10 từ, đọc vừa 2,4 giây. Ưu tiên nêu một nghịch lý / thói quen vô lý quen thuộc hoặc kết quả bất ngờ có thật trên hình (luân phiên giữa các video) để giữ chân người xem. Không chào hỏi hay gán xu hướng thiếu căn cứ. |
| Demo | Nối ngay bằng ý mới. Tả thao tác đang diễn ra, tập trung vào 1–2 lợi ích thấy được. Chỉ so sánh khi có cơ sở. |
| Kết quả | Cho thấy điều thay đổi sau thao tác. Đừng bịa trải nghiệm, độ bền hay liệt kê thông số như mô tả trên sàn. |
| CTA | Kết bằng 1 câu mời mua hàng nhẹ nhàng, tự nhiên nhắc sản phẩm có sẵn ở giỏ hàng góc trái để mọi người tham khảo/chọn phân loại; tránh hô hào thúc ép kiểu *"bấm ngay"*. |

### Cấu trúc kịch bản lời thoại (Form PAS + CTA mời mua nhẹ nhàng)
Viết lời thoại khẩu ngữ tự nhiên, nhịp liền mạch (**14–26 giây**: 14–18s cho món đơn giản, 19–26s cho món nhiều tính năng/bối cảnh) theo đúng 5 nhịp sau, câu nào nói tới đâu thì khớp đúng cảnh quay tới đó:

1. **Hook nghịch lý / tình huống gây tò mò (0–3s, dưới 3 giây):** Mở đầu bằng 1 câu hỏi hoặc nhận xét chỉ ra điều vô lý quen thuộc (thói quen ngược đời, bất tiện chật/vướng/rối dây…) hoặc kết quả bất ngờ thấy ngay trên hình khiến người xem khựng lại xem tiếp; phần thân và kết phía sau giữ nguyên cấu trúc.
2. **Giải pháp ngắn (2s):** Chuyển thẳng sang sản phẩm bằng 1 câu ngắn gọn (ví dụ: *"Có ngay [tên ngắn sản phẩm] này là gọn ngay."*).
3. **Demo tính năng cốt lõi (7–10s):** Nêu 2–3 điểm thực tế nhìn thấy được trong clip (chất liệu, kích thước, cơ chế dùng, độ chắc chắn…). Mỗi ý tương ứng đúng 1–2 cảnh cắt nhanh (1.4–2.2s/cảnh).
4. **Ngữ cảnh dùng & lợi ích cảm xúc (2–3s):** Kể ngắn sản phẩm hợp dùng ở đâu (phòng ngủ, bàn làm việc, mang đi làm/du lịch…) và mang lại cảm giác gì (gọn, rảnh tay, yên tâm, đỡ phiền).
5. **Kết mời mua nhẹ nhàng / CTA giỏ hàng (2–3s):** Kết bằng 1 câu mời nhẹ nhàng, tự nhiên nhắc sản phẩm có sẵn ở giỏ hàng góc trái cho mọi người tham khảo hoặc chọn mẫu (ví dụ: *"Sản phẩm mình để sẵn ở giỏ hàng góc trái cho mọi người tham khảo nhé."*); luân phiên cách diễn đạt giữa các video và tránh hô *"bấm ngay"* hay thúc ép mua hàng lộ liễu.

**Ràng buộc lời thoại:**
- Giữ quy tắc sạch quảng cáo: lọc giá số, ví von giá, từ chỉ giá ("rẻ", "đắt", "hời", "cành", "xu", "tiết kiệm"), khuyến mãi/freeship, đường dẫn, số điện thoại, mã QR và lời mời liên hệ ngoài sàn.
- Tránh khẳng định tuyệt đối, phóng đại y tế, so sánh nhất và từ sáo rỗng: "siêu phẩm", "chân ái", "nâng tầm", "hỗ trợ", "cá nhân mình thấy", "dùng khá tiện", "các bạn", "bạn nào" (hạn chế "các bác"; có thể vào thẳng cảnh hoặc gọi "mọi người", "chị em", "anh em").
- Dùng tiếng Việt dễ đọc, tránh tiếng Anh và viết tắt; phiên âm số và đơn vị bằng chữ để TTS đọc tự nhiên (ví dụ: "hai mươi oát", "hai cổng", "một trăm phần trăm").
- Mặc định nhịp 5 luôn dùng CTA giỏ hàng dạng mời nhẹ nhàng, trung tính (ví dụ: *"Sản phẩm mình để sẵn ở giỏ hàng góc trái cho mọi người tham khảo nhé."* hoặc *"Mình có gắn sẵn ở giỏ hàng góc trái, mọi người ghé xem thử nhé."*), tránh hô *"bấm ngay"* hay thúc ép mua hàng. Chỉ bỏ nhắc giỏ hàng khi làm video tin tức hoặc người dùng yêu cầu riêng.
- Với `auto_hook_editor.py`, lời tự soạn qua `--commentary` mặc định có CTA. Dùng `--cta-text` để chọn câu riêng, `--no-cta` để giữ nguyên lời hoặc `--content-mode news` cho tin tức. File `--commentary-audio` phải có sẵn phần kết mong muốn.

Ước lượng 3,8–4,3 từ/giây sau chỉnh tốc độ. Lấy thời gian thực còn lại sau giọng hook và nhịp thở để tính cả thân lẫn CTA. Ưu tiên câu ngắn, một ý mỗi nhịp, xen câu dài hơn khi nói tự nhiên. Khi dư lời, bỏ câu dẫn, cảm thán và ý trùng trước khi rút phần demo.

- **Review trực diện** khi được yêu cầu. Nhắm 22–30 giây, phần thân 65–85 từ nếu đủ cảnh. Vào thẳng thử nghiệm, nhận xét 1–2 điểm cụ thể, chốt một câu nhẹ nhàng nhắc sản phẩm có sẵn ở giỏ hàng góc trái để mọi người tham khảo (tránh hô *"bấm ngay"* hoặc thúc ép mua). Không mở bằng “Chia buồn”.
- **Viết lại nhẹ** khi được yêu cầu. Nghe và bóc thoại gốc, đổi khoảng 20–30% cách diễn đạt, giữ cấu trúc và nhịp.
- **Tin tức** chỉ viết thoại dẫn **3–5 giây đầu** nêu sự việc chính ngay đầu, đúng diễn biến và chỉ dùng chi tiết có căn cứ; **phần còn lại giữ nguyên mạch video gốc**, trả về âm thanh gốc của video sau đoạn thoại đầu (chỉ giảm/tắt tiếng nguồn trong lúc đọc 3–5 giây thoại đầu) và **chỉ đổi cảnh/lách nhẹ** (như lật ngang nhẹ hoặc zoom nhẹ `1.04×–1.08×`, giữ nguyên thứ tự sự việc, không xáo trộn cảnh). Không thêm lời bán hàng hoặc nhắc giỏ hàng. Kiểm tra theo mục 6 trước khi xuất.

## 3. Căn hình và thẻ

Dùng `config.json` và nền được chọn trong thư mục mẫu ở `assets/templates/`. Font nằm tại `assets/fonts/`. Lấy bảng xanh làm chuẩn chung cho thẻ sản phẩm của cả hai kênh trên khung 1080×1920. **Dùng cố định 1 thẻ sản phẩm xuyên suốt từ đầu đến hết video** (không tạo và không chuyển sang thẻ CTA riêng), kể cả khi chia đôi, trừ khi người dùng yêu cầu khác; Soft CTA chỉ nằm trong lời thoại voiceover. Giữ thẻ tại x=68–1012, y=1160–1590 (944×430 px chưa tính bóng), vùng sáng nửa trên (`y = 0–925 px`) sạch 100% (`alpha = 0`), dải chuyển mờ tuyến tính **`y = 925 → 1160 px`** (`alpha = round(255 * (y - 925) / (1160 - 925))`) hòa vào màu nền gốc của chính template đó (không dùng dải gắt từ `y = 1050`), đạt kín `alpha = 255` tại `y = 1160 px`, căn giữa và dàn dòng cân đối. Khi được yêu cầu chỉ hiện hook, làm mờ dần từ giây 1,9 đến 2,4. **Khi lớp phủ kênh kết thúc** (sau khi mờ dần ở chế độ chỉ hiện hook hoặc kết thúc đoạn dẫn tin tức 3–5 giây), chuyển sang phủ **`logo_overlay.png`** có sẵn trong thư mục mẫu của kênh (`assets/templates/<kênh>/logo_overlay.png`, khung 1080×1920 trong suốt đặt sẵn nhãn kênh bo góc có nền/viền và bóng đổ ở góc trên bên phải, cách mép phải `48 px`, `y = 120 px`) từ lúc lớp phủ kênh kết thúc cho tới hết video. Nội dung trên thẻ chỉ ghi tên sản phẩm ngắn gọn và công dụng chung (ví dụ: BÀN PHÍM MINI); tuyệt đối không đưa kích thước, thông số đo lường/kỹ thuật (mét, cm, oát, số phím, dung lượng...) hay màu sắc lên thẻ.

- **Thien Review** mặc định dùng `mau_1_xanh/`. Luân phiên 2 nền `bg_variants` trong `config.json` (`bg_overlay_1_ice_mint_aura.png`, `bg_overlay_5_lavender_sky.png`) cùng bộ màu thẻ tương ứng: kiểm tra video gần nhất của cùng kênh trong `output_videos/` và chọn biến thể còn lại, không lặp nền vừa dùng. Giữ thẻ chuẩn chung x=68–1012, y=1160–1590, nhãn vàng `THIEN REVIEW` và thanh nhấn góc phải. Tầng 1 ghi tên ngắn sản phẩm IN HOA, đặt 2–4 từ khóa hook trong `{...}` để tô màu nổi bật theo biến thể; sau `||`, tầng 2 bổ sung chi tiết mới.
- **Thu Review** dùng `mau_4_vang_kem/`. Luân phiên 2 nền `bg_variants` trong `config.json` (`bg_overlay_4_aura_blur.png`, `bg_overlay_9_soft_clouds.png`) cùng bộ màu tương ứng: kiểm tra video gần nhất của cùng kênh trong `output_videos/` và chọn biến thể còn lại, không lặp nền vừa dùng. Giữ nền đã chọn, thẻ chuẩn chung, nhãn `THU REVIEW` và hai chibi. Đặt nội dung thành một khối 3–4 dòng căn giữa trong thẻ.
- **28 Entertainment** chỉ khi được yêu cầu. Theo `assets/templates/reference_layout_28_entertainment.md`, thay nội dung mẫu bằng nội dung video.
- **Chia đôi** khi được yêu cầu (`split_2`). Hai ô 539×1310, rãnh 2 px `#0B0E14`. Giữ thẻ chuẩn chung y=1160–1590, phần cuối hai ô nằm sau nền. Căn nội dung chính mỗi bên gần y=600. Nếu chỉ có một clip, dùng hai nửa khác nhau, lật ngang nửa phải. Dùng màu `natural_warm`.

Đưa tâm sản phẩm về gần y=600. Với khung cơ sở 1120×1992, cắt 1080×1500 rồi đệm thành 1080×1920. Dịch dọc 20–100 px khi chủ thể ở cao, 160–320 px khi ở giữa, 420–680 px khi ở thấp. Tăng tỷ lệ 1,12–1,22× nếu cần để không hở viền. Với chữ Trung phía dưới thẻ xanh, giữ `cn_sub_y_pct * scale_h - shift_y >= 1220`. Nếu có logo ở mép trên, dịch ít nhất 6% chiều cao đã co giãn. Kiểm tra thực tế để giữ trọn chủ thể và che chữ theo đúng mẫu. Trước khi phủ thẻ, đảo nguồn và **mặc định lật ngang (`hflip`) xen kẽ từng cảnh** (kể cả cảnh bàn phím; hoặc luân phiên mỗi 4 giây khi giữ nguyên cảnh gốc). Bất cứ khi nào có 2 cảnh nối tiếp nhau buộc phải lấy từ cùng một video nguồn hoặc có cùng hướng di chuyển/góc máy, cảnh tiếp theo bắt buộc phải đảo chiều lật ngang (`hflip`) ngược lại so với cảnh trước kèm đổi mức zoom (`1.04×–1.18×`) để phá mạch gốc. Chỉ bỏ lật ngang khi người dùng yêu cầu trực tiếp. Cắt sạch chữ thừa trên clip gốc. Để chống trùng lặp hình ảnh ở nửa trên (`y = 0–925 px`): khi có 2–3 video nguồn, **xáo thứ tự thời gian trong từng clip và đan xen luân phiên 1–1 giữa các nguồn** (`A → B → A → B` hoặc `A → B → C`), tránh dồn quá 50–60% thời lượng vào 1 nguồn duy nhất; biến thiên nhẹ mức zoom (`1.04×–1.18×`) và góc/tốc độ khác nhau giữa các cảnh liên tiếp để phá bố cục tĩnh; nếu có cảnh thay thế sạch hơn, ưu tiên né các cảnh có vật thể nền hoặc logo/tranh thương hiệu bên thứ ba quá nổi bật.

**Đẩy sản phẩm lên cao tránh bị che.** Trước khi xuất bản cuối, kiểm tra lưới khung hình toàn bộ các cảnh. Nếu sản phẩm hoặc thao tác chính nằm thấp, chạm dải mờ chuyển nền (`y = 925–1160 px`) hay bị thẻ che, chỉ đẩy/dịch khung sản phẩm lên trên để chủ thể nằm gọn trong vùng sáng phía trên (`y = 0–925 px`), **không cắt nền** hay cắt xén nội dung gốc của video. Không kéo dãn làm méo hình; phần đáy ẩn tự nhiên sau thẻ nền.

## 4. Giọng và âm thanh

- **Giọng mặc định cho cả hai kênh** (Thien Review và Thu Review): dùng **ElevenLabs TTS** (lấy `ELEVENLABS_API_KEY` từ `.env`, model **`eleven_v4`**), khóa giọng nữ **`Jessica - Playful, Bright, Warm`** (`voice_id`: `cgSgspJ2msm6clMCkdW9`) với `voice_settings` mặc định (`stability: 0.38`, `similarity_boost: 0.78`, `style: 0.45`, `use_speaker_boost: true`). **Bắt buộc chèn Audio Tags `[...]` của `eleven_v4`** vào lời thoại gửi TTS để tạo nhấn nhá tự nhiên, linh hoạt theo từng kịch bản: **đoạn mở đầu (hook) phải hào hứng, thu hút người xem** (`[excited]`, `[curious]`, `[surprised]`), **tuyệt đối không mở đầu bằng `[sighs]` (thở dài)**; phần thân/kết chọn thẻ phù hợp ngữ cảnh như `[excited]` / `[surprised]` khi thấy kết quả, `[giggles]` / `[pause]` nhẹ ở câu chốt (dùng tiết chế 2–4 thẻ/video, và loại bỏ thẻ `[...]` khi đếm từ hoặc hiện chữ lên hình) — có thể đổi sang giọng `premade` khác (`Sarah` `EXAVITQu4vr4xnSDxMaL`, `Bella` `hpp4J3VqNfWAUOO0d1Us`, `Laura` `FGY2WhTYpPnrIDTdsKH5`, `Alice` `Xb7hH8MSUJpSbSDYk0k2`) hoặc giọng Việt bản địa khi dùng key Paid và người dùng yêu cầu.
- **Thứ tự Voice-first bắt buộc:** viết kịch bản → tạo giọng **ElevenLabs TTS** → xử lý FFmpeg 2 bước tách biệt dưới đây → đo chính xác `voice_dur` → khóa `total_dur = voice_dur + 0.35s` rồi mới chia thời lượng từng cảnh khớp câu thoại (xem mục 1), tránh cụt câu cuối hoặc đứng hình cuối.
- Cho giọng vào ngay khung đầu, nối thân sau hook 0,15–0,25 giây, không ngắt quá 0,5 giây. Nghe lại để không chồng giọng hoặc mất câu cuối.
- **Xử lý giọng bằng FFmpeg tách 2 bước riêng biệt** (không gộp `silenceremove` và `rubberband` chung một chuỗi `-af` để tránh lỗi `R2Stretcher`):
  1. Bước 1: `silenceremove=start_periods=1:start_duration=0.05:start_threshold=-40dB:stop_periods=-1:stop_duration=0.18:stop_threshold=-38dB`, xuất WAV 48kHz mono.
  2. Bước 2: `atempo=1.25,rubberband=pitch=1.03,volume=1.35,alimiter=limit=0.92:level=disabled`. Riêng video kể chuyện/lãng mạn dùng `atempo=1.25,rubberband=pitch=1.02`.
- Tắt tiếng nguồn toàn bộ đối với video bán hàng/review (riêng chế độ **Tin tức** chỉ giảm/tắt tiếng nguồn trong 3–5 giây thoại đầu rồi trả về tiếng gốc của video). **Nhạc nền mặc định:** luôn trộn thêm 1 bản nhạc nền an toàn trong `assets/music/` ở mức âm lượng **5%** (`volume=0.05`), fade-in `0.4s` và fade-out `0.8s`. Luân phiên nhạc: kiểm tra video gần nhất của cùng kênh trong `output_videos/` và không lặp lại bản nhạc vừa dùng. Trộn bằng `amix` với `normalize=0`.

## 5. Màu và xuất file

Đặt `fps=30` trước bộ lọc nặng. Dùng một trong hai cấu hình sau rồi thêm `noise=alls=4:allf=t+u`.

**natural_warm** mặc định (màu sáng tươi tự nhiên cho kiểu thương mại và khi chia đôi, vẫn giữ lớp phủ `drawbox`)

```text
eq=contrast=1.05:brightness=0.048:saturation=1.13:gamma=1.02,
colorbalance=rs=-0.004:gs=0.006:bs=0.010:rm=0.004:gm=0.006:bm=0.004,
drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.05:t=fill,
unsharp=lx=3:ly=3:la=0.50,vignette=PI/12
```

**dark_matte** khi yêu cầu

```text
eq=contrast=1.08:brightness=-0.03:saturation=0.92:gamma=0.94,
colorbalance=rs=-0.02:gs=-0.02:bs=0.01:rm=-0.02:gm=-0.02:bm=0.01,
drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.05:t=fill,
unsharp=lx=3:ly=3:la=0.50,vignette=PI/12
```

- Khóa thời lượng bằng `-t <duration>`. Dùng `format=yuv420p` sau `xfade` và `overlay`.
- **Xuất chất lượng cao nhất** 1080×1920 với `-r 30 -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k -movflags +faststart` (bỏ giới hạn `maxrate 6000k`). Bàn giao trực tiếp file MP4 chất lượng gốc; tuyệt đối không tự nén nhỏ dưới 7 MB để đẩy lên Drive.
- Bỏ metadata và chương bằng `-map_metadata -1 -map_chapters -1 -fflags +bitexact -flags:v +bitexact -flags:a +bitexact`.
- **Kiểm tra QC bắt buộc trước khi bàn giao:** xem thumbnail, lưới 3x3 toàn bộ khung hình (hình đầu, chuyển cảnh, demo, khung cuối) và nghe lại file audio đã trộn, đối chiếu MP3 với MP4 rồi mới bàn giao theo mục 7.

## 6. Kiểm tra tin tức trước khi xuất cho TikTok

Áp dụng riêng cho tin tức và bình luận sự việc, kể cả khi chỉ đọc 2,4 giây đầu rồi trả về tiếng gốc. Đây là quy tắc biên tập nội bộ để giảm rủi ro vi phạm.

- **Tách tin tức khỏi bán hàng.** Tin thuần túy không gắn sản phẩm, giỏ hàng, mã giảm giá hay CTA. Không dùng tai nạn hoặc bi kịch làm đoạn dẫn bán hàng trên TikTok Shop.
- **Kiểm chứng lời và chữ.** Chỉ mô tả điều thấy rõ hoặc có nguồn đáng tin cậy. Không tự suy đoán nguyên nhân, lỗi, danh tính, thương vong, địa điểm hay thời gian. Không đảo cảnh làm sai diễn biến. Có thể bình luận ngắn, không miệt thị, kích động truy tìm hoặc công kích người trong clip. Ví dụ, dùng “Xe máy băng ngang ngay trước đầu ô tô” thay cho “Đi ẩu gây tai nạn”.
- **Chọn hình an toàn.** Với tai nạn, bạo lực hoặc hành vi nguy hiểm, ưu tiên cảnh toàn và diễn biến trước sự cố. Cắt bỏ cảnh va chạm gây sốc, máu, vết thương, thi thể hoặc người đang đau đớn. Không phóng to, quay chậm, lặp lại hay thêm hiệu ứng để nhấn mạnh cảnh nguy hiểm. Không cổ vũ bắt chước.
- **Bảo vệ người trong clip.** Che thông tin riêng tư và các dấu hiệu nhận diện không cần thiết như mặt nạn nhân, trẻ em, biển số, địa chỉ và số điện thoại. Kiểm tra cả lời nói có thể làm lộ thông tin này.
- **Rà toàn bộ bản xuất.** Xem lại ảnh bìa ở giây 1,8, thẻ, phụ đề, hình và âm thanh đến cuối, nhất là đoạn sau khi ẩn bảng. Cắt hoặc tắt tiếng chửi bới, đe dọa và âm thanh gây sốc. Nếu dùng hình hoặc giọng AI chân thực, nhắc người đăng gắn nhãn AI khi thuộc diện bắt buộc. Không giả lời nhân chứng hoặc dựng giả sự kiện.
- **Nếu còn rủi ro**, thay cảnh, sửa lời hoặc bỏ phần chưa kiểm chứng rồi kiểm tra lại. Nếu không thể giữ đúng sự việc bằng phần an toàn, giữ nguồn và báo rõ đoạn cần xử lý trước khi đăng. Không coi làm mờ hoặc thêm cảnh báo là đủ để đăng cảnh gây sốc.

Khi cần đối chiếu, xem [Tiêu chuẩn Cộng đồng TikTok](https://www.tiktok.com/community-guidelines/vi/) và, với nội dung thương mại, [Chính sách nội dung TikTok Shop Việt Nam](https://seller-vn.tiktok.com/university/essay?knowledge_id=10008396) cùng [hướng dẫn về nội dung gây sốc](https://seller-vn.tiktok.com/university/essay?knowledge_id=10011540).

## 7. Bàn giao và dọn dẹp

Lưu trong `output_videos/<YYYY-MM-DD>/<tên_video>/` theo ngày làm việc.

| Tệp | Nội dung |
|---|---|
| `<tên_video>.mp4` | Video dọc hoàn chỉnh |
| `<tên_video>_audio.mp3` | Âm thanh thành phẩm đồng bộ với video |
| `thumbnail.jpg` | Ảnh bìa 9:16 trích tại giây 1,8 |

Khi được yêu cầu gửi lên Drive, dùng công cụ Drive trực tiếp và gửi video MP4 (chỉ gửi kèm MP3 khi được yêu cầu). Sau khi kiểm tra đủ thành phẩm và hoàn tất việc gửi nếu có, tự động xóa đúng video nguồn đã xử lý trong `input_videos/` và tệp tạm của lượt dựng. Giữ nguồn nếu tác vụ chưa hoàn tất. Khi dọn dẹp bộ nhớ, chỉ giữ các file video người dùng tải lên tối đa 24 giờ.
