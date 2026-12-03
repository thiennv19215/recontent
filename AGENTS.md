# Project Guidelines & Rules

## 🔒 Quy chuẩn Phân lập Bộ nhớ & Phạm vi Agent (Isolated Workspace Policy)
- **Agent độc lập cho mỗi Repo:** Mỗi repository là một Agent riêng biệt với nhiệm vụ, bộ nhớ và quy tắc độc lập.
- **Không dùng bộ nhớ chung (No Global Memory Pollution):** Tuyệt đối không lưu cấu hình, quy tắc hay logic của repo này vào bộ nhớ dùng chung của máy (`~/.gemini/config/`). Mọi thiết lập chỉ nằm trọn vẹn trong workspace repo hiện tại.
- **Agent KHÔNG dùng script:** Khi dùng với Agent, Agent **không chạy script** (`auto_hook_editor.py`, `create_hook_overlay.py`, `tts_service.py` hay bất kỳ script nào khác). Agent tự thực hiện trực tiếp bằng khả năng của chính Agent (tự xem video, tự tạo giọng, tự dựng overlay, tự render / xử lý video), chỉ dùng `assets/`, `input_videos/`, `output_videos/` và các tham số / công thức trong `AGENTS.md` / `SKILL.md` làm chuẩn. Các script ở thư mục gốc chỉ là tham khảo / chạy tay khi người dùng tự chạy, không phải công cụ của Agent.
- **Agent vào vai chuyên gia edit:** Agent **xem kỹ toàn bộ video trước khi làm** (contact sheet 1fps hoặc xem trực tiếp), đánh giá từng đoạn: đoạn nào **đắt giá thì giữ lại** (cao trào, sản phẩm rõ, tay thao tác đẹp, biểu cảm tốt, chi tiết bán hàng), đoạn nào **không hay thì cắt nhẹ đi** (rung, mờ, lặp lại, khoảng lặng, thao tác thừa, đoạn lan man). Cắt nhẹ, không cắt quá tay — giữ nhịp tự nhiên, giữ đủ thời lượng cho lời bình, không cắt mất đoạn đắt giá hay đoạn demo sản phẩm.
- **Học kịch bản Beaubybim (@beaubybim, Bim Beauty) cho video bán hàng:** Hook là **tên sản phẩm + 1 điểm nổi bật nhất, 5–8 từ, nói tự nhiên như chia sẻ** (“kẹp tóc nơ công chúa siêu xinh”, “kem đánh răng thơm mùi hoa nhài”, “mua 1 mà có cả 3 cặp tai nghe... quá là tiện”), không chào hỏi, không viết hoa toàn bộ kiểu tin tức. Sau hook là **demo ngay**: cầm / dùng thử, cận cảnh chất liệu / kết quả, 2–3 ý cảm nhận thật, mỗi ý gắn với một cảnh. Kết chốt nhẹ, **không đưa giá**, chỉ “bấm giỏ hàng góc trái xem thử nhé” / “đồ ở trong video có hết ở dưới”. Video ngắn 23–29 giây.
- **Tách biệt rõ phạm vi Agent và Script Bot (`bot/`):**
  - **Phần dành cho Agent:** `assets/`, `input_videos/`, `output_videos/`.
  - **Phần dành cho Script chạy nền / Telegram Bot (`bot/`):** `bot/telegram_bot.py`, `bot/video_analyzer.py`, `bot/drive_uploader.py`, `bot/.env.example`. Agent **BỎ QUA hoàn toàn thư mục `bot/`** trừ khi người dùng yêu cầu sửa hoặc deploy bot.

---

## 🎬 Quy chuẩn Biên tập & Lách Thuật toán TikTok / Reels / Shorts (Bypass AI & Content ID)

