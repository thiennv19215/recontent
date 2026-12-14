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
- **Phong cách kịch bản Hook 3s Mạnh + Thân Kể chuyện đời thường kiểu Bim Beauty (Mặc định):**
  - Khi người dùng **tự nhập/cung cấp sẵn kịch bản**, Agent **ưu tiên làm theo đúng kịch bản và ý đồ của người dùng** (linh hoạt điều chỉnh nhịp cắt ghép, độ dài clip và lời đọc khớp với kịch bản đó).
  - Khi người dùng không đưa kịch bản sẵn, **mặc định viết theo phong cách "Hook 3s mạnh + Thân kể chuyện đời thường kiểu Bim Beauty"** (chỉ định hướng phong cách tự nhiên, không ép khung đánh số máy móc):
    - **Hook 3s đầu (9–15 từ — Bắt buộc giữ chân người xem):** 1 câu mở sắc, chặn lướt gắt ngay từ giây đầu để kéo người xem ở lại xem kết quả — xoay vòng tự nhiên giữa kiểu đời thường Bim Beauty (quay xe phản trực giác, gãi đúng chỗ bực, câu hỏi tò mò chỉ thẳng cảnh đang chiếu) và kiểu **giật tít Thế Anh 28 / Đánh Giá Thực Tế** (tin nóng *"Chính thức..."*, lệnh chặt thói quen cũ *"Vứt ngay...", "Đừng dại..."*, lật sự thật / phản trực giác *"Hóa ra lâu nay...", "Tưởng bình thường ai dè...", "Nhìn tưởng đơn giản nhưng..."*, bắt trend *"Đang rần rần mấy hôm nay...", "Thảo nào ai cũng lùng..."*); đồng thời **thẻ trên màn hình cũng ưu tiên đồng bộ cụm từ khóa của hook** (`{CHÍNH THỨC...}`, `{ĐANG RẦN RẦN}`, `{HÓA RA LÂU NAY}`, `{TƯỞNG THƯỜNG AI DÈ}`, `{KHÁM PHÁ NGAY}`...) và **khéo léo cài thêm yếu tố ví von chi phí ở Tầng 2** (*"chỉ bằng bát phở"*, *"bằng bữa sáng"*, *"nhẹ ví hơn cốc cà phê"* — tuyệt đối không nói giá số hay từ rẻ/đắt) để kích thích người xem tò mò bấm giỏ hàng, **sạch 100% từ cấm giá cả/khuyến mãi TikTok Shop**.
    - **Phần thân kể chuyện:** Nối mạch mới ngay lập tức (**KHÔNG lặp lại ý Hook**), kể gần gũi như bạn bè chia sẻ trải nghiệm dùng thật bám đúng hình đang chiếu, có thể xen nhẹ so sánh *"hồi trước... đúng không? Nhưng mà em này thì khác nha..."*, **TUYỆT ĐỐI không liệt kê thông số khô khan kiểu Shopee** (*"thiết kế vuông vắn, trang bị cổng, thân vỏ nhám sần..."*), rồi **chốt mềm nhẹ nhàng** (không hối mua, không nói giá, không ép mọi video đều phải gắn cứng *"ghé góc trái"*).
  - *(Chế độ tùy chọn — khi người dùng yêu cầu **Review trực diện**)*: đi thẳng vấn đề kiểu **Theanh28 / Reviewer uy tín không mùi quảng cáo** — giữ gọn **22–30s** (phần thân **65–85 từ** thuần Việt 100%, không tiếng Anh `Type-C/LED`, cấm văn viết *"Thiết bị, Thêm vào đó, nạp năng lượng, một cách thuận tiện"*): **Xoay vòng đa dạng hook giật tít giữ chân 9–15 chữ** (luân phiên giữa tin nóng *"Chính thức..."*, hook thương hiệu *"Khám phá ngay / Cùng khám phá / Khám phá thử..."*, cảnh báo chặn thói quen cũ *"Vứt ngay / Đừng dại..."*, lật sự thật / phản trực giác *"Hóa ra lâu nay / Tưởng bình thường ai dè / Nhìn tưởng đơn giản nhưng..."*, và bắt trend *"Đang rần rần mấy hôm nay... / Thảo nào ai cũng lùng..."*, không dùng `"Chia buồn"`; **thẻ trắng Tầng 1 / `{...}` cũng đồng bộ cụm `"CHÍNH THỨC..."` hoặc từ khóa của hook**) → **Test thật trên tay (câu ngắn 3–9 chữ, không cần nói điểm trừ, giữ tự nhiên không khen lố)** → **Chốt CTA bấm giỏ hàng góc trái mua ngay** (xoay vòng câu chữ tự nhiên, không nói giá số hay từ rẻ/đắt; với món nhỏ có thể ví von nhẹ *"chỉ bằng bữa sáng"*).
