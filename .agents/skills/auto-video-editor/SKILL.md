---
name: auto-video-editor
description: >-
  Biên tập video ngắn TikTok/Reels/Shorts chuẩn cấu trúc Hook 3s Vàng Bán Content (Lớp phủ Mẫu 1 Xanh Bản Đồ full suốt video, thẻ trắng 2 tầng căn giữa kiểu Bim Beauty, Giọng ngọc huyền v1 (VieNeu v3 Turbo, ref-b.wav) - không bắt buộc CapCut TTS, Tắt toàn bộ tiếng gốc, KHÔNG nhạc nền mặc định, Video sạch 100% full 1080), lách thuật toán Content ID & AI (lọc màu tối lì dark_matte, pitch shift +4.5%, film grain, 30 FPS, yuv420p, file nhẹ ~10MB), xuất bản theo Ngày/Video kèm file audio và tự động dọn dẹp file nguồn.
---

# Auto Video Editor (Chuẩn Bán Content Hook 3s Vàng & Lách Thuật Toán)

> [!IMPORTANT]
> **Quy chuẩn Workspace & Tách biệt Agent / Script:** Skill này chỉ lưu và sử dụng trong repo hiện tại (`editbancontent`), tuyệt đối không lưu ra bộ nhớ chung (`~/.gemini/config/`). Khi Agent xử lý trực tiếp theo yêu cầu người dùng, **Agent KHÔNG dùng script** — không chạy `auto_hook_editor.py`, `create_hook_overlay.py`, `tts_service.py` hay bất kỳ script nào khác. Agent tự thực hiện trực tiếp theo quy trình chuẩn bên dưới, các lệnh script trong skill này chỉ là tham khảo / chạy tay. Agent cũng **bỏ qua hoàn toàn thư mục `bot/`** (chỉ dùng cho script Telegram/VPS chạy nền). Nếu có khác biệt, `AGENTS.md` là chuẩn cao nhất.

---

## 📁 Cấu trúc Thư mục & Tài nguyên

- **Thư mục Nguồn:** `input_videos/` (Bỏ video cần biên tập vào đây)
- **Thư mục Đích:** `output_videos/<YYYY-MM-DD>/<tên_video>/`
  - `<tên_video>.mp4`: Video thành phẩm hoàn thiện đầy đủ kỹ thuật lách thuật toán (dung lượng chuẩn nhẹ ~10 - 15MB).
  - `<tên_video>_audio.mp3`: File âm thanh thành phẩm (giọng đọc, khớp nhịp video) xuất kèm để dùng riêng / tải lên Drive.
  - `thumbnail.jpg`: Ảnh bìa 9:16 sắc nét trích từ giây 1.8s.