### 1. Cấu trúc Video Hook 3s Vàng (The 3-Second Golden Hook Formula)
- **Trích đoạn Hook 3.2s cao trào lên đầu (0.0s – 3.2s):**
  - **BẮT BUỘC Agent phải xem video trước** (xuất contact sheet 1fps hoặc xem trực tiếp) để tìm **đoạn cao trào / đắt giá nhất ở giữa hoặc cuối video** và truyền qua `--hook-start <giây_cao_trào>`. **Tuyệt đối KHÔNG lấy mặc định từ giây `0.0`** (tránh trùng fingerprint mở đầu video gốc và giảm Hook Rate).
  - **Lớp Phủ Chuẩn Mặc Định — Mẫu 1 Màu Xanh (`assets/templates/mau_1_xanh/`, người dùng chọn: 3.2s hoặc Full):**
    - **Mẫu layout tham chiếu bắt buộc:** `assets/templates/mau_1_xanh/reference_layout.jpg`.
    - **Phôi nền màu chuẩn:** `assets/templates/mau_1_xanh/bg_overlay.png` (nửa trên `0..1160px` trong suốt 100%, chuyển mờ gradient từ `Y = 1160..1380` sang nền xanh bản đồ ở nửa dưới).
    - **Mẫu thẻ trống sẵn sàng:** `assets/templates/mau_1_xanh/blank_card.png` (cấu hình màu tại `assets/templates/mau_1_xanh/config.json`).
    - **Thẻ tin tức trắng bo góc:** Đặt tại vùng dưới (`Y = 1200`), nền trắng (`#FFFFFF`), viền đen mảnh (`4px`), có **bóng đổ 3D lệch góc dưới phải** màu xanh ngọc đồng bộ (`#0CA866`) và **thanh nhấn nhỏ góc trên phải**.
    - **Dịch khung hình khi có lớp phủ:** Tự động dịch video gốc lên `220px` (`crop=1080:1360:0:220,pad=1080:1920:0:0`) ở đoạn có thẻ để sản phẩm/chủ thể nằm trọn phía trên thẻ, không bị che khuất — nếu chọn full thì dịch suốt video.
    - **Typography:** Font `assets/fonts/BeVietnamPro-Bold.ttf` căn trái, chữ đen (`#111111`), cụm từ nhấn mạnh đặt trong `{...}` để tự động tô màu xanh nhấn (`#06804C`). (Script `create_hook_overlay.py` chỉ để chạy tay, Agent tự dựng overlay trực tiếp theo đúng mẫu này, không chạy script.)
    - **Người dùng chọn khi yêu cầu với Agent:** Mặc định là **3.2s đầu** — tại mốc 2.7s – 3.2s, lớp phủ mờ dần (Fade out 0.5s) và **biến mất hoàn toàn**. Nếu người dùng yêu cầu **full** thì lớp phủ hiện **full suốt video, không fade out, không biến mất**. Agent làm theo đúng lựa chọn của người dùng trong từng yêu cầu.
  - **Giọng đọc mặc định — ngọc huyền v1:** Từ giờ Agent dùng giọng **ngọc huyền v1** cho mọi video (VieNeu-TTS v3 Turbo, ref `~/workspace/vieneu-tts/cloned-voices/voicenote-20261203/ref-b.wav` 4,78s, 48kHz; ở v3 Turbo `infer()` không dùng `ref_text`, chỉ `ref_audio` quyết định giọng; chạy với `HF_HUB_DISABLE_XET=1`). Đây KHÔNG phải preset Ngọc Huyền OmniVoice cũ (đã xóa cùng VoiceStudio). Giọng đọc to, dứt khoát, âm lượng lớn (`volume=2.4`).
    - Chỉ dùng CapCut TTS (`the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut, hoặc khi Agent không tự tạo được giọng. Đây là lựa chọn dự phòng, không phải bắt buộc, và Agent cũng không chạy script `tts_service.py` để gọi nó.
    - **Quy chuẩn viết thoại thuần Việt chuẩn TTS (tránh đọc ngọng / đọc sang tiếng Anh):** Khi viết `--voice-text` hoặc `--commentary`, dùng **100% tiếng Việt thuần Việt**, tránh chèn từ tiếng Anh (`combo, review, form, size, video, clip, sale, deal, ship, ok...` -> thay bằng tiếng Việt tự nhiên hoặc phiên âm), không viết tắt (`ko, đc, mn, sp, ib`), viết rõ đơn vị (`phần trăm`).
    - **TẮT 100% ÂM THANH GỐC TRONG 3.2S ĐẦU (`volume=0.0`):** Triệt tiêu hoàn toàn hiện tượng chồng tiếng / lẫn tạp âm gốc.
    - Nhạc nền Lo-fi fade-in nhẹ từ giây 2.8s để làm cầu nối sang video chính.
- **Phần Video chính (Từ 3.2s trở đi đến hết clip):**
  - **Chuyển cảnh tại mốc 3s (`--transition`) & Các mốc chuyển cảnh do AI/Agent chọn (`--cut-points`):** Mặc định dùng `zoomin` (`0.80s`, tùy chọn `zoomin | smoothleft | fade | none`) tại mốc 3.2s — **không dùng 0.40s nữa, vì 0.40s quá nhẹ, gần như không thấy khi cảnh hook và cảnh chính giống nhau** (đã kiểm tra ở video 1 vỏ gối, 2026-12-03); đồng thời Agent xem video/contact sheet để chọn **2–5 mốc chuyển ý/đổi góc tự nhiên** (cách nhau `3.5–5.5s`, tránh cắt ngang thao tác) truyền qua `--cut-points "5.2,9.8,14.5"` để tự động chèn `xfade` `zoomin` `0.40s` xen kẽ mượt mà.
  - **Chế độ edit bán hàng (`--remix`):** Khi chạy thoại review/bán hàng thương mại, bật `--remix` để giữ nhịp nhanh cuốn hút (`1.18x–1.30x`), tự động lồng lặp đoạn hay 2 lần (kèm `hflip` đảo góc) đủ thời lượng thoại `25–35s` mà không làm chậm video.
  - **Đồng bộ tốc độ 1.3x để lời bình khớp với hình:** Video chính chạy **1.3x** (thay cho 1.04x khi làm video bán hàng) và giọng đọc cũng tăng tốc **1.3x** (`atempo=1.3`, áp dụng cho cả giọng hook và giọng bình luận) — cả hai cùng nhanh lên một nhịp nên lời bình vẫn khớp cảnh. Hook giữ 3.2s (giọng hook 1.3x còn ~2.4s, vừa trong khung hook).
  - **Lật góc / Cắt cảnh (`--flip-mode`):** Hỗ trợ `off` (giữ nguyên), `hflip` (lật ngang toàn bộ trước khi chèn thẻ), `split_flip` (lật trái ↔ phải luân phiên mỗi 4s, không đổi nội dung).
  - **Khung hình 1080 tự nhiên:** Giữ góc rộng thấy trọn vẹn chủ thể/nhân vật, **tuyệt đối KHÔNG zoom cận mặt** quá mức.
  - Bỏ toàn bộ âm thanh gốc (tắt 100% suốt video, `volume=0.0`), chỉ còn giọng đọc + nhạc nền Lo-fi ngầm 12%.
- **Chế độ Thoại Bình Luận Xuyên Suốt (`--commentary`):**
  - Khi người dùng yêu cầu bình luận / lồng tiếng từ đầu đến cuối video, Agent **xem kỹ từng khung hình trên contact sheet** để viết lời thoại **bám sát hành động/chi tiết thật đang diễn ra trên màn hình**, dùng **văn nói đời thường tự nhiên** (tuyệt đối **KHÔNG rập khuôn văn mẫu** như *"Mình biết lý do tại sao..."*, *"hạn chế tình trạng..."*, *"tính ứng dụng..."*, *"siêu phẩm..."* và **không đưa giá tiền cụ thể**):
    - **Kể chuyện / Giải trí:** Tự nhiên, dí dỏm vừa phải như đang xem cùng bạn bè, câu ngắn gọn khớp nhịp chuyển cảnh.
    - **Review Bán Hàng (nhịp người dùng thật chia sẻ, xưng *mình – mọi người*):** Dẫn vào tự nhiên từ chính sản phẩm trên hình -> cảm nhận thật khi cầm/mặc/dùng -> giải thích trước điểm khách dễ hiểu nhầm -> 1 mẹo nhỏ bảo quản/sử dụng -> chốt nhẹ nhàng. Linh hoạt thay đổi cách mở đầu theo từng sản phẩm, không copy nguyên khung cứng.
    - **Viết Lại Nhẹ Theo Thoại Gốc (Light Rewrite):** Khi video nguồn đã có sẵn lời thoại hay, Agent nghe/bóc lại thoại gốc rồi **paraphrase nhẹ ~20–30% từ ngữ/cách diễn đạt** để tránh trùng lặp, **giữ nguyên cấu trúc, thứ tự ý và nhịp độ của bản gốc** (không tự ý bịa thêm hay đổi mạch chuyện).
  - Canh độ dài lời bình **đọc kín hết clip** (`~3.9 – 4.6 từ/giây` ở tốc độ `1.30x`, ví dụ phần thân 18s viết khoảng `70–83 từ`) và **luôn có câu CTA rõ ràng ở cuối** (ví dụ gắn giỏ hàng góc trái bên dưới). Truyền qua `--commentary "..."` (luôn tắt toàn bộ tiếng gốc với `--mute-original`, không giữ `18%` làm nền nữa).

### 2. Xử lý Thị giác & Khung hình (Visual Anti-Detection)
- **Bộ lọc màu phim ấm ngả vàng + Lớp phủ màu nhẹ (Reup Color Shift):**
  ```
  eq=contrast=1.07:brightness=0.015:saturation=1.14:gamma=0.97,
  hue=h=4:s=1.04,
  colorbalance=rs=0.07:gs=0.04:bs=-0.07:rm=0.06:gm=0.04:bm=-0.06:rh=0.04:gh=0.03:bh=-0.05,
  drawbox=x=0:y=0:w=iw:h=ih:color=#FFB84D@0.06:t=fill,
  unsharp=lx=3:ly=3:la=0.45,
  vignette=PI/5.5
  ```
  - Phủ lớp tint vàng ấm nhẹ 6% (`#FFB84D@0.06`) kết hợp dịch hue +4° và đẩy kênh đỏ/vàng, hạ xanh lam để làm lệch rõ rệt biểu đồ Color Histogram so với video gốc mà vẫn giữ hình ảnh tự nhiên.
  - Làm nét vi sợi vải bằng `unsharp` để bẻ gãy bộ nhận diện kernel viền của AI.
  - Viền mờ nhẹ 4 góc (`vignette`) phá ma trận SSIM/pHash biên.
- **Phủ hạt Film Grain vi lượng (`noise filter`):** Áp dụng hạt nhiễu động siêu mịn (`noise=alls=4:allf=t+u`) trên từng khung hình.
- **Tăng tốc vi lượng (+4% / 1.04x):** Đẩy nhẹ tempo video lên 1.04x (`setpts=PTS/1.04` kết hợp `rubberband=tempo=1.04`) để làm đứt gãy 100% chuỗi so khớp chuyển động.
- **Chuẩn hóa khung hình & Metadata:** Resample **30 FPS** (`-r 30`), xóa sạch 100% metadata container và chapter (`-map_metadata -1 -map_chapters -1`).

### 3. Xử lý Âm thanh Đa tầng (Audio Anti-Detection)
- **Dịch chuyển cao độ (Pitch Shift):** Tăng cao độ nốt nhạc và giọng nói lên **+4.5%** (dùng `rubberband=pitch=1.045`) giúp âm thanh tươi vui, lệch hoàn toàn tông nhạc gốc.
- **Phủ lớp âm thanh đè (Audio Masking):** Nhạc nền Lo-fi chill (`assets/music/lofi_chill.mp3`) chạy ngầm ở mức **12%**.

### 4. Quy chuẩn Kỹ thuật FFmpeg & Dung Lượng File
- **Khóa thời lượng cứng (`-t <duration>`):** Luôn chỉ định `-t` bằng tổng thời lượng clip ở đầu ra FFmpeg để tránh lỗi render vòng lặp vô tận.
- **Tối ưu dung lượng siêu nhẹ:** Dùng `-c:v libx264 -crf 22 -preset fast -maxrate 6000k -bufsize 12000k` để file video 1080p luôn đạt mức dung lượng chuẩn **10 – 15 MB** (nhẹ, mở mượt mà, tải TikTok tức thì).
- **BẮT BUỘC định dạng màu `yuv420p`:** Luôn thêm `format=yuv420p` sau `xfade` / `overlay` và `-pix_fmt yuv420p` ở đầu ra. **Không để ra `yuv444p`** — điện thoại và TikTok không xem được file `yuv444p` (đã gặp ở video 1 vỏ gối, 2026-12-03).

---

## 📁 Tổ chức Thư mục & Tự động Dọn dẹp (Output Organization & Cleanup Policy)
- **Phân loại thư mục theo Ngày và Video:** Lưu kết quả thành phẩm vào:
  `output_videos/<YYYY-MM-DD>/<tên_video>/`
  - `<tên_video>.mp4`: Video thành phẩm hoàn thiện đầy đủ kỹ thuật.
  - `thumbnail.jpg`: Ảnh bìa 9:16 sắc nét trích xuất từ giây 1.8s.
- **Tự động dọn dẹp file nguồn:** Mỗi khi hoàn tất việc xử lý từ `input_videos/` sang `output_videos/`, **LUÔN TỰ ĐỘNG XÓA** các file video nguồn đã làm xong và toàn bộ file tạm phát sinh.

---

## 🚫 Quy chuẩn Nội dung & Thumbnail (Content & Thumbnail Guidelines)
- **TUYỆT ĐỐI KHÔNG ĐƯA GIÁ CẢ VÀO VIDEO:** Không hiển thị giá tiền cụ thể (`20.000`, `30k`, `99k`...). Thay bằng: *"Giá xả kho"*, *"Giá ưu đãi"*, *"Xem giá ở giỏ hàng"*.
- **KHÔNG ZOOM PHÓNG RUNG LẮC:** Giữ chuyển động mượt mà, ổn định tự nhiên.
- **Zero Silence:** Không để khoảng lặng lúc mở đầu video.

## 🧩 Mẫu layout tham chiếu
- **Mẫu 1 — Màu Xanh Bản Đồ (Mặc định cho mọi agent):**
  - Thư mục chuẩn: `assets/templates/mau_1_xanh/` (`bg_overlay.png`, `blank_card.png`, `reference_layout.jpg`, `config.json`)
  - Agent tự dựng overlay trực tiếp theo mẫu này, không chạy script. Script `create_hook_overlay.py --template mau_1_xanh` chỉ để chạy tay.
- **Mẫu phụ 28 Entertainment (chỉ dùng khi được yêu cầu riêng):**
  - Xem `assets/templates/reference_layout_28_entertainment.png` và hướng dẫn tại `assets/templates/reference_layout_28_entertainment.md`.
  - Font tiêu đề gần nhất với ảnh mẫu là **Oswald Variable Bold (weight 700–800)**; có thể thử **Anton** nếu cần nét dày hơn. Đây là nhận định từ ảnh raster, không phải xác nhận font gốc.
  - Giữ bố cục nền xanh bản đồ, nhãn thương hiệu, ngày đăng và tiêu đề chữ hoa nhiều dòng như mô tả trong file hướng dẫn. Thay nội dung theo từng video; chữ/logo trong ảnh chỉ là ví dụ.