- **Thông tin sản phẩm chuẩn (Mặc định tự chạy, chế độ riêng khi cần hỏi):** Mặc định khi người dùng gửi video mà không kèm mô tả, Agent tự xem video và làm thẳng không cần hỏi thêm (chỉ hỏi ngắn **Nhập thông tin sản phẩm** hay **Bỏ qua** khi người dùng bật chế độ hỏi sản phẩm). Khi người dùng cung cấp tên/mô tả sản phẩm (kể cả dán nguyên từ Shopee/TikTok Shop), Agent **bắt buộc dùng đúng tên, chất liệu, công dụng và không gian sử dụng đó làm nguồn chuẩn** (không tự đoán lệch theo hình; tự động lọc bỏ giá tiền, khuyến mãi, link, số điện thoại hoặc từ cấm nếu có), và **BẮT BUỘC ghi rõ tên ngắn gọn của sản phẩm ngay trong Tầng 1 (tiêu đề IN HOA) của thẻ trắng** — tuyệt đối không viết tiêu đề chung chung thiếu tên sản phẩm.
- **Chống lặp kịch bản & Văn nói tự nhiên (Anti-Repeat Policy):** Trước khi viết kịch bản mới, Agent kiểm tra nhanh thư mục `output_videos/<YYYY-MM-DD>/` để **đổi góc mở, đổi cách xưng hô và đổi cách kết** so với video liền trước:
  - **Đa dạng xưng hô (không lặp `"các bác ơi"`):** Xoay vòng tự nhiên giữa *vào thẳng cảnh không xưng hô*, *câu hỏi tò mò ("Ủa sao...", "Có ai từng...")*, *"mọi người / cả nhà"*, *"chị em / anh em"*, *"Ai hay / Nhà nào mà cứ..."*, và thỉnh thoảng mới dùng *"các bác"*. **KHÔNG xưng `"các bạn"` / `"bạn nào"`**.
  - **Nhịp câu tự nhiên (1 câu = 1 ý, 3–9 chữ):** Giữ nhịp thoại khoảng `~3.8 – 4.3 từ/giây` (sau tăng tốc `1.25x–1.3x`). **BẮT BUỘC viết câu ngắn 3–9 chữ** (1 câu = 1 ý duy nhất, **cấm tuyệt đối câu ghép dài trên 12 chữ** kiểu *"..., nhưng..., nên..."*), ngắt nhịp liên tục bằng dấu chấm (`.`, `!`, `?`) để TTS nghỉ hơi tự nhiên như người thật nói chuyện. Cấm văn mẫu AI (*"siêu phẩm", "chân ái", "không thể thiếu", "tính ứng dụng", "hạn chế tình trạng", "nâng tầm", "giải pháp", "cá nhân mình thấy", "dùng khá tiện"*). Video thương mại giữ **tối thiểu `≥ 15s`** (ưu tiên tự hạ tốc độ về `1.04x–1.25x` để đạt `≥ 15s` không cần lặp cảnh).
- **Tách biệt rõ phạm vi Agent và Script Bot (`bot/`):**
  - **Phần dành cho Agent:** `assets/`, `input_videos/`, `output_videos/`.
  - **Phần dành cho Script chạy nền / Telegram Bot (`bot/`):** `bot/telegram_bot.py`, `bot/video_analyzer.py`, `bot/drive_uploader.py`, `bot/.env.example`. Agent **BỎ QUA hoàn toàn thư mục `bot/`** trừ khi người dùng yêu cầu sửa hoặc deploy bot.

---

