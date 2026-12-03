---
name: auto-video-editor
description: >-
  Biên tập video ngắn TikTok/Reels/Shorts chuẩn cấu trúc Hook 3s Vàng Bán Content (Lớp phủ nền chuyển sắc xanh ngọc Kênh 1 tối giản, Giọng ngọc huyền v1 (VieNeu v3 Turbo, ref-b.wav) - không bắt buộc CapCut TTS, Tắt toàn bộ tiếng gốc suốt video, Video sạch 100% full 1080), lách thuật toán Content ID & AI (bộ lọc màu phim ấm, pitch shift +4.5%, film grain, 30 FPS, tối ưu file nhẹ ~10MB), xuất bản theo Ngày/Video và tự động dọn dẹp file nguồn.
---

# Auto Video Editor (Chuẩn Bán Content Hook 3s Vàng & Lách Thuật Toán)

> [!IMPORTANT]
> **Quy chuẩn Workspace & Tách biệt Agent / Script:** Skill này chỉ lưu và sử dụng trong repo hiện tại (`editbancontent`), tuyệt đối không lưu ra bộ nhớ chung (`~/.gemini/config/`). Khi Agent xử lý trực tiếp theo yêu cầu người dùng, **Agent KHÔNG dùng script** — không chạy `auto_hook_editor.py`, `create_hook_overlay.py`, `tts_service.py` hay bất kỳ script nào khác. Agent tự thực hiện trực tiếp theo quy trình chuẩn bên dưới, các lệnh script trong skill này chỉ là tham khảo / chạy tay. Agent cũng **bỏ qua hoàn toàn thư mục `bot/`** (chỉ dùng cho script Telegram/VPS chạy nền).

---

## 📁 Cấu trúc Thư mục & Tài nguyên

- **Thư mục Nguồn:** `input_videos/` (Bỏ video cần biên tập vào đây)
- **Thư mục Đích:** `output_videos/<YYYY-MM-DD>/<tên_video>/`
  - `<tên_video>.mp4`: Video thành phẩm hoàn thiện đầy đủ kỹ thuật lách thuật toán (dung lượng chuẩn nhẹ ~10 - 15MB).
  - `thumbnail.jpg`: Ảnh bìa 9:16 sắc nét trích từ giây 1.8s mang Banner Hook chuẩn.
