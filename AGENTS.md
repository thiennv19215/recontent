# Project Guidelines & Rules

## 🔒 Quy chuẩn Phân lập Bộ nhớ & Phạm vi Agent (Isolated Workspace Policy)
- **Agent độc lập cho mỗi Repo:** Mỗi repository là một Agent riêng biệt với nhiệm vụ, bộ nhớ và quy tắc độc lập.
- **Không dùng bộ nhớ chung (No Global Memory Pollution):** Tuyệt đối không lưu cấu hình, quy tắc hay logic của repo này vào bộ nhớ dùng chung của máy (`~/.gemini/config/`). Mọi thiết lập chỉ nằm trọn vẹn trong workspace repo hiện tại.
- **Không tự ý sửa Skill hướng dẫn:** Các Agent khác (và chính Agent) **tuyệt đối KHÔNG tự ý chỉnh sửa, ghi đè hoặc xóa** các file `SKILL.md` / tài liệu hướng dẫn skill nếu không có yêu cầu rõ ràng từ người dùng.
- **Agent KHÔNG dùng script:** Khi dùng với Agent, Agent **không chạy script** (`auto_hook_editor.py`, `create_hook_overlay.py`, `tts_service.py` hay bất kỳ script nào khác). Agent tự thực hiện trực tiếp bằng khả năng của chính Agent (tự xem video, tự tạo giọng, tự dựng overlay, tự render / xử lý video), chỉ dùng `assets/`, `input_videos/`, `output_videos/` và các tham số / công thức trong `AGENTS.md` / `SKILL.md` làm chuẩn. Các script ở thư mục gốc chỉ là tham khảo / chạy tay khi người dùng tự chạy, không phải công cụ của Agent.
- **Agent vào vai chuyên gia edit:** Agent **xem kỹ toàn bộ video trước khi làm** (contact sheet 1fps hoặc xem trực tiếp), đánh giá từng đoạn: đoạn nào **đắt giá thì giữ lại** (cao trào, sản phẩm rõ, tay thao tác đẹp, biểu cảm tốt, chi tiết bán hàng), đoạn nào **không hay thì cắt nhẹ đi** (rung, mờ, lặp lại, khoảng lặng, thao tác thừa, đoạn lan man). Cắt nhẹ, không cắt quá tay — giữ nhịp tự nhiên, giữ đủ thời lượng cho lời bình, không cắt mất đoạn đắt giá hay đoạn demo sản phẩm.
- **Cắt ghép nhiều video thành 1 video hoàn chỉnh (chống lỗi lặp cảnh TikTok):**
  - **Ưu tiên ghép 2–3 video khác cảnh** (ví dụ: clip demo dùng thật + clip cầm sản phẩm + clip xưởng/cận cảnh) để tạo video `18–25s` hoàn toàn bằng **cảnh mới**, không lặp lại cảnh cũ (vẫn giữ Hook 3.2s cao trào, `zoomin` tại mốc 3.2s, 3 kiểu chuyển cảnh sạch ở các mốc sau).
  - **Nếu chỉ có 1 clip ngắn (~10s):** Giữ đúng độ dài tự nhiên `10–14s` với lời thoại gọn tương ứng, **KHÔNG ép kéo dài lên 25–30s bằng cách lặp lại cảnh cũ** (tránh bị TikTok quét vi phạm cảnh cắt lặp lại / nội dung không nguyên bản).