## 🎬 Quy chuẩn Biên tập & Lách Thuật toán TikTok / Reels / Shorts (Bypass AI & Content ID)

### 1. Cấu trúc Video Hook 3s Vàng (The 3-Second Golden Hook Formula)
- **Trích đoạn Hook 3.2s cao trào lên đầu (0.0s – 3.2s):**
  - **BẮT BUỘC Agent phải xem video trước** (xuất contact sheet 1fps hoặc xem trực tiếp) để tìm **đoạn cao trào / đắt giá nhất ở giữa hoặc cuối video** làm điểm bắt đầu của đoạn Hook 3.2s. **Tuyệt đối KHÔNG lấy mặc định từ giây `0.0`** (tránh trùng fingerprint mở đầu video gốc và giảm Hook Rate).
  - **Lớp Phủ 2 Kênh Chính Thức (Mặc định: Full suốt video):**
    - **Kênh 1 (Mặc định) — `Thien Review` (`assets/templates/mau_1_xanh/`):**
      - Phôi nền `bg_overlay.png` (xanh bản đồ, đã nâng cao chuẩn tầm mắt Bim Beauty), cấu hình `config.json`, tham chiếu `reference_layout.jpg`.
      - **Thẻ trắng cố định (`Y = 1160..1590`, `x = 68..1012`, thoáng đáy ~330px tránh đè Giỏ hàng/Caption TikTok):** nền trắng `#FFFFFF`, viền đen `4px`, bóng đổ 3D xanh `#0CA866`, thanh nhấn góc trên phải và **nhãn vàng `THIEN REVIEW` góc trên trái**.
      - **Typography 2 tầng căn giữa:** Tầng 1 dùng font **`assets/fonts/Anton-Regular.ttf`** (`58px`, IN HOA đậm nổi bật, đặt `{...}` quanh 2–4 từ đinh tô xanh `#06804C`) + Tầng 2 dùng **`assets/fonts/BeVietnamPro-Bold.ttf`** (`34px`, `#111111`), ngăn cách bằng `||`.
    - **Kênh 2 — `Thu Review` (`assets/templates/mau_4_vang_kem/`):**
      - Phôi nền `bg_overlay.png` (vàng kem chuyển mờ + thẻ kem viền vàng bóng sẵn `prebuilt_card: true` + nhãn pill `@Thu Review` góc trên trái + 2 bé chibi gọn 2 góc dưới), cấu hình `config.json`, tham chiếu `reference_layout.jpg`.
      - **Typography 1 khối lớn (`single_block`):** dùng font **`assets/fonts/Anton-Regular.ttf`** (`58px`, màu cam ấm `#E07600`, căn giữa 3–4 dòng cân đối trong vùng an toàn `x = 140..940`, `Y = 1320..1735`, không đè lên `@Thu Review` hay 2 bé chibi). Rất hợp kết hợp chế độ **2 video song song (`split_2`)** hoặc 1 khung thường.
    - **Quy tắc chung cho thẻ (CỐ ĐỊNH vị trí & kích thước):** **Tuyệt đối không co giãn chiều cao hay dịch chuyển bảng theo chữ** — chữ bên trong tự dàn dòng cân bằng, tự thu nhẹ cỡ chữ nếu dài và **luôn căn giữa** trong lòng bảng. (Script `create_hook_overlay.py` chỉ để chạy tay, Agent tự dựng overlay trực tiếp theo đúng mẫu này, không chạy script.)
    - **Tự căn khung hình thông minh (AI Smart Reframe — tránh bị thẻ che sản phẩm):** Agent **nhìn contact sheet 1fps đánh giá vị trí dọc của sản phẩm/chủ thể (`subject_y_pct`, 0.25–0.85)** để đặt tâm sản phẩm về quanh `Y = 600px` phía trên thẻ cố định (Kênh 1 `Y = 1160`, Kênh 2 `Y = 1320`):
      - Chủ thể ở **cao / có đầu người sát mép trên** (`0.30–0.38`): dịch ít `20–100px` (`scale=1120:1992,crop=1080:1500:20:<shift_y>,pad=1080:1920:0:0`) để không cắt đầu.
      - Chủ thể ở **giữa** (`0.42–0.52`): dịch vừa `160–320px`.
      - Chủ thể nằm **thấp gần đáy** (`0.60–0.80`): dịch mạnh `420–680px` kết hợp **zoom nhẹ tự động tối đa `1.12–1.22x`** để kéo sản phẩm trồi lên trên thẻ mà không hở viền đen.
    - **Quy tắc Che Chữ Trung & Logo Nguồn:**
      - **Phụ đề chữ Trung ở nửa dưới (`cn_sub_y_pct` thường `0.75–0.86`):** Giữ điều kiện `cn_sub_y_pct * scale_h - shift_y >= 1220` để dòng chữ Trung nằm **khuất 100% sau thẻ & nền phủ**.
      - **Logo/watermark ở mép trên (`0..6%`, vd Tiểu Hồng Thư/Douyin):** Luôn giữ `shift_y >= round(0.06 * scale_h)` (tối thiểu `~120px`) để cắt bỏ hoàn toàn dải logo trên mép trên.
    - **Thời lượng hiển thị lớp phủ:** **Mặc định là Full suốt video** — lớp phủ hiện xuyên suốt từ đầu đến cuối, không fade out, không biến mất (trừ khi người dùng có yêu cầu khác, ví dụ chỉ hiện **3.2s đầu** với fade out 0.5s từ mốc 2.7s – 3.2s). Agent làm theo mặc định Full này trừ khi người dùng chỉ định khác.
  - **Giọng đọc mặc định cho Agent — Saydi Voice trên trình duyệt (`https://voice.saydi.ai/vi/studio/tts/`):** Khi dùng Agent trực tiếp để dựng video (không chạy script `tts_service.py`), Agent **ưu tiên tự động thao tác qua subagent `browser` trên trang Saydi Voice (`https://voice.saydi.ai/vi/studio/tts/`) đang mở/đăng nhập sẵn** (chọn giọng `THEANH28 - Nữ` hoặc `Ngọc Huyền` nếu có), dán lời thoại (Hook & Thân), tạo giọng đọc và tải file `.mp3` về ghép vào video (không cần API key).
    - **Dự phòng (Fallback):** Nếu Saydi Voice chưa đăng nhập, hết ký tự hoặc lỗi, chuyển sang Vbee Studio (`https://studio.vbee.vn/studio/text-to-speech`, giọng `HN - Ngọc Huyền`), VieNeu-TTS v3 Turbo (`ngọc huyền v1`), hoặc CapCut TTS (`the_anh_28` qua `capcut_tts_api_repo`, không chạy `tts_service.py`). Giọng đọc giữ `volume=1.35`, trộn `amix ... :normalize=0`, chặn rè `alimiter=limit=0.92:level=disabled`.
    - **Quy chuẩn viết thoại thuần Việt chuẩn TTS (tránh đọc ngọng / đọc sang tiếng Anh):** Khi viết lời thoại hook hoặc lời bình luận, dùng **100% tiếng Việt thuần Việt**, tránh chèn từ tiếng Anh (`combo, review, form, size, video, clip, sale, deal, ship, ok...` -> thay bằng tiếng Việt tự nhiên hoặc phiên âm), không viết tắt (`ko, đc, mn, sp, ib`), viết rõ đơn vị (`phần trăm`).
    - **TẮT 100% ÂM THANH GỐC TRONG 3.2S ĐẦU (`volume=0.0`):** Triệt tiêu hoàn toàn hiện tượng chồng tiếng / lẫn tạp âm gốc.
    - **KHÔNG chèn nhạc nền mặc định:** Để sạch chỉ có giọng đọc để người dùng tự thêm nhạc nền/nhạc trend sau khi đăng (chỉ chèn Lo-fi khi người dùng yêu cầu riêng).