- **Tài nguyên Template & Nhạc:**
  - **Mẫu 1 Mặc Định (Màu Xanh Bản Đồ):** `assets/templates/mau_1_xanh/` (`reference_layout.jpg`, `bg_overlay.png`, `blank_card.png`, `config.json`)
  - **Script Dựng Lớp Phủ:** `create_hook_overlay.py` (`--template mau_1_xanh`)
  - **Nhạc nền Lo-fi chill:** `assets/music/lofi_chill.mp3`
  - **Font Chữ:**
    - Thẻ tin tức mặc định: `assets/fonts/BeVietnamPro-Bold.ttf`
    - Layout banner phụ: `assets/fonts/Anton-Regular.ttf`
  - **Giọng đọc:** Agent dùng giọng **ngọc huyền v1** (VieNeu v3 Turbo, ref `cloned-voices/voicenote-20261203/ref-b.wav` 4,78s; chạy với `HF_HUB_DISABLE_XET=1`). Không bắt buộc CapCut, không chạy script TTS. Chỉ dùng CapCut TTS (`--voice the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut.

---

## ⚡ Quy chuẩn Biên tập Bắt buộc (The Core Formula)

### 1. Cấu trúc Hook 3 Giây Vàng (0.0s – 3.2s)
- **Trích đoạn Hook Highlight lên đầu (0.0s – 3.2s):**
  - **Agent BẮT BUỘC xem video trước** (trích contact sheet `1fps` hoặc xem trực tiếp) để chọn **giây cao trào ở giữa hoặc cuối video** truyền vào `--hook-start <giây_cao_trào>`. **KHÔNG lấy từ giây `0.0`** để tránh trùng dấu vân tay frame mở đầu video gốc.
- **Lớp Phủ Chuẩn Mặc Định — Mẫu 1 Màu Xanh (`assets/templates/mau_1_xanh/`, người dùng chọn: 3.2s hoặc Full):**
  - **Nền:** Dùng `assets/templates/mau_1_xanh/bg_overlay.png` (nửa trên `0..1160px` trong suốt, chuyển mờ gradient từ `Y=1160..1380` sang nền xanh bản đồ).
  - **Thẻ tin tức trắng bo góc:** Đặt tại `Y = 1200`, nền trắng, viền đen mảnh, bóng đổ 3D lệch góc dưới phải màu xanh đồng bộ, thanh nhấn nhỏ góc trên phải (đồng thời dịch video gốc lên `220px` ở đoạn có thẻ để không che sản phẩm — nếu chọn full thì dịch suốt video).
  - **Chữ trên thẻ:** Font **BeVietnamPro Bold**, căn trái, chữ đen; cụm từ nhấn mạnh đặt trong `{...}` để tô màu xanh nhấn.
  - **Người dùng chọn khi yêu cầu với Agent:** Mặc định là **3.2s đầu** — tại mốc 2.7s – 3.2s, lớp phủ mờ dần (Fade out 0.5s) và **biến mất hoàn toàn**. Nếu người dùng yêu cầu **full** thì lớp phủ hiện **full suốt video, không fade out, không biến mất**. Agent làm theo đúng lựa chọn của người dùng trong từng yêu cầu.
- **Giọng đọc ngọc huyền v1 (mặc định, KHÔNG bắt buộc CapCut):**
  - Từ giờ Agent dùng giọng **ngọc huyền v1** cho mọi video (VieNeu-TTS v3 Turbo, ref `~/workspace/vieneu-tts/cloned-voices/voicenote-20261203/ref-b.wav` 4,78s, 48kHz; ở v3 Turbo `infer()` không dùng `ref_text`, chỉ `ref_audio` quyết định giọng; chạy với `HF_HUB_DISABLE_XET=1`). Đây KHÔNG phải preset Ngọc Huyền OmniVoice cũ (đã xóa cùng VoiceStudio). Giọng đọc dứt khoát, to rõ (`volume=2.4`), hoàn tất trong khoảng 3.0s – 3.2s.
  - Chỉ dùng CapCut TTS (`the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut, hoặc khi Agent không tự tạo được giọng. Đây là lựa chọn dự phòng, không phải bắt buộc, và Agent cũng không chạy script để gọi nó.
  - **Viết thoại 100% thuần Việt chuẩn TTS (tránh ngọng / đọc tiếng Anh):** Không dùng từ tiếng Anh (`combo, review, form, size, video, clip, sale, ship, ok...`) hay viết tắt (`ko, đc, mn, sp`) trong `--voice-text` và `--commentary`; thay bằng từ tiếng Việt tự nhiên hoặc phiên âm tiếng Việt.
- **Chống Chồng Tiếng Tuyệt Đối:**
  - Suốt video, **TẮT 100% ÂM THANH GỐC (`volume=0.0`)**. Chỉ có duy nhất tiếng giọng đọc vang lên đanh gọn, không bị tạp âm hay tiếng gốc lẫn vào.
  - Nhạc nền Lo-fi chỉ **fade-in nhẹ từ giây 2.8s** trở đi để làm cầu nối chuyển sang video chính.

---

### 2. Phần Video Chính Sau 3.2s (Chuyển Cảnh Mượt & Full 1080 Sạch Sẽ)
- **Hiệu ứng chuyển cảnh 3s (`--transition`) & Mốc chuyển cảnh tự nhiên (`--cut-points`):** Mặc định dùng `zoomin` (0.80s) chuyển từ Hook 3.2s sang video chính (tùy chọn `zoomin`, `smoothleft`, `fade`, `none`) — **không dùng 0.40s nữa, vì 0.40s quá nhẹ, gần như không thấy khi cảnh hook và cảnh chính giống nhau** (đã kiểm tra ở video 1 vỏ gối, 2026-12-03). Ngoài ra Agent xem video để chọn **2–5 mốc đổi cảnh/đổi thao tác tay tự nhiên** (cách nhau `3.5–5.5s`) truyền qua `--cut-points "5.2,9.8,14.5"` để chèn `xfade` `zoomin` `0.40s` mượt mà.
- **Chế độ edit bán hàng (`--remix`):** Khi lồng tiếng review bán hàng 25–35s, bật `--remix` để giữ nhịp `1.18x–1.30x` và tự lồng lặp đoạn hay 2 lần (đảo góc `hflip`) cho đủ thời lượng thoại.
- **Đồng bộ tốc độ 1.3x để lời bình khớp với hình:** Video chính chạy **1.3x** (thay cho 1.04x khi làm video bán hàng) và giọng đọc cũng tăng tốc **1.3x** (`atempo=1.3`, áp dụng cho cả giọng hook và giọng bình luận) — cả hai cùng nhanh lên một nhịp nên lời bình vẫn khớp cảnh. Hook giữ 3.2s (giọng hook 1.3x còn ~2.4s, vừa trong khung hook).
- **Lật góc / Cắt cảnh không đổi nội dung (`--flip-mode`):** Hỗ trợ `off` (giữ nguyên), `hflip` (lật ngang toàn bộ trước khi chèn chữ), hoặc `split_flip` (lật trái ↔ phải luân phiên mỗi 4s để đổi bố cục liên tục mà vẫn giữ nguyên 100% nội dung).
- **Khung hình chuẩn:** Giữ góc nhìn rộng tự nhiên, **KHÔNG zoom cận mặt** quá đà làm mất nhân vật xung quanh.
- Âm thanh gốc chân thực trở lại đầy đủ kết hợp nhạc nền Lo-fi ngầm 12%.
- **Chế độ Thoại Bình Luận Xuyên Suốt (`--commentary`):** Nếu người dùng muốn bình luận từ đầu tới cuối, Agent xem kỹ từng cảnh trên contact sheet và viết lời bình bằng **văn nói đời thường tự nhiên** bám sát hình ảnh (hoặc **Viết Lại Nhẹ Theo Thoại Gốc**: bóc thoại gốc rồi paraphrase nhẹ ~20–30% từ ngữ nhưng giữ nguyên cấu trúc & thứ tự ý của bản gốc; tuyệt đối không rập khuôn văn mẫu cứng nhắc, không ghi giá cụ thể). Canh độ dài **đọc kín hết clip (`~3.9–4.6 từ/giây` ở tốc độ `1.30x`)** và **luôn có câu CTA rõ ràng ở cuối** (vd gắn giỏ hàng góc trái), truyền qua `--commentary "..."` (luôn tắt toàn bộ tiếng gốc với `--mute-original`, không giữ `18%` làm nền nữa).
- **Học kịch bản Beaubybim (@beaubybim, Bim Beauty) cho video bán hàng:** Hook là **tên sản phẩm + 1 điểm nổi bật nhất, 5–8 từ, nói tự nhiên như chia sẻ** (“kẹp tóc nơ công chúa siêu xinh”, “kem đánh răng thơm mùi hoa nhài”, “mua 1 mà có cả 3 cặp tai nghe... quá là tiện”), không chào hỏi, không viết hoa toàn bộ kiểu tin tức. Sau hook là **demo ngay**: cầm / dùng thử, cận cảnh chất liệu / kết quả, 2–3 ý cảm nhận thật, mỗi ý gắn với một cảnh. Kết chốt nhẹ, **không đưa giá**, chỉ “bấm giỏ hàng góc trái xem thử nhé” / “đồ ở trong video có hết ở dưới”. Video ngắn 23–29 giây.

---

### 3. Kỹ thuật Lách Thuật toán Đa tầng (Anti-Detection Bypass)
- **Thị giác (Visual):**
  - **Bộ lọc màu phim ấm ngả vàng + Lớp phủ màu nhẹ (Reup Color Shift):**
    ```
    eq=contrast=1.07:brightness=0.015:saturation=1.14:gamma=0.97,
    hue=h=4:s=1.04,
    colorbalance=rs=0.07:gs=0.04:bs=-0.07:rm=0.06:gm=0.04:bm=-0.06:rh=0.04:gh=0.03:bh=-0.05,
    drawbox=x=0:y=0:w=iw:h=ih:color=#FFB84D@0.06:t=fill,
    unsharp=lx=3:ly=3:la=0.45,
    vignette=PI/5.5
    ```
    - Phủ lớp tint vàng ấm nhẹ 6% (`#FFB84D@0.06`) kết hợp dịch hue +4° và đẩy sắc đỏ/vàng, hạ xanh lam để **lệch rõ rệt biểu đồ Color Histogram** so với video gốc.
    - Làm nét vi sợi vải bằng `unsharp` để bẻ gãy bộ nhận diện kernel viền của AI.
    - Viền mờ nhẹ 4 góc (`vignette`) phá ma trận SSIM/pHash biên.
  - **Phủ hạt Film Grain:** Lớp hạt nhiễu mịn chuyển động liên tục (`noise=alls=4:allf=t+u`).
  - **Tăng tốc vi lượng:** Đẩy nhẹ tempo video lên **1.04x** (`setpts=PTS/1.04`).
  - **Resample 30 FPS** (`-r 30`), xóa sạch 100% metadata (`-map_metadata -1 -map_chapters -1`).
- **Âm thanh (Audio):**
  - Dịch chuyển cao độ Pitch Shift **+4.5%** kết hợp tempo **1.04x** (`rubberband=pitch=1.045:tempo=1.04`).
  - Lồng nhạc nền Lo-fi ngầm 12% để phủ dải tần số Content ID.

---

### 4. Quy chuẩn Dung Lượng & Thời Lượng (Tránh Vòng Lặp Vô Tận)
- **Khóa thời lượng cứng (`-t <duration>`):** Luôn chỉ định tham số `-t` chính xác bằng tổng thời lượng clip (ví dụ: `-t 21.47`) ở đầu ra FFmpeg để triệt tiêu lỗi render vô tận do các lớp lặp (`-loop 1`, `-stream_loop -1`).
- **Chuẩn nén tối ưu:** Dùng `-c:v libx264 -crf 22 -preset fast -maxrate 6000k -bufsize 12000k` để file thành phẩm xuất ra luôn nhẹ chuẩn **10 – 15 MB** cho video 20-30s.
- **BẮT BUỘC định dạng màu `yuv420p`:** Luôn thêm `format=yuv420p` sau `xfade` / `overlay` và `-pix_fmt yuv420p` ở đầu ra. **Không để ra `yuv444p`** — điện thoại và TikTok không xem được file `yuv444p` (đã gặp ở video 1 vỏ gối, 2026-12-03).

---

## 🛠️ Quy Trình Lệnh Chuẩn Thực Thi

### Bước 0: Xem Video & Chọn Điểm Cao Trào (`--hook-start`) — Agent vào vai chuyên gia edit
Agent phải kiểm tra nội dung video nguồn (ví dụ xuất contact sheet 1fps) để xác định chính xác giây cao trào ở **giữa hoặc cuối video**:
```bash
ffmpeg -y -i input_videos/<video>.mp4 -vf "fps=1,scale=360:-1,tile=4x4" -frames:v 1 temp_contact.jpg
```
Sau đó đọc `temp_contact.jpg` để chọn `--hook-start` (ví dụ `10.5` hoặc `14.0`, tránh `0.0`) và viết `--hook-text` đúng ngữ cảnh cao trào.
**Chuyên gia edit:** Agent xem kỹ toàn bộ video, đánh giá từng đoạn — đoạn nào **đắt giá thì giữ lại** (cao trào, sản phẩm rõ, tay thao tác đẹp, chi tiết bán hàng), đoạn nào **không hay thì cắt nhẹ đi** (rung, mờ, lặp lại, khoảng lặng, thao tác thừa, đoạn lan man). Cắt nhẹ, không cắt quá tay, giữ nhịp tự nhiên và đủ thời lượng cho lời bình, không cắt mất đoạn đắt giá hay đoạn demo sản phẩm.

### Bước 1: Thực hiện Pipeline Chuẩn (Agent tự làm trực tiếp, KHÔNG chạy script)
Các lệnh `auto_hook_editor.py` dưới đây chỉ là tham khảo / chạy tay — Agent không chạy script, Agent tự thực hiện từng bước theo đúng tham số đó.

**1) Dạng Giải trí / Tin tức (Hook 3.2s đầu):**
```bash
python auto_hook_editor.py \
  --hook-start <giây_cao_trào> \
  --cut-points "5.5,10.2,15.0" \
  --hook-text "Câu mở đầu {cụm từ nhấn mạnh} phần nội dung còn lại"
```