- **Học kịch bản Beaubybim (@beaubybim, Bim Beauty) & Tối ưu Hook giữ chân người xem (linh hoạt theo kịch bản người dùng):** Khi người dùng **tự nhập/cung cấp sẵn kịch bản**, Agent **ưu tiên làm theo đúng kịch bản và ý đồ của người dùng** (linh hoạt điều chỉnh nhịp cắt ghép, độ dài clip và lời đọc khớp với kịch bản đó). Khi người dùng không đưa kịch bản sẵn thì áp dụng mẫu Beaubybim nâng cao khả năng giữ chân:
- **Thông tin sản phẩm chuẩn (Mặc định tự chạy, chế độ riêng khi cần hỏi):** Mặc định khi người dùng gửi video mà không kèm mô tả, Agent tự xem video và làm thẳng không cần hỏi thêm (chỉ hỏi ngắn **Nhập thông tin sản phẩm** hay **Bỏ qua** khi người dùng bật chế độ hỏi sản phẩm). Khi người dùng cung cấp tên/mô tả sản phẩm (kể cả dán nguyên từ Shopee/TikTok Shop), Agent **bắt buộc dùng đúng tên, chất liệu, công dụng và không gian sử dụng đó làm nguồn chuẩn** (không tự đoán lệch theo hình; tự động lọc bỏ giá tiền, khuyến mãi, link, số điện thoại hoặc từ cấm nếu có).
- **Chống lặp kịch bản giữa các video (Anti-Repeat Policy):** Trước khi viết kịch bản mới, Agent kiểm tra nhanh thư mục `output_videos/<YYYY-MM-DD>/` (các video vừa xuất cùng ngày) để **bắt buộc đổi góc kể, đổi vai người nói, đổi kiểu thẻ và đổi cách chốt CTA** — tuyệt đối không lặp cấu trúc của video liền trước.
  - **Hook 3s đầu giữ chân mạnh & Đổi vai linh hoạt:** Xoay vòng giữa **8 góc kể chuyện** (*tình huống bực mình/hài nhẹ, nói ngược quay xe, bắt nghi ngờ thật của khách, so sánh trước–sau, soi chi tiết nhỏ, gọi đúng tệp người dùng, nhận xét thật kèm 1 lưu ý nhỏ, bình luận trực tiếp thao tác*) kết hợp **5 vai người nói (Persona)** (*bạn thân buôn chuyện, người khó tính hay soi, dân bận rộn nói gọn, bình luận viên dí dỏm, chia sẻ nhẹ nhàng*). Không khóa cứng xưng `mình – mọi người`, tuyệt đối tránh mở đầu sáo (*"Sợ... thì né..."*, *"Ai hay... thì xem ngay..."*), không chào hỏi, không đọc tên danh mục sản phẩm khô khan.
  - **Nhịp câu co giãn tự nhiên (Burstiness) & Nối liền một hơi:** Giữ nhịp thoại khoảng `~3.8 – 4.3 từ/giây` (sau khi tăng tốc `1.3x`) và **chừa 1–2 nhịp thở ngắn `0.2–0.4s`** ở cảnh cận đẹp thay vì đọc kín không ngớt. Câu dài ngắn đan xen linh hoạt: câu ngắn `3–6 từ` để nhấn nhịp (*"Khoan đã."*, *"Nhìn kỹ đoạn này nè."*) xen với câu kể `10–16 từ` trôi chảy, dùng từ nối khẩu ngữ (*"nhưng mà", "tính ra", "nói thiệt", "cái hay là"*), **tuyệt đối KHÔNG chia đều câu 8–12 từ máy móc**. Cấm văn mẫu AI (*"siêu phẩm", "chân ái", "không thể thiếu", "tính ứng dụng", "hạn chế tình trạng", "nâng tầm", "giải pháp", "cá nhân mình thấy", "dùng khá tiện", "hỗ trợ..."*).
  - **5 kiểu kết chốt tự nhiên (Không rập khuôn một câu CTA):** Tuyệt đối không nêu giá, không hứa miễn phí vận chuyển/trợ giá, nhưng **luân phiên đa dạng cách kết**: gợi ý chọn màu/cỡ, gắn theo tình huống vừa kể, buông nhẹ cuối câu chuyện, hỏi gợi bình luận + hất nhẹ chỗ xem đồ, hoặc chốt lửng tự nhiên — không lặp mãi một câu *"bấm giỏ hàng góc trái xem thử nhé"*. Video giữ độ dài tự nhiên theo clip nguồn.
- **Tách biệt rõ phạm vi Agent và Script Bot (`bot/`):**
  - **Phần dành cho Agent:** `assets/`, `input_videos/`, `output_videos/`.
  - **Phần dành cho Script chạy nền / Telegram Bot (`bot/`):** `bot/telegram_bot.py`, `bot/video_analyzer.py`, `bot/drive_uploader.py`, `bot/.env.example`. Agent **BỎ QUA hoàn toàn thư mục `bot/`** trừ khi người dùng yêu cầu sửa hoặc deploy bot.

---

## 🎬 Quy chuẩn Biên tập & Lách Thuật toán TikTok / Reels / Shorts (Bypass AI & Content ID)