- **Phần Video chính (Từ 3.2s trở đi đến hết clip):**
  - **Chuyển cảnh tại mốc 3.2s (`zoomin`) & Nhịp cắt thích ứng ≤ 3s (Adaptive Scene-Aware Cutting):** Tại mốc `3.2s` **bắt buộc dùng `zoomin`** (`0.50s–0.80s`) để tạo cú hút thị giác rõ nét chuyển từ Hook sang Video chính; đồng thời sắp xếp cảnh ngay sau `3.2s` sang góc/cảnh khác (nhà máy, cận cảnh khác hoặc `hflip`) để không lặp lại đúng cảnh Hook. Từ các mốc sau trở đi, Agent đo độ chuyển cảnh của video gốc để xử lý thích ứng:
    - **Đoạn gốc đã chuyển cảnh nhanh (`≤ 3.0s` đầu ra):** giữ nhịp cắt tự nhiên vốn có, không cắt vụn thừa và không zoom thừa.
    - **Đoạn gốc tĩnh / kéo dài quá `3.0s` đầu ra:** **tự động chia nhỏ thành các nhịp `~2.4s–2.8s`** (tuyệt đối không để 1 khung hình đứng yên quá 3s) kết hợp **luân phiên Punch-in nhẹ `+8%` zoom** (tối đa `1.22x`) giữa các đoạn con chẵn/lẻ để mắt người xem thấy rõ nhịp đổi góc dứt khoát mà không zoom lố cận mặt.
    - **Đảo nhẹ thứ tự cảnh thông minh (Smart Scene Reordering):** Với video có **≥ 4 cảnh rời nhau khoe sản phẩm / cận cảnh** (không ràng buộc trình tự trước–sau), **đảo nhẹ từng cặp cụm cảnh nguyên vẹn** (`Cảnh 1 ↔ Cảnh 2`, `Cảnh 3 ↔ Cảnh 4`…) để phá chuỗi thời gian gốc chống quét reup mà không cắt ngược chuyển động bên trong từng cảnh. Với video **quy trình bước làm / trước–sau** (mở hộp → lắp → kết quả, nấu ăn…) hoặc **video quay liền 1 góc tĩnh**, **giữ nguyên chiều thời gian** để tránh ngược mạch.
    - **Kiểu chuyển cảnh phần thân (chuẩn Bim Beauty):** Sau cú `zoomin` tại mốc `3.2s`, phần thân dùng **chủ đạo cắt thẳng (`Hard Cut` `0s`)** dứt khoát giữa các cảnh — bỏ `fade` / `dissolve` mờ và bỏ hiệu ứng trượt/lật rườm rà để hình sạch, thật và render nhanh.
  - **Nhịp dựng bán hàng:** Giữ nhịp nhanh tự nhiên (`1.15x–1.30x`) theo đúng độ dài thật của các clip nguồn (chỉ lặp tối đa 1 đoạn ngắn đảo góc `hflip` nếu thật sự cần khớp vài giây cuối, tuyệt đối không lặp vòng 2–3 lần).
  - **Đồng bộ tốc độ 1.3x để lời bình khớp với hình (Video bán hàng / có thoại):** Video chính chạy **1.3x** và giọng đọc cũng tăng tốc **1.3x** (`atempo=1.3`, áp dụng cho cả giọng hook và giọng bình luận) — cả hai cùng nhanh lên một nhịp nên lời bình vẫn khớp cảnh. Hook giữ 3.2s (giọng hook 1.3x còn ~2.4s, vừa trong khung hook). Với video thường không có thoại bán hàng thì dùng tốc độ **1.2x**.
  - **Lật góc / Cắt cảnh:** Tùy chọn giữ nguyên, lật ngang toàn bộ (`hflip`) trước khi chèn thẻ, hoặc lật trái ↔ phải luân phiên mỗi 4s (`split_flip`) mà không đổi nội dung.
  - **Khung hình 1080 tự nhiên:** Giữ góc rộng thấy trọn vẹn chủ thể/nhân vật, **tuyệt đối KHÔNG zoom cận mặt** quá mức.
  - Bỏ toàn bộ âm thanh gốc (tắt 100% suốt video, `volume=0.0`) và **không chèn nhạc nền mặc định**, chỉ giữ sạch giọng đọc để người dùng tự thêm nhạc sau.