- **Tài nguyên Template:**
  - **Mẫu 1 Mặc Định (Màu Xanh Bản Đồ):** `assets/templates/mau_1_xanh/` (`reference_layout.jpg`, `bg_overlay.png`, `blank_card.png`, `config.json`)
  - **Script Dựng Lớp Phủ (chỉ chạy tay):** `create_hook_overlay.py` (`--template mau_1_xanh`)
  - **Nhạc nền Lo-fi (chỉ dùng khi người dùng yêu cầu riêng):** `assets/music/lofi_chill.mp3`
  - **Font Chữ:**
    - Thẻ trắng mặc định: `assets/fonts/BeVietnamPro-Bold.ttf`
    - Layout banner phụ: `assets/fonts/Anton-Regular.ttf`
  - **Giọng đọc:** Agent dùng giọng **ngọc huyền v1** (VieNeu v3 Turbo, ref `cloned-voices/voicenote-20261203/ref-b.wav` 4,78s; chạy với `HF_HUB_DISABLE_XET=1`). Không bắt buộc CapCut, không chạy script TTS. Chỉ dùng CapCut TTS (`--voice the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut.

---

## ⚡ Quy chuẩn Biên tập Bắt buộc (The Core Formula)

### 1. Cấu trúc Hook 3 Giây Vàng (0.0s – 3.2s)
- **Trích đoạn Hook Highlight lên đầu (0.0s – 3.2s):**
  - **Agent BẮT BUỘC xem video trước** (trích contact sheet `1fps` hoặc xem trực tiếp) để chọn **giây cao trào ở giữa hoặc cuối video** làm điểm bắt đầu Hook. **KHÔNG lấy từ giây `0.0`** để tránh trùng dấu vân tay frame mở đầu video gốc.
- **Lớp Phủ Chuẩn Mặc Định — Mẫu 1 Màu Xanh (`assets/templates/mau_1_xanh/`, mặc định: Full suốt video):**
  - **Nền:** `assets/templates/mau_1_xanh/bg_overlay.png` (nửa trên `0..1160px` trong suốt, chuyển mờ gradient từ `Y = 1160..1380` sang nền xanh bản đồ).
  - **Thẻ trắng bo góc (CỐ ĐỊNH 100% vị trí & kích thước):** Đặt cố định tại `Y = 1310..1690` (`card_height = 380px`, rộng `x = 68..1012` = `944px`, khớp `blank_card.png`, phần video phía trên thoáng rộng ~`68%`), nền trắng, viền đen mảnh `4px`, bóng đổ 3D lệch góc dưới phải màu xanh ngọc `#0CA866` (đáy bóng `1708` không đè caption TikTok), thanh nhấn nhỏ góc trên phải. **Không co giãn hay dịch chuyển bảng theo độ dài chữ** — chữ tự dàn dòng cân bằng, tự thu nhẹ cỡ chữ nếu dài và luôn căn giữa dọc + ngang bên trong bảng.
  - **Tự căn khung hình thông minh (AI Smart Reframe) & Che Chữ Trung:** Không khóa cứng dịch `160px` — Agent nhìn contact sheet 1fps ước lượng vị trí dọc sản phẩm (`subject_y_pct` `0.25–0.85`) để đưa tâm sản phẩm về quanh `Y = 640px` phía trên thẻ trắng `Y = 1310`: chủ thể **cao/có mặt sát trên** dịch ít `20–100px`; ở **giữa** dịch `160–320px`; ở **thấp gần đáy** dịch mạnh `420–680px` + **zoom nhẹ `1.12–1.22x`** (`scale=round(1120*z):round(1991*z),crop=1080:1500:...,pad=1080:1920:0:0`) để sản phẩm lộ trọn trên thẻ không hở viền đen. **Nếu video có chữ Trung ở nửa dưới (`cn_sub_y_pct ≈ 0.75–0.86`):** luôn giữ `cn_sub_y_pct * scale_h - shift_y >= 1340` (cần thiết thì zoom nhẹ `1.12–1.22x`) để chữ Trung nằm **khuất 100% sau thẻ trắng**; nếu có logo mép trên (`0..6%`) thì giữ `shift_y >= round(0.06 * scale_h)` để cắt sạch.
  - **Chữ trên thẻ — 2 tầng căn giữa tự nhiên, đa dạng sắc thái (ngăn bằng `||`):**
    - **Tầng 1:** Tiêu đề IN HOA 5–9 từ (`50px`, 1–2 dòng), ưu tiên đặt `{...}` quanh 2–4 từ đinh để tô xanh `#06804C` trên chữ đen tạo tương phản.
    - **Tầng 2:** Văn nói ngắn 12–20 từ (`34px`, 2–3 dòng, chữ đen `#111111`), cách tầng 1 `22px`, **so sánh cách cũ với sản phẩm mới, giải thích điều bất ngờ hoặc nêu rõ lợi ích** chứ không lặp lại ý Tầng 1 như tờ rơi thông số.
    - **Luân phiên 4 sắc thái thẻ** (*cảnh báo/so sánh cũ–mới*, *tò mò quay xe*, *soi chi tiết đinh*, *đánh đúng nỗi phiền của tệp khách*) — không ép khuôn chữ cứng nhắc, **bắt buộc chia dòng cân bằng độ rộng** cho cả 2 tầng không để rớt 1–2 từ cụt xuống dòng cuối. Không ghi giá, không từ cấm.
    - Ví dụ đa dạng:
      - `THỚT GỖ ẨM LÂU DỄ {NẤM MỐC LẮM} || Thớt nhựa kháng khuẩn ít thấm nước, rửa xong dựng lên là khô ráo gọn gàng`
      - `NHÌN MỎNG MÀ {CHỊU LỰC KHỎE GHÊ} || Tưởng kéo nhẹ là rách ai dè chụp vừa cả tô lớn lẫn đĩa sành`
  - **Thời lượng hiển thị:** Mặc định **Full suốt video**, không fade out. Chỉ khi người dùng yêu cầu kiểu tin tức mới hiện **3.2s đầu** (fade out 0.5s từ mốc 2.7s – 3.2s).
- **Giọng đọc ngọc huyền v1 (mặc định, KHÔNG bắt buộc CapCut):**
  - Agent dùng giọng **ngọc huyền v1** cho mọi video (VieNeu-TTS v3 Turbo, ref `~/workspace/vieneu-tts/cloned-voices/voicenote-20261203/ref-b.wav` 4,78s, 48kHz; ở v3 Turbo `infer()` không dùng `ref_text`, chỉ `ref_audio` quyết định giọng; chạy với `HF_HUB_DISABLE_XET=1`). Đây KHÔNG phải preset Ngọc Huyền OmniVoice cũ (đã xóa cùng VoiceStudio).
  - **Âm lượng chuẩn TikTok:** Giọng `volume=1.35`, trộn bằng `amix ... :normalize=0` (không để `amix` tự chia nhỏ âm lượng) rồi chặn rè bằng `alimiter=limit=0.92:level=disabled` — giọng to, rõ trên loa điện thoại mà không bị vỡ tiếng.
  - Chỉ dùng CapCut TTS (`the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut, hoặc khi Agent không tự tạo được giọng.
  - **Viết thoại 100% thuần Việt chuẩn TTS:** Không dùng từ tiếng Anh (`combo, review, form, size, video, clip, sale, ship, ok...`) hay viết tắt (`ko, đc, mn, sp`); thay bằng từ tiếng Việt tự nhiên hoặc phiên âm.
- **Âm thanh sạch:**
  - Suốt video **TẮT 100% ÂM THANH GỐC (`volume=0.0`)**, chỉ còn giọng đọc.
  - **KHÔNG chèn nhạc nền mặc định** — để người dùng tự thêm nhạc trend sau khi đăng (chỉ bật Lo-fi 12% khi người dùng yêu cầu riêng).

---

### 2. Phần Video Chính Sau 3.2s
- **Chuyển cảnh tại mốc 3.2s:** Bắt buộc `zoomin` (`0.50s–0.80s`), cảnh ngay sau 3.2s phải là góc/cảnh khác cảnh Hook (hoặc `hflip`).
- **Nhịp cắt nhanh giữ mắt `1.2s–2.0s/cảnh`:** Đổi góc/cảnh liên tục theo đúng thao tác, không cắt ngang động tác đang dở. Chỉ dùng **3 kiểu chuyển cảnh sạch**: cắt thẳng (`Hard Cut` `0s`), mờ chéo nhanh (`dissolve` / `fade` `0.25s–0.30s`), `zoomin` nhanh (`0.35s`) ở cú chuyển ý lớn. Không dùng hiệu ứng trượt/lật rườm rà, không lặp cùng một hiệu ứng liên tiếp.
- **Không lặp cảnh cũ:** Giữ đúng độ dài tự nhiên của clip nguồn. Clip ngắn ~10s thì để `10–14s`, **không kéo dài bằng cách lặp lại cảnh** (tránh TikTok quét nội dung lặp / không nguyên bản). Có 2–3 video khác cảnh thì ghép thành `18–25s` toàn cảnh mới.
- **Đồng bộ tốc độ:** Video bán hàng / có thoại chạy **1.3x** và giọng cũng **1.3x** (`atempo=1.3`) để lời bình khớp cảnh. Video thường không thoại dùng **1.2x**.
- **Lật góc (`--flip-mode`):** `off` (giữ nguyên), `hflip` (lật ngang toàn bộ), hoặc `split_flip` (lật trái ↔ phải luân phiên mỗi 4s).
- **Khung hình chuẩn:** Giữ góc nhìn rộng tự nhiên, **KHÔNG zoom cận mặt** quá đà.
- **Phân tích bán hàng + Khung TikTok Shop 6 nhịp (theo 3 video mẫu):** Trước khi viết, xác định *món đồ là gì, ai cần nhất, nỗi phiền nó giải quyết, 1–3 điểm bán chứng minh được bằng hình (kèm mốc giây), 1 chi tiết tạo tin tưởng*. Lời thoại kể tự nhiên nối liền một hơi theo 6 nhịp: *(1) Hook cảnh báo + gọi đúng tệp & bác bỏ cách cũ* → *(2) Xoáy nỗi đau 1 câu cụ thể* → *(3) Giới thiệu "em này / ẻm"* → *(4) Demo 2–3 lợi ích + so sánh cũ–mới đúng hình* → *(5) Cách dùng đơn giản + 1 lưu ý thực tế (nếu clip có)* → *(6) Độ bền/dùng lâu (KHÔNG nói giá) + Chốt CTA gọi đúng tệp*. Clip ngắn (<16s) được gộp nhịp (2)+(3), nhưng không bao giờ bỏ Demo và Chốt.
- **Thoại Bình Luận Xuyên Suốt:** Agent xem kỹ từng cảnh trên contact sheet, kiểm tra các video vừa làm trong `output_videos/<YYYY-MM-DD>/` để **không lặp góc/vai/thẻ/CTA** với video trước. Viết một hơi nối tiếp NGAY SAU câu hook (nghỉ `~0.15–0.25s`, không lặp lại hook, mắt thấy cảnh nào nói đúng cảnh đó). Nhịp câu co giãn tự nhiên (`~3.8–4.3 từ/giây` ở `1.30x`, câu ngắn `3–6 từ` xen câu `10–16 từ`, chừa nhịp thở `0.2–0.4s` ở cảnh đẹp), luân phiên **4 kiểu chốt gọi tệp tự nhiên** (gọi tệp + nhu cầu chỉ góc trái, gọi tệp rủ lấy luôn không nhắc giá, chọn phân loại/cỡ, gắn theo tình huống vừa kể). Cấm văn mẫu AI và câu giá/sáo (*"siêu phẩm", "chân ái", "không thể thiếu", "tính ứng dụng", "hạn chế tình trạng", "nâng tầm", "giải pháp", "cá nhân mình thấy", "dùng khá tiện", "hỗ trợ...", "giá hời", "kẻo lát về giá"*).
- **Ưu tiên thông tin sản phẩm người dùng đưa:** Mặc định Agent tự xem video và làm thẳng không cần hỏi thêm (chỉ hỏi ngắn **Nhập thông tin sản phẩm** hay **Bỏ qua** khi người dùng bật chế độ hỏi). Nếu người dùng cung cấp tên / mô tả sản phẩm thì bắt buộc dùng đúng thông tin đó làm nguồn chuẩn, gọi tên tự nhiên trong câu chuyện (không đọc nguyên tên danh mục TMĐT), và tự lọc giá/từ cấm nếu dán từ sàn.
- **Xưng hô theo tệp & Đổi vai linh hoạt (không máy móc):** Ưu tiên gọi *"các bác"* (đa dụng cho gia dụng, bếp núc, nam/nữ) hoặc *"chị em / mọi người"* (hạn chế dùng *"các vợ"*), và gọi sản phẩm thân mật (*"em này / ẻm"*). Không lặp mãi một khuôn chữ (*"Bỏ ngay..."*, *"Đừng để..."*); xoay vòng **6 hướng mở đầu tự nhiên** (*dứt khoát bỏ cách cũ*, *cảnh báo rủi ro thật*, *tò mò quay xe*, *soi chi tiết ăn tiền*, *đồng cảm đúng tệp*, *khoe mẹo mới tìm ra*) + **4 vai người nói** (*chị bán hàng thân thiện, bạn thân mách mẹo, người nói thẳng dứt khoát, chị gái nhắc người nhà*), không chào hỏi sáo rỗng, **không đưa giá**. Nếu người dùng tự đưa kịch bản thì làm đúng kịch bản đó.

- **Chế độ phụ `split_2` (2 video song song, khi được yêu cầu):** Nửa trên (`Y = 0..1310`) chia đôi dọc thành 2 ô `539×1310` chạy song song Trái | Phải (rãnh `2px` `#0B0E14`, `hstack`, `pad=1080:1920:0:0`) phía trên thẻ trắng cố định `Y = 1310..1690`. Có 2+ clip thì Trái=clip 1, Phải=clip 2; 1 clip thì Trái=nửa đầu, Phải=nửa sau + `hflip`. Giữ nguyên bộ lọc `natural_warm`, `1.3x`, pitch `+4.5%`, tắt tiếng gốc, `30 FPS`, `yuv420p`. (Module tách riêng cho bot tại `split_screen_renderer.py`.)

---

### 3. Kỹ thuật Lách Thuật toán Đa tầng (Anti-Detection Bypass)
- **Thị giác (Visual):**
  - **Bộ lọc màu tự nhiên `natural_warm` (mặc định, giống Telegram Bot):**
    ```
    eq=contrast=1.06:brightness=0.01:saturation=1.10:gamma=0.98,
    hue=h=3:s=1.02,
    colorbalance=rs=0.02:gs=0.01:bs=-0.02:rm=0.05:gm=0.02:bm=-0.05:rh=0.06:gh=0.03:bh=-0.04,
    unsharp=lx=3:ly=3:la=0.45,
    vignette=PI/5.5
    ```
    - Giữ video sáng trong tự nhiên không phủ tint đen/vàng mà vẫn lệch biểu đồ Color Histogram so với video gốc.
    - `unsharp` làm nét vi sợi để bẻ gãy bộ nhận diện kernel viền của AI.
    - `vignette` viền mờ 4 góc phá ma trận SSIM/pHash biên.
  - **Phủ hạt Film Grain:** `noise=alls=4:allf=t+u`.
  - **Resample 30 FPS** (`-r 30`), xóa sạch 100% metadata (`-map_metadata -1 -map_chapters -1`).
- **Âm thanh (Audio):**
  - Pitch Shift **+4.5%** (`rubberband=pitch=1.045`).
  - Tắt 100% tiếng gốc, không nhạc nền mặc định.

---

### 4. Quy chuẩn Dung Lượng & Thời Lượng (Tránh Vòng Lặp Vô Tận)
- **Khóa thời lượng cứng (`-t <duration>`):** Luôn chỉ định `-t` bằng tổng thời lượng clip ở đầu ra FFmpeg để tránh render vô tận do các lớp lặp (`-loop 1`).
- **Chuẩn nén tối ưu:** `-c:v libx264 -crf 22 -preset fast -maxrate 6000k -bufsize 12000k` để file luôn nhẹ **10 – 15 MB**.
- **BẮT BUỘC định dạng màu `yuv420p`:** Luôn thêm `format=yuv420p` sau `xfade` / `overlay` và `-pix_fmt yuv420p` ở đầu ra. **Không để ra `yuv444p`** — điện thoại và TikTok không xem được (đã gặp ở video 1 vỏ gối, 2026-12-03).

---

## 🛠️ Quy Trình Thực Thi Chuẩn

### Bước 0: Xem Video & Chọn Điểm Cao Trào — Agent vào vai chuyên gia edit
Agent kiểm tra nội dung video nguồn (ví dụ xuất contact sheet 1fps) để xác định giây cao trào ở **giữa hoặc cuối video**:
```bash
ffmpeg -y -i input_videos/<video>.mp4 -vf "fps=1,scale=360:-1,tile=4x4" -frames:v 1 temp_contact.jpg
```
Đọc `temp_contact.jpg` để chọn giây Hook (ví dụ `10.5`, tránh `0.0`) và viết tiêu đề 2 tầng đúng ngữ cảnh.
**Chuyên gia edit:** Đoạn nào **đắt giá thì giữ lại** (cao trào, sản phẩm rõ, tay thao tác đẹp, chi tiết bán hàng), đoạn nào **không hay thì cắt nhẹ đi** (rung, mờ, lặp lại, khoảng lặng, thao tác thừa). Cắt nhẹ, không cắt quá tay, không cắt mất đoạn demo sản phẩm.

### Bước 1: Tham khảo lệnh script (chỉ chạy tay — Agent KHÔNG chạy, Agent tự làm theo đúng tham số)

**Dạng Bán hàng / Review Thương mại (mặc định: phủ full, màu tự nhiên, tắt tiếng gốc, thoại có CTA):**
```bash
python auto_hook_editor.py \
  --hook-start <giây_cao_trào> \
  --overlay-mode full \
  --color-preset natural_warm \
  --transition zoomin \
  --mute-original \
  --hook-text "TIÊU ĐỀ IN HOA 5-8 TỪ || Mô tả ngắn 14-22 từ tự nhiên" \
  --commentary "<Lời bình tự nhiên bám sát hình, đọc kín clip, kết bằng CTA giỏ hàng góc trái>"
```

**Dạng Tin tức (thẻ chỉ hiện 3.2s đầu):**
```bash
python auto_hook_editor.py \
  --hook-start <giây_cao_trào> \
  --overlay-mode hook_3s \
  --hook-text "TIÊU ĐỀ IN HOA || Mô tả ngắn"
```

*(Bật nhạc nền Lo-fi chỉ khi người dùng yêu cầu: thêm `--with-lofi`.)*

Dựng riêng lớp phủ:
```bash
python create_hook_overlay.py -o temp_overlay.png --template mau_1_xanh --text "TIÊU ĐỀ IN HOA || Mô tả ngắn"
```

### Bước 2: Tạo Giọng Đọc ngọc huyền v1
Agent tạo giọng đọc ngọc huyền v1 và lưu thành `temp_voice.mp3` (hook) và `temp_comm.mp3` (lời bình), cắt bỏ khoảng lặng đầu/cuối. Lệnh dưới đây chỉ để chạy tay khi người dùng yêu cầu riêng dùng CapCut:
```bash
python tts_service.py --text "<Câu hook>" --voice the_anh_28 -o temp_voice.mp3
```

### Bước 3: Render FFmpeg 1 Bước (Overlay full, tối lì, tắt tiếng gốc, không nhạc nền)
```bash
ffmpeg -y \
  -ss <start_hook> -t 3.2 -i <src_video> \
  -ss <start_main> -t <duration_main> -i <src_video> \
  -i temp_voice.mp3 \
  -loop 1 -i temp_overlay.png \
  -i temp_comm.mp3 \
  -filter_complex "\
    [0:v]scale=1120:1991:force_original_aspect_ratio=increase,crop=1120:1991,crop=1080:1500:20:160,pad=1080:1920:0:0,\
eq=contrast=1.06:brightness=-0.015:saturation=0.95:gamma=0.97,colorbalance=rs=-0.015:gs=-0.015:bs=0.01:rm=-0.015:gm=-0.015:bm=0.01,\
drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.07:t=fill,unsharp=lx=3:ly=3:la=0.45,vignette=PI/5.5,noise=alls=4:allf=t+u,setsar=1,fps=30[vh]; \
    [1:v]scale=1120:1991:force_original_aspect_ratio=increase,crop=1120:1991,crop=1080:1500:20:160,pad=1080:1920:0:0,\
eq=contrast=1.06:brightness=-0.015:saturation=0.95:gamma=0.97,colorbalance=rs=-0.015:gs=-0.015:bs=0.01:rm=-0.015:gm=-0.015:bm=0.01,\
drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.07:t=fill,unsharp=lx=3:ly=3:la=0.45,vignette=PI/5.5,setpts=PTS/1.3,noise=alls=4:allf=t+u,setsar=1,fps=30[vm]; \
    [vh][vm]xfade=transition=zoomin:duration=0.6:offset=2.6,format=yuv420p[vbase]; \
    [3:v]fps=30,format=rgba,settb=AVTB[ov]; \
    [vbase][ov]overlay=0:0:eof_action=repeat:shortest=1,format=yuv420p[vout]; \
    [2:a]aformat=sample_rates=44100:channel_layouts=stereo,atempo=1.3,rubberband=pitch=1.045,volume=1.35,apad[avoice]; \
    [4:a]aformat=sample_rates=44100:channel_layouts=stereo,atempo=1.3,rubberband=pitch=1.045,adelay=<ms_bắt_đầu_lời_bình>|<ms_bắt_đầu_lời_bình>,volume=1.35,apad[acomm]; \
    [avoice][acomm]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.92:level=disabled[aout]" \
  -map "[vout]" -map "[aout]" \
  -t <tổng_thời_lượng> -r 30 \
  -map_metadata -1 -map_chapters -1 \
  -c:v libx264 -crf 22 -preset fast -maxrate 6000k -bufsize 12000k -pix_fmt yuv420p \
  -c:a aac -b:a 192k \
  output_videos/<YYYY-MM-DD>/<tên_video>/<tên_video>.mp4
```
*(Tiếng gốc không được đưa vào mix = tắt 100%. `<ms_bắt_đầu_lời_bình>` = thời điểm câu hook đọc xong + ~0.15s.)*

### Bước 4: Xuất Audio, Thumbnail & Tự Động Dọn Dẹp
```bash
# Xuất file audio kèm video
ffmpeg -y -i output_videos/<YYYY-MM-DD>/<tên_video>/<tên_video>.mp4 -vn -c:a libmp3lame -q:a 2 output_videos/<YYYY-MM-DD>/<tên_video>/<tên_video>_audio.mp3

# Tạo thumbnail tại giây 1.8s
ffmpeg -y -ss 1.8 -i output_videos/<YYYY-MM-DD>/<tên_video>/<tên_video>.mp4 -frames:v 1 -q:v 2 output_videos/<YYYY-MM-DD>/<tên_video>/thumbnail.jpg

# Tự động xóa file nguồn trong input_videos/ và toàn bộ file tạm
```