**2) Dạng Bán hàng / Review Thương mại (Phủ full, Đen mờ, Tắt tiếng gốc, Remix `1.18x–1.30x` + Thoại 25–35s có CTA):**
```bash
python auto_hook_editor.py \
  --hook-start <giây_cao_trào> \
  --cut-points "5.5,10.2,15.0" \
  --overlay-mode full \
  --color-preset dark_matte \
  --transition zoomin \
  --mute-original \
  --remix \
  --hook-text "Câu mở đầu {cụm từ nhấn mạnh} phần nội dung" \
  --commentary "<Lời bình tự nhiên 100-145 từ (~25-35s), bám sát hình ảnh, kết thúc bằng CTA bấm giỏ hàng góc trái>"
```
*(Script tự động tạo lớp phủ Mẫu 1 Màu Xanh, tạo giọng đọc bằng giọng ngọc huyền v1 (không bắt buộc CapCut TTS), chuyển cảnh `zoomin`, render FFmpeg 1 bước lách Content ID, xuất `thumbnail.jpg` tại `1.8s` và xóa file nguồn.)*

*(Hoặc nếu cần dựng riêng từng bước thủ công:)*
```bash
python create_hook_overlay.py -o temp_overlay.png --template mau_1_xanh --text "Câu mở đầu {cụm từ nhấn mạnh} phần nội dung còn lại"
```