- **Chế độ Thoại Bình Luận Xuyên Suốt:**
  - Agent **xem kỹ từng khung hình trên contact sheet** để viết lời thoại nối tiếp NGAY SAU câu Hook theo đúng phong cách **Hook mạnh + Thân kể chuyện Bim Beauty** ở trên (phần thân không lặp lại ý hook, **mắt thấy cảnh nào nói đúng cảnh đó**, không bịa chi tiết không có trên hình):
    - **Viết Lại Nhẹ Theo Thoại Gốc (Light Rewrite):** Khi video nguồn đã có sẵn lời thoại hay và người dùng yêu cầu viết lại nhẹ, Agent nghe/bóc lại thoại gốc rồi **paraphrase nhẹ ~20–30% từ ngữ/cách diễn đạt** để tránh trùng lặp, **giữ nguyên cấu trúc và nhịp độ của bản gốc**.
  - Canh độ dài lời bình **vừa vặn với phần thân clip** (`~3.8 – 4.3 từ/giây` sau tăng tốc `1.25x–1.30x`), luôn tắt toàn bộ tiếng gốc (`volume=0.0`).

### 2. Xử lý Thị giác & Khung hình (Visual Anti-Detection)
- **Bộ lọc màu Đen mờ (`dark_matte` — MẶC ĐỊNH cho Agent, bản gốc `445beae` tối lì + lớp phủ đen 5% chống quét thị giác):**
  ```
  eq=contrast=1.08:brightness=-0.03:saturation=0.92:gamma=0.94,
  colorbalance=rs=-0.02:gs=-0.02:bs=0.01:rm=-0.02:gm=-0.02:bm=0.01,
  drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.05:t=fill,
  unsharp=lx=3:ly=3:la=0.50,
  vignette=PI/12
  ```
  - Lớp phủ đen than mờ **5%** (`#0B0E14@0.05`) kết hợp `unsharp` làm nét vi sợi và `vignette=PI/12` nhẹ.
  - **Tùy chọn màu Sáng tự nhiên (`natural_warm` — khi người dùng yêu cầu sáng trong):** `eq=contrast=1.05:brightness=0.048:saturation=1.13:gamma=1.02,colorbalance=rs=-0.004:gs=0.006:bs=0.010:rm=0.004:gm=0.006:bm=0.004,unsharp=lx=3:ly=3:la=0.50,vignette=PI/12`.