### 1. Cấu trúc Video Hook 3s Vàng (The 3-Second Golden Hook Formula)
- **Trích đoạn Hook 3.2s cao trào lên đầu (0.0s – 3.2s):**
  - **BẮT BUỘC Agent phải xem video trước** (xuất contact sheet 1fps hoặc xem trực tiếp) để tìm **đoạn cao trào / đắt giá nhất ở giữa hoặc cuối video** làm điểm bắt đầu của đoạn Hook 3.2s. **Tuyệt đối KHÔNG lấy mặc định từ giây `0.0`** (tránh trùng fingerprint mở đầu video gốc và giảm Hook Rate).
  - **Lớp Phủ Chuẩn Mặc Định — Mẫu 1 Màu Xanh (`assets/templates/mau_1_xanh/`, mặc định: Full suốt video):**
    - **Mẫu layout tham chiếu bắt buộc:** `assets/templates/mau_1_xanh/reference_layout.jpg`.
    - **Phôi nền màu chuẩn:** `assets/templates/mau_1_xanh/bg_overlay.png` (nửa trên `0..1160px` trong suốt 100%, chuyển mờ gradient từ `Y = 1160..1380` sang nền xanh bản đồ ở nửa dưới).
    - **Mẫu thẻ trống sẵn sàng:** `assets/templates/mau_1_xanh/blank_card.png` (cấu hình màu tại `assets/templates/mau_1_xanh/config.json`).
    - **Thẻ tin tức trắng bo góc:** Đặt tại vùng dưới (`Y = 1204`, rộng `x = 68..1012` = `944px`, khớp đúng `blank_card.png` — phần video động phía trên chiếm ~`63%` và bản đồ thế giới lộ thoáng phía dưới), nền trắng (`#FFFFFF`), viền đen mảnh (`4px`), có **bóng đổ 3D lệch góc dưới phải** màu xanh ngọc đồng bộ (`#0CA866`) và **thanh nhấn nhỏ góc trên phải**.
    - **Dịch khung hình khi có lớp phủ:** Tự động dịch video gốc lên `160px` (`crop=1080:1500:0:160,pad=1080:1920:0:0`) ở đoạn có thẻ để sản phẩm/chủ thể nằm trọn phía trên thẻ, không bị che khuất — mặc định dịch suốt video khi dùng overlay full.
    - **Typography (2 tầng căn giữa kiểu Bim Beauty):** Font `assets/fonts/BeVietnamPro-Bold.ttf` căn giữa bên trong bảng trắng: **Tầng 1** là tiêu đề IN HOA nổi bật (`50px`, 1–2 dòng, nên đặt `{...}` quanh 2–4 từ đinh để tô xanh nhấn `#06804C` trên nền chữ đen tạo tương phản thay vì xanh hết cả cụm), cách `22px` xuống **Tầng 2** là câu văn nói tự nhiên (`34px`, 2–3 dòng ngắn `10–18 từ`, chữ đen `#111111`) để **lật góc, nêu bối cảnh hoặc bổ sung cảm xúc thật** — **tuyệt đối không lặp lại ý Tầng 1 kiểu tờ rơi thông số**, ngăn cách 2 tầng bằng `||` (không ghi giá tiền, không từ cấm). **Luân phiên 4 kiểu thẻ** (khơi tò mò, đánh nỗi đau, soi chi tiết đinh, nhận xét kèm lưu ý), **bắt buộc chia dòng cân bằng độ rộng** cho cả 2 tầng để **không rớt 1–2 từ cụt lủn xuống dòng cuối**, và giữ đáy thẻ + bóng 3D không vượt quá `Y = 1680` (tự đẩy nhẹ lên trên nếu dài) để không đè caption TikTok. (Script `create_hook_overlay.py` chỉ để chạy tay, Agent tự dựng overlay trực tiếp theo đúng mẫu này, không chạy script.)
    - **Thời lượng hiển thị lớp phủ:** **Mặc định là Full suốt video** — lớp phủ hiện xuyên suốt từ đầu đến cuối, không fade out, không biến mất (trừ khi người dùng có yêu cầu khác, ví dụ chỉ hiện **3.2s đầu** với fade out 0.5s từ mốc 2.7s – 3.2s). Agent làm theo mặc định Full này trừ khi người dùng chỉ định khác.
  - **Giọng đọc mặc định — ngọc huyền v1:** Từ giờ Agent dùng giọng **ngọc huyền v1** cho mọi video (VieNeu-TTS v3 Turbo, ref `~/workspace/vieneu-tts/cloned-voices/voicenote-20261203/ref-b.wav` 4,78s, 48kHz; ở v3 Turbo `infer()` không dùng `ref_text`, chỉ `ref_audio` quyết định giọng; chạy với `HF_HUB_DISABLE_XET=1`). Đây KHÔNG phải preset Ngọc Huyền OmniVoice cũ (đã xóa cùng VoiceStudio). Giọng đọc to, dứt khoát: giọng `volume=1.35`, trộn bằng `amix ... :normalize=0` (không để `amix` tự chia nhỏ âm lượng) rồi chặn rè bằng `alimiter=limit=0.92:level=disabled` — to rõ trên loa điện thoại mà không vỡ tiếng.
    - Chỉ dùng CapCut TTS (`the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut, hoặc khi Agent không tự tạo được giọng. Đây là lựa chọn dự phòng, không phải bắt buộc, và Agent cũng không chạy script `tts_service.py` để gọi nó.
    - **Quy chuẩn viết thoại thuần Việt chuẩn TTS (tránh đọc ngọng / đọc sang tiếng Anh):** Khi viết lời thoại hook hoặc lời bình luận, dùng **100% tiếng Việt thuần Việt**, tránh chèn từ tiếng Anh (`combo, review, form, size, video, clip, sale, deal, ship, ok...` -> thay bằng tiếng Việt tự nhiên hoặc phiên âm), không viết tắt (`ko, đc, mn, sp, ib`), viết rõ đơn vị (`phần trăm`).
    - **TẮT 100% ÂM THANH GỐC TRONG 3.2S ĐẦU (`volume=0.0`):** Triệt tiêu hoàn toàn hiện tượng chồng tiếng / lẫn tạp âm gốc.
    - **KHÔNG chèn nhạc nền mặc định:** Để sạch chỉ có giọng đọc để người dùng tự thêm nhạc nền/nhạc trend sau khi đăng (chỉ chèn Lo-fi khi người dùng yêu cầu riêng).
- **Phần Video chính (Từ 3.2s trở đi đến hết clip):**
  - **Chuyển cảnh tại mốc 3.2s (`zoomin`) & Nhịp cắt nhanh giữ mắt (`1.2s–2.0s/cảnh`):** Tại mốc `3.2s` **bắt buộc dùng `zoomin`** (`0.50s–0.80s`) để tạo cú hút thị giác rõ nét chuyển từ Hook sang Video chính; đồng thời sắp xếp cảnh ngay sau `3.2s` sang góc/cảnh khác (nhà máy, cận cảnh khác hoặc `hflip`) để không lặp lại đúng cảnh Hook. Từ các mốc sau trở đi, Agent đóng vai chuyên gia edit **cắt nhịp nhanh `1.2s–2.0s/cảnh`** (đổi góc/cảnh liên tục theo đúng thao tác, không giữ 1 cảnh tĩnh quá lâu, không cắt ngang động tác đang dở) và chỉ dùng **3 kiểu chuyển cảnh sạch, chuyên nghiệp**: **cắt thẳng (`Hard Cut` `0s`)**, **mờ chéo nhanh (`dissolve` / `fade` `0.25s–0.30s`)**, và **`zoomin` nhanh (`0.35s`)** ở các cú chuyển ý lớn — không dùng hiệu ứng trượt/lật rườm rà và không lặp lại cùng một hiệu ứng liên tiếp.
  - **Nhịp dựng bán hàng:** Giữ nhịp nhanh tự nhiên (`1.15x–1.30x`) theo đúng độ dài thật của các clip nguồn (chỉ lặp tối đa 1 đoạn ngắn đảo góc `hflip` nếu thật sự cần khớp vài giây cuối, tuyệt đối không lặp vòng 2–3 lần).
  - **Đồng bộ tốc độ 1.3x để lời bình khớp với hình (Video bán hàng / có thoại):** Video chính chạy **1.3x** và giọng đọc cũng tăng tốc **1.3x** (`atempo=1.3`, áp dụng cho cả giọng hook và giọng bình luận) — cả hai cùng nhanh lên một nhịp nên lời bình vẫn khớp cảnh. Hook giữ 3.2s (giọng hook 1.3x còn ~2.4s, vừa trong khung hook). Với video thường không có thoại bán hàng thì dùng tốc độ **1.2x**.
  - **Lật góc / Cắt cảnh:** Tùy chọn giữ nguyên, lật ngang toàn bộ (`hflip`) trước khi chèn thẻ, hoặc lật trái ↔ phải luân phiên mỗi 4s (`split_flip`) mà không đổi nội dung.
  - **Khung hình 1080 tự nhiên:** Giữ góc rộng thấy trọn vẹn chủ thể/nhân vật, **tuyệt đối KHÔNG zoom cận mặt** quá mức.
  - Bỏ toàn bộ âm thanh gốc (tắt 100% suốt video, `volume=0.0`) và **không chèn nhạc nền mặc định**, chỉ giữ sạch giọng đọc để người dùng tự thêm nhạc sau.
- **Chế độ Thoại Bình Luận Xuyên Suốt:**
  - Khi người dùng yêu cầu bình luận / lồng tiếng từ đầu đến cuối video, Agent **xem kỹ từng khung hình trên contact sheet** để viết lời thoại như một hơi buôn chuyện tự nhiên nối tiếp NGAY SAU câu Hook (phần thân không lặp lại ý hook, **mắt thấy cảnh nào nói đúng cảnh đó**, không bịa "hiểu nhầm" hay "mẹo bảo quản" nếu clip không có):
    - **Phân tích bán hàng trước khi viết (bắt buộc):** Xác định rõ *món đồ là gì, ai cần nhất, nỗi phiền nào nó giải quyết, 1–3 điểm bán chứng minh được bằng hình (kèm mốc giây), và 1 chi tiết tạo tin tưởng*. Thẻ, hook và lời thoại đều dựa trên phân tích này.
    - **Khung bán hàng TikTok Shop linh hoạt (kể tự nhiên, không gạch đầu dòng):** *(1) Bối cảnh/nỗi đau thật* → *(2) Demo 1–2 điểm bán đang hiện trên hình* → *(3) 1 chi tiết tạo tin tưởng* (chất liệu/độ chắc thấy rõ hoặc 1 lưu ý thật thà) → *(4) Chốt CTA*. Clip ngắn được gộp nhịp (1)+(2) hoặc (2)+(3), nhưng **không bao giờ bỏ Demo và Chốt**.
    - **Chọn giọng kể theo chất liệu clip:** *(a) Tình huống đời thường → xử lý → kết quả; (b) Soi nghi ngờ / chi tiết nhỏ → kiểm chứng → nhận xét thật kèm 1 lưu ý nhỏ; (c) Thói quen cũ lỉnh kỉnh → thao tác gọn trên hình; (d) Bình luận dí dỏm bám thẳng diễn biến đang chiếu*.
    - **Viết Lại Nhẹ Theo Thoại Gốc (Light Rewrite):** Khi video nguồn đã có sẵn lời thoại hay, Agent nghe/bóc lại thoại gốc rồi **paraphrase nhẹ ~20–30% từ ngữ/cách diễn đạt** để tránh trùng lặp, **giữ nguyên cấu trúc, thứ tự ý và nhịp độ của bản gốc** (không tự ý bịa thêm hay đổi mạch chuyện).
  - Canh độ dài lời bình **vừa vặn với phần thân clip** (`~3.8 – 4.3 từ/giây` sau khi tăng tốc `1.30x`, chừa vài nhịp thở `0.2–0.4s` ở cảnh đẹp để không bị ngộp) và **luân phiên 5 kiểu kết/CTA tự nhiên** (chọn phân loại/cỡ, gắn theo tình huống, buông nhẹ cuối câu, hỏi gợi bình luận, chốt lửng). Luôn tắt toàn bộ tiếng gốc (`volume=0.0`).

### 2. Xử lý Thị giác & Khung hình (Visual Anti-Detection)
- **Bộ lọc màu tối lì (`dark_matte` — mặc định giống script Telegram Bot) + Lớp phủ màu nhẹ (Reup Color Shift):**
  ```
  eq=contrast=1.06:brightness=-0.015:saturation=0.95:gamma=0.97,
  colorbalance=rs=-0.015:gs=-0.015:bs=0.01:rm=-0.015:gm=-0.015:bm=0.01,
  drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.07:t=fill,
  unsharp=lx=3:ly=3:la=0.45,
  vignette=PI/5.5
  ```
  - Phủ lớp tint đen/xám tối nhẹ 7% (`#0B0E14@0.07`) kết hợp hạ nhẹ độ sáng (`brightness=-0.015`) và độ bão hòa (`saturation=0.95`), đẩy nhẹ tông lạnh shadow/midtone để tạo cảm giác tối lì (matte) đồng bộ với bot và làm lệch biểu đồ Color Histogram so với video gốc.
  - Làm nét vi sợi vải bằng `unsharp` để bẻ gãy bộ nhận diện kernel viền của AI.
  - Viền mờ nhẹ 4 góc (`vignette`) phá ma trận SSIM/pHash biên.
- **Phủ hạt Film Grain vi lượng (`noise filter`):** Áp dụng hạt nhiễu động siêu mịn (`noise=alls=4:allf=t+u`) trên từng khung hình.
- **Tăng tốc video & đồng bộ nhịp:**
  - **Video bán hàng / có thoại bình luận:** Đồng bộ video chính và giọng đọc ở **1.3x** (`setpts=PTS/1.3` kết hợp `atempo=1.3`).
  - **Video thường (không thoại bán hàng):** Tăng tốc **1.2x** (`setpts=PTS/1.2` kết hợp `rubberband=tempo=1.2`) để giữ nhịp nhanh gọn và làm đứt gãy 100% chuỗi so khớp chuyển động.
- **Chuẩn hóa khung hình & Metadata:** Resample **30 FPS** (`-r 30`), xóa sạch 100% metadata container và chapter (`-map_metadata -1 -map_chapters -1`).

### 3. Xử lý Âm thanh Đa tầng (Audio Anti-Detection)
- **Dịch chuyển cao độ (Pitch Shift):** Tăng cao độ nốt nhạc và giọng nói lên **+4.5%** (dùng `rubberband=pitch=1.045`) giúp âm thanh tươi vui, lệch hoàn toàn tông nhạc gốc.
- **Nhạc nền (Tắt mặc định):** Không chèn nhạc nền Lo-fi mặc định để người dùng tự thêm nhạc nền/nhạc trend sau khi đăng (chỉ bật `assets/music/lofi_chill.mp3` ở mức 12% khi người dùng yêu cầu riêng).

### 4. Quy chuẩn Kỹ thuật FFmpeg & Dung Lượng File
- **Khóa thời lượng cứng (`-t <duration>`):** Luôn chỉ định `-t` bằng tổng thời lượng clip ở đầu ra FFmpeg để tránh lỗi render vòng lặp vô tận.
- **Tối ưu dung lượng siêu nhẹ:** Dùng `-c:v libx264 -crf 22 -preset fast -maxrate 6000k -bufsize 12000k` để file video 1080p luôn đạt mức dung lượng chuẩn **10 – 15 MB** (nhẹ, mở mượt mà, tải TikTok tức thì).
- **BẮT BUỘC định dạng màu `yuv420p`:** Luôn thêm `format=yuv420p` sau `xfade` / `overlay` và `-pix_fmt yuv420p` ở đầu ra. **Không để ra `yuv444p`** — điện thoại và TikTok không xem được file `yuv444p` (đã gặp ở video 1 vỏ gối, 2026-12-03).

---

## 📁 Tổ chức Thư mục & Tự động Dọn dẹp (Output Organization & Cleanup Policy)
- **Phân loại thư mục theo Ngày và Video:** Lưu kết quả thành phẩm vào:
  `output_videos/<YYYY-MM-DD>/<tên_video>/`
  - `<tên_video>.mp4`: Video thành phẩm hoàn thiện đầy đủ kỹ thuật.
  - `<tên_video>_audio.mp3`: File âm thanh thành phẩm đã trộn hoàn chỉnh (giọng đọc sạch khớp nhịp video; chỉ có nhạc nền khi người dùng yêu cầu riêng) xuất kèm để dùng riêng hoặc tải lên Drive.
  - `thumbnail.jpg`: Ảnh bìa 9:16 sắc nét trích xuất từ giây 1.8s.
- **Gửi cả Audio cùng Video lên Drive:** Khi tải/gửi thành phẩm lên Google Drive, Agent **luôn xuất và gửi kèm cả file audio (`<tên_video>_audio.mp3`) cùng với file video (`<tên_video>.mp4`)** (dùng công cụ/API Drive trực tiếp, không chạy script trong `bot/`).
- **Tự động dọn dẹp file nguồn:** Mỗi khi hoàn tất việc xử lý từ `input_videos/` sang `output_videos/`, **LUÔN TỰ ĐỘNG XÓA** các file video nguồn đã làm xong và toàn bộ file tạm phát sinh.

---

## 🚫 Quy chuẩn Nội dung, Từ Cấm TikTok Shop & Thumbnail
- **TUYỆT ĐỐI KHÔNG ĐƯA GIÁ CẢ VÀO VIDEO:** Không hiển thị hoặc đọc giá tiền cụ thể (`20.000`, `30k`, `99k`...) hoặc từ so sánh giá/khuyến mãi (*"rẻ, đắt, hời, ưu đãi, giảm giá, trợ giá"*). Thay bằng: *"Xem chi tiết ở góc trái"*, *"Bấm thử góc dưới coi phân loại nhé"*.
- **CẤM TỪ NGỮ TUYỆT ĐỐI & PHÓNG ĐẠI (chống bóp reach / gậy TikTok Shop):**
  - **Tuyệt đối tránh các từ khẳng định 100% / nhất:** *"tuyệt đối", "100%", "một trăm phần trăm", "duy nhất", "số 1", "tốt nhất", "rẻ nhất", "đỉnh nhất", "vĩnh viễn", "hoàn hảo", "cam kết", "đảm bảo"*.
  - **Tránh từ công dụng y tế / thần thánh hóa (dễ bay nick / khóa giỏ):** *"thần thánh", "dứt điểm", "khỏi hẳn", "chữa khỏi", "đặc trị", "trị tận gốc", "giảm cân cấp tốc", "trắng bật tông ngay lập tức", "siêu phẩm"*.
  - **Tránh từ kéo traffic ngoài & giật gân vi phạm TikTok Shop:** *"inbox", "ib", "nhắn tin riêng", "Zalo", "Facebook", "chuyển khoản", "đặt ngoài", "xả lỗ", "thanh lý toàn bộ"* (nếu không phải sự thật), thông tin liên hệ / số điện thoại / QR ngoài.
  - **Cách diễn đạt thay thế an toàn mà đời thường:** Tuyệt đối không dùng cụm AI sáo rỗng (*"cá nhân mình thấy...", "dùng khá tiện", "hỗ trợ...", "hạn chế tình trạng..."*); hãy **tả thẳng hành động hoặc cảm giác mắt thấy tai nghe** (*"kéo một phát ôm khít", "cầm đầm tay phết", "gắn phát ăn ngay", "khỏi lo tràn nước"*).
- **KHÔNG ZOOM PHÓNG RUNG LẮC:** Giữ chuyển động mượt mà, ổn định tự nhiên.
- **Zero Silence & Thoại nối liền mạch:** Không để khoảng lặng lúc mở đầu video, **lời thoại hook phải nối liền tự nhiên sang lời bình phần thân** (chỉ nghỉ nhịp thở ~0.15–0.25s, tuyệt đối không để hụt/ngắt quãng >0.5s giữa câu hook và câu thân), và **tuyệt đối KHÔNG đọc lặp lại câu Hook ở đầu phần thân** (câu thân phải nối tiếp ý mới ngay).

## 🧩 Mẫu layout tham chiếu
- **Mẫu 1 — Màu Xanh Bản Đồ (Mặc định cho mọi agent):**
  - Thư mục chuẩn: `assets/templates/mau_1_xanh/` (`bg_overlay.png`, `blank_card.png`, `reference_layout.jpg`, `config.json`)
  - Agent tự dựng overlay trực tiếp theo mẫu này, không chạy script. Script `create_hook_overlay.py --template mau_1_xanh` chỉ để chạy tay.
- **Mẫu phụ 28 Entertainment (chỉ dùng khi được yêu cầu riêng):**
  - Xem `assets/templates/reference_layout_28_entertainment.png` và hướng dẫn tại `assets/templates/reference_layout_28_entertainment.md`.
  - Font tiêu đề gần nhất với ảnh mẫu là **Oswald Variable Bold (weight 700–800)**; có thể thử **Anton** nếu cần nét dày hơn. Đây là nhận định từ ảnh raster, không phải xác nhận font gốc.
  - Giữ bố cục nền xanh bản đồ, nhãn thương hiệu, ngày đăng và tiêu đề chữ hoa nhiều dòng như mô tả trong file hướng dẫn. Thay nội dung theo từng video; chữ/logo trong ảnh chỉ là ví dụ.