### Bước 2: Tạo Giọng Đọc ngọc huyền v1 (mặc định, không bắt buộc CapCut, không chạy script)
Agent tạo giọng đọc ngọc huyền v1 và lưu thành `temp_voice.mp3`. Lệnh dưới đây chỉ để chạy tay khi người dùng yêu cầu riêng dùng CapCut:
```bash
python tts_service.py --text "<Câu giật tít 3s>" --voice the_anh_28 -o temp_voice.mp3
```

### Bước 3: Render FFmpeg 1 Bước Duy Nhất (Chuẩn Màu, Tắt Tiếng 3s, Nhẹ 10MB)
```bash
ffmpeg -y \
  -ss <start_hook> -t 3.2 -i <src_video> \
  -ss <start_main> -t <duration_main> -i <src_video> \
  -i temp_voice.mp3 \
  -loop 1 -i temp_overlay.png \
  -stream_loop -1 -i assets/music/lofi_chill.mp3 \
  -filter_complex "\
    [0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=contrast=1.06:brightness=0.01:saturation=1.12:gamma=0.98,colorbalance=rs=0.04:gs=0.01:bs=-0.03:rm=0.03:gm=0.01:bm=-0.02,unsharp=lx=3:ly=3:la=0.45,vignette=PI/5.5,noise=alls=4:allf=t+u,setsar=1,fps=30[vh_raw]; \
    [3:v]format=rgba,fade=t=out:st=2.7:d=0.5:alpha=1[ov_fade]; \
    [vh_raw][ov_fade]overlay=0:0:shortest=1[vh]; \
    [1:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=contrast=1.06:brightness=0.01:saturation=1.12:gamma=0.98,colorbalance=rs=0.04:gs=0.01:bs=-0.03:rm=0.03:gm=0.01:bm=-0.02,unsharp=lx=3:ly=3:la=0.45,vignette=PI/5.5,setpts=PTS/1.04,noise=alls=4:allf=t+u,setsar=1,fps=30[vm]; \
    [vh][vm]concat=n=2:v=1:a=0[vout]; \
    [0:a]volume=0.0[ah]; \
    [1:a]rubberband=pitch=1.045:tempo=1.04,volume=1.0[am]; \
    [ah][am]concat=n=2:v=0:a=1[aorig]; \
    [2:a]volume=2.4,apad[avoice_pad]; \
    [4:a]volume=0.12,afade=t=in:st=2.8:d=0.6[alofi]; \
    [aorig][avoice_pad][alofi]amix=inputs=3:duration=first:dropout_transition=0.5[aout]" \
  -map "[vout]" -map "[aout]" \
  -t <tổng_thời_lượng> \
  -map_metadata -1 -map_chapters -1 \
  -c:v libx264 -crf 22 -preset fast -maxrate 6000k -bufsize 12000k \
  -c:a aac -b:a 192k \
  output_videos/<YYYY-MM-DD>/<tên_video>/<tên_video>.mp4
```

### Bước 4: Tạo Thumbnail Sắc Nét & Tự Động Dọn Dẹp
```bash
# Tạo thumbnail tại giây 1.8s
ffmpeg -y -ss 1.8 -i output_videos/<YYYY-MM-DD>/<tên_video>/<tên_video>.mp4 -frames:v 1 -q:v 2 output_videos/<YYYY-MM-DD>/<tên_video>/thumbnail.jpg

# Tự động xóa file nguồn trong input_videos/ và file tạm
```