- **Phủ hạt Film Grain vi lượng (`noise filter`):** Áp dụng hạt nhiễu động siêu mịn (`noise=alls=4:allf=t+u`) trên từng khung hình.
- **Tăng tốc video & đồng bộ nhịp:**
  - **Video bán hàng / có thoại bình luận:** Đồng bộ video chính và giọng đọc ở **1.3x** (`setpts=PTS/1.3` kết hợp `atempo=1.3`).
  - **Video thường (không thoại bán hàng):** Tăng tốc **1.2x** (`setpts=PTS/1.2` kết hợp `rubberband=tempo=1.2`) để giữ nhịp nhanh gọn và làm đứt gãy 100% chuỗi so khớp chuyển động.
- **Chuẩn hóa khung hình & Metadata:** Resample **30 FPS** (`fps=30` đặt ngay đầu chuỗi lọc trước các filter nặng và `-r 30` ở đầu ra), xóa sạch 100% metadata container, chapter và chữ ký phần mềm (`-map_metadata -1 -map_chapters -1 -fflags +bitexact -flags:v +bitexact -flags:a +bitexact`).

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
- **Chế độ phụ: 2 video song song (`split_2` — khi người dùng yêu cầu chia đôi màn hình):**
  - Nửa trên (`Y = 0..1310`) chia đôi dọc thành 2 ô **`539×1310`** chạy song song Trái | Phải (ngăn cách rãnh mảnh `2px` `#0B0E14`, `hstack`, `pad=1080:1920:0:0:color=#0B0E14`) bên trên thẻ trắng cố định `Y = 1310..1690`.
  - Nếu có 2+ clip: ô trái chạy clip 1, ô phải chạy clip 2. Nếu chỉ có 1 clip: ô trái chạy nửa đầu, ô phải chạy nửa sau (cao trào) kèm `hflip` để không trùng khung.
  - Áp dụng đồng bộ `natural_warm`, `noise=alls=4:allf=t+u`, `30 FPS`, `yuv420p`, `1.3x` + pitch `+4.5%`, tắt 100% tiếng gốc và che chữ Trung/logo tương tự chế độ thường. (Script tách riêng tại `split_screen_renderer.py`.)
