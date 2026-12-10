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
- **Phong cách kịch bản Hook 3s Mạnh + Thân Kể chuyện đời thường kiểu Bim Beauty (Mặc định) & Review 6 nhịp (Tùy chọn):** Khi người dùng **tự nhập/cung cấp sẵn kịch bản**, Agent **ưu tiên làm theo đúng kịch bản và ý đồ của người dùng** (linh hoạt điều chỉnh nhịp cắt ghép, độ dài clip và lời đọc khớp với kịch bản đó). Khi người dùng không đưa kịch bản sẵn, **mặc định kết hợp "Hook 3s chặn lướt CỰC MẠNH + Thân kể chuyện đảo ngược 4 nhịp kiểu Bim Beauty"**: **(0) Hook 3s đầu (9–15 từ) PHẢI mạnh, sắc, có lực chặn lướt** (quay xe phản trực giác, gãi đúng chỗ bực nhất, câu hỏi tò mò gắt ngay cảnh đang chiếu, hoặc so sánh giật mình — tuyệt đối không mở hiền lành/chung chung) → **(1) Hạ giọng kể chuyện, khoe gọn cảm giác dùng thật** → **(2) Quay về "Chuyện hồi trước" kéo đồng cảm** (*"Hồi trước mình cứ phải... đúng không?"*) → **(3) Lật kèo chỉ thẳng 1–2 chi tiết nhìn thấy thật trên hình** (*"Nhưng mà em này thì khác nha, nhờ có cái... như thế này nè..."*, TUYỆT ĐỐI không liệt kê thông số khô khan kiểu Shopee) → **(4) Chốt cực mềm bằng cảm giác gọn/nhàn hơn hẳn** (không hối mua, không ép mọi video đều phải gắn cụm cứng *"ghé góc trái"*). Chỉ chuyển sang khung bán hàng 6 nhịp trực diện khi người dùng chọn chế độ Review trực diện:
- **Thông tin sản phẩm chuẩn (Mặc định tự chạy, chế độ riêng khi cần hỏi):** Mặc định khi người dùng gửi video mà không kèm mô tả, Agent tự xem video và làm thẳng không cần hỏi thêm (chỉ hỏi ngắn **Nhập thông tin sản phẩm** hay **Bỏ qua** khi người dùng bật chế độ hỏi sản phẩm). Khi người dùng cung cấp tên/mô tả sản phẩm (kể cả dán nguyên từ Shopee/TikTok Shop), Agent **bắt buộc dùng đúng tên, chất liệu, công dụng và không gian sử dụng đó làm nguồn chuẩn** (không tự đoán lệch theo hình; tự động lọc bỏ giá tiền, khuyến mãi, link, số điện thoại hoặc từ cấm nếu có), và **BẮT BUỘC ghi rõ tên ngắn gọn của sản phẩm ngay trong Tầng 1 (tiêu đề IN HOA) của thẻ trắng** — tuyệt đối không viết tiêu đề chung chung thiếu tên sản phẩm.
- **Chống lặp kịch bản giữa các video (Anti-Repeat Policy):** Trước khi viết kịch bản mới, Agent kiểm tra nhanh thư mục `output_videos/<YYYY-MM-DD>/` (các video vừa xuất cùng ngày) để **bắt buộc đổi góc kể, đổi vai người nói, đổi kiểu thẻ và đổi cách chốt CTA** — tuyệt đối không lặp cấu trúc của video liền trước.
  - **Hook 3s đầu tự nhiên & Đa dạng sắc thái (không lặp "các bác ơi"):** Xoay vòng tự nhiên 6 kiểu mở đầu/xưng hô: *(1) Vào thẳng vấn đề/cảnh đang chiếu KHÔNG gọi xưng hô*, *(2) Mở bằng câu hỏi khơi tò mò ("Ủa sao...", "Có ai từng...")*, *(3) Gọi "mọi người / cả nhà"*, *(4) Gọi "chị em / anh em"*, *(5) Gọi thẳng tệp ("Ai hay...", "Nhà nào mà cứ...")*, *(6) Thỉnh thoảng mới gọi "các bác" (tối đa 1/5–1/6 video, tuyệt đối không lặp "các bác ơi" ở 2 video liên tiếp)*. Kết hợp gọi sản phẩm thân mật (*"em này / ẻm / cái này nè"*). **Tuyệt đối không rập khuôn mãi một công thức mở đầu** (*"Bỏ ngay..."*, *"Đừng để..."*, *"Càng... càng..."*); hãy xoay vòng tự nhiên giữa **6 hướng mở đầu theo ý đồ & ngữ cảnh clip**:
    1. *Dứt khoát bỏ cách cũ bất tiện* (khuyên thẳng theo đúng đồ, linh hoạt câu chữ).
    2. *Cảnh báo rủi ro / bất tiện thật* (nhắc khéo như người nhà).
    3. *Tò mò / Quay xe từ hình ảnh* (*"Nhìn cứ tưởng..."*, *"Lúc đầu cũng nghi..."*).
    4. *Soi đúng 1 chi tiết ăn tiền* đang chiếu ở 3s đầu (*"Ăn nhau đúng ở cái chỗ..."*).
    5. *Đồng cảm đúng tệp đang khổ sở* (*"Bác nào hay..."*, *"Nhà nào mà cứ..."*).
    6. *Khoe mẹo mới tìm ra* (*"Giờ mới biết có kiểu..."*, *"Biết sớm đỡ khổ..."*).
    Kết hợp **4 vai người nói (Persona)**: *chị bán hàng thân thiện hào hứng, bạn thân mách mẹo nhà cửa, người nói thẳng dứt khoát, chị gái nhắc người nhà*. Không chào hỏi sáo, không đọc tên danh mục sản phẩm khô khan.
  - **Cấu trúc lời thoại 6 nhịp (gộp nhịp linh hoạt cho clip ngắn <16s, KHÔNG bỏ Demo và Chốt):**
    1. **Hook 0–3s:** Gọi tệp + đánh trúng nỗi đau/cảnh báo mạnh + bác bỏ thói quen/đồ cũ.
    2. **Xoáy nỗi đau (1 câu cụ thể):** Nói rõ vì sao cách cũ bất tiện, mất vệ sinh, tốn công hoặc càng làm càng tệ.
    3. **Giới thiệu sản phẩm thân mật:** Chuyển sang *"em này / ẻm"* và đặt đối lập trực tiếp với đồ cũ.
    4. **2–3 lợi ích + Demo + So sánh cũ–mới:** Bám sát thao tác đang chiếu trên hình (*"Bình thường đồ cũ nhớt nhớt, còn em này nhàn hơn hẳn"*), nói rõ dùng được cho những chỗ nào.
    5. **Cách dùng đơn giản + 1 lưu ý thực tế** *(nếu clip có cảnh thao tác/sử dụng)*: *"Cách dùng cực kỳ đơn giản, chỉ cần..."* + 1 mẹo nhỏ thấy thật trên clip (không tự bịa).
    6. **Độ bền / dùng được lâu** *(nếu thấy trên clip, KHÔNG nhắc giá)* **+ Chốt CTA gọi đúng tệp:** Luân phiên **4 kiểu chốt tự nhiên** (gọi đúng tệp + nhu cầu rồi chỉ góc trái, gọi tệp rủ lấy luôn không nhắc giá, gợi ý chọn phân loại/màu/cỡ, gắn CTA theo đúng tình huống vừa kể). Tuyệt đối không chép các câu giá/khuyến mãi/sáo ngữ kiểu *"15k", "giá hời", "chân ái", "kẻo lát về giá"*.
  - **Nhịp câu co giãn tự nhiên (Burstiness) & Nối liền một hơi:** Giữ nhịp thoại khoảng `~3.8 – 4.3 từ/giây` (sau khi tăng tốc `1.3x`) và **chừa 1–2 nhịp thở ngắn `0.2–0.4s`** ở cảnh cận đẹp thay vì đọc kín không ngớt. Câu dài ngắn đan xen linh hoạt: câu ngắn `3–6 từ` để nhấn nhịp (*"Nhàn hơn hẳn luôn."*, *"Nhìn kỹ đoạn này nè."*) xen với câu kể `10–16 từ` trôi chảy, dùng từ nối khẩu ngữ (*"nhưng mà", "bình thường", "nói thiệt", "cái hay là"*), **tuyệt đối KHÔNG chia đều câu 8–12 từ máy móc**, **KHÔNG xưng `"các bạn"` / `"bạn nào"`** (ưu tiên `"các bác / bác nào"`, `"mọi người"`, `"cả nhà"`, `"chị em / anh em"`), và **KHÔNG lặp lại ý Hook ở câu đầu phần thân**. Cấm văn mẫu AI (*"siêu phẩm", "chân ái", "không thể thiếu", "tính ứng dụng", "hạn chế tình trạng", "nâng tầm", "giải pháp", "cá nhân mình thấy", "dùng khá tiện", "hỗ trợ..."*). Video thương mại giữ **tối thiểu `≥ 15s`** (ưu tiên tự hạ tốc độ về `1.04x–1.25x` để đạt `≥ 15s` không cần lặp cảnh).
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
      - Phôi nền `bg_overlay.png` (vàng kem chuyển mờ + thẻ kem viền vàng bóng sẵn `prebuilt_card: true` + nhãn pill `@Thu Review` góc trên trái + 2 bé chibi gọn 2 góc dưới, đã nâng cao chuẩn Bim Beauty), cấu hình `config.json`, tham chiếu `reference_layout.jpg`.
      - **Typography 1 khối lớn (`single_block`):** dùng font **`assets/fonts/Anton-Regular.ttf`** (`58px`, màu cam ấm `#E07600`, căn giữa 3–4 dòng cân đối trong vùng an toàn `x = 140..940`, `Y = 1170..1585`, thoáng đáy ~335px, không đè lên `@Thu Review` hay 2 bé chibi). Rất hợp kết hợp chế độ **2 video song song (`split_2`)** hoặc 1 khung thường.
    - **Quy tắc chung cho thẻ (CỐ ĐỊNH vị trí & kích thước):** **Tuyệt đối không co giãn chiều cao hay dịch chuyển bảng theo chữ** — chữ bên trong tự dàn dòng cân bằng, tự thu nhẹ cỡ chữ nếu dài và **luôn căn giữa** trong lòng bảng. (Script `create_hook_overlay.py` chỉ để chạy tay, Agent tự dựng overlay trực tiếp theo đúng mẫu này, không chạy script.)
    - **Tự căn khung hình thông minh (AI Smart Reframe — tránh bị thẻ che sản phẩm):** Thay vì khóa cứng 1 mức dịch `160px`, Agent **nhìn contact sheet 1fps đánh giá vị trí dọc của sản phẩm/chủ thể (`subject_y_pct`, 0.25–0.85)** để đặt tâm sản phẩm về quanh `Y = 640px` phía trên thẻ trắng cố định `Y = 1310`:
      - Chủ thể ở **cao / có đầu người sát mép trên** (`0.30–0.38`): dịch ít `20–100px` (`scale=1120:1991,crop=1080:1500:20:<shift_y>,pad=1080:1920:0:0`) để không cắt đầu.
      - Chủ thể ở **giữa** (`0.42–0.52`): dịch vừa `160–320px`.
      - Chủ thể nằm **thấp gần đáy** (`0.60–0.80`): dịch mạnh `420–680px` kết hợp **zoom nhẹ tự động tối đa `1.12–1.22x`** (`scale=round(1120*z):round(1991*z)`) để kéo sản phẩm trồi hẳn lên trên thẻ trắng mà **không hở viền đen** và không zoom cận mặt quá đà. Có thể đổi `shift_y` riêng cho từng cảnh cắt (cảnh người cao vs cảnh sản phẩm đặt thấp dưới bàn).
    - **Quy tắc Che Chữ Trung & Logo Nguồn (khi video có phụ đề/watermark Trung Quốc):**
      - **Phụ đề chữ Trung ở nửa dưới (`cn_sub_y_pct` thường `0.75–0.86`):** Tuyệt đối KHÔNG kéo `shift_y` quá cao khiến chữ Trung trồi lên trên mép thẻ trắng (`Y = 1310`) hoặc lọt vào vùng mờ `1160..1310`. Giữ điều kiện `cn_sub_y_pct * scale_h - shift_y >= 1340` để toàn bộ dòng chữ Trung nằm **khuất 100% sau thẻ trắng & nền xanh**. Nếu sản phẩm cũng nằm thấp khiến `shift_y` bị kẹt, **zoom nhẹ lên `1.12–1.22x`** (`scale_h` tăng lên) để đẩy dòng chữ Trung xuống sâu dưới `Y = 1340` mà sản phẩm vẫn nằm cao thoáng.
      - **Logo/watermark ở mép trên (`0..6%`, vd Tiểu Hồng Thư/Douyin):** Luôn giữ `shift_y >= round(0.06 * scale_h)` (tối thiểu `~120px`) để cắt bỏ hoàn toàn dải logo trên mép trên. Nếu có chữ dán nhỏ lơ lửng ở góc/đầu clip thừa thì cắt bỏ đoạn đầu đó.
    - **Typography (2 tầng căn giữa tự nhiên, đa dạng sắc thái):** Font `assets/fonts/BeVietnamPro-Bold.ttf` căn giữa bên trong bảng trắng: **Tầng 1** là tiêu đề IN HOA nổi bật (`50px`, 5–9 từ, 1–2 dòng, đặt `{...}` quanh 2–4 từ đinh để tô xanh nhấn `#06804C` trên nền chữ đen tạo tương phản), cách `22px` xuống **Tầng 2** là câu văn nói tự nhiên (`34px`, 2–3 dòng ngắn `12–20 từ`, chữ đen `#111111`) để **so sánh trực tiếp cách cũ với sản phẩm mới, giải thích điều bất ngờ hoặc nêu rõ lợi ích** — **tuyệt đối không lặp lại ý Tầng 1 kiểu tờ rơi thông số**, ngăn cách 2 tầng bằng `||` (không ghi giá tiền, không từ cấm). **Luân phiên 4 sắc thái thẻ** (*cảnh báo/so sánh cũ–mới*, *khơi tò mò quay xe*, *soi chi tiết đinh*, *đánh đúng nỗi phiền của tệp khách*) — không ép khuôn chữ cứng nhắc, **bắt buộc chia dòng cân bằng độ rộng** cho cả 2 tầng để **không rớt 1–2 từ cụt lủn xuống dòng cuối**, và giữ đáy thẻ + bóng 3D không vượt quá `Y = 1730` (tự đẩy nhẹ lên trên nếu dài) để không đè caption TikTok. (Script `create_hook_overlay.py` chỉ để chạy tay, Agent tự dựng overlay trực tiếp theo đúng mẫu này, không chạy script.)
    - **Thời lượng hiển thị lớp phủ:** **Mặc định là Full suốt video** — lớp phủ hiện xuyên suốt từ đầu đến cuối, không fade out, không biến mất (trừ khi người dùng có yêu cầu khác, ví dụ chỉ hiện **3.2s đầu** với fade out 0.5s từ mốc 2.7s – 3.2s). Agent làm theo mặc định Full này trừ khi người dùng chỉ định khác.
  - **Giọng đọc mặc định — ngọc huyền v1:** Từ giờ Agent dùng giọng **ngọc huyền v1** cho mọi video (VieNeu-TTS v3 Turbo, ref `~/workspace/vieneu-tts/cloned-voices/voicenote-20261203/ref-b.wav` 4,78s, 48kHz; ở v3 Turbo `infer()` không dùng `ref_text`, chỉ `ref_audio` quyết định giọng; chạy với `HF_HUB_DISABLE_XET=1`). Đây KHÔNG phải preset Ngọc Huyền OmniVoice cũ (đã xóa cùng VoiceStudio). Giọng đọc to, dứt khoát: giọng `volume=1.35`, trộn bằng `amix ... :normalize=0` (không để `amix` tự chia nhỏ âm lượng) rồi chặn rè bằng `alimiter=limit=0.92:level=disabled` — to rõ trên loa điện thoại mà không vỡ tiếng.
    - Chỉ dùng CapCut TTS (`the_anh_28`) khi người dùng yêu cầu riêng dùng CapCut, hoặc khi Agent không tự tạo được giọng. Đây là lựa chọn dự phòng, không phải bắt buộc, và Agent cũng không chạy script `tts_service.py` để gọi nó.
    - **Quy chuẩn viết thoại thuần Việt chuẩn TTS (tránh đọc ngọng / đọc sang tiếng Anh):** Khi viết lời thoại hook hoặc lời bình luận, dùng **100% tiếng Việt thuần Việt**, tránh chèn từ tiếng Anh (`combo, review, form, size, video, clip, sale, deal, ship, ok...` -> thay bằng tiếng Việt tự nhiên hoặc phiên âm), không viết tắt (`ko, đc, mn, sp, ib`), viết rõ đơn vị (`phần trăm`).
    - **TẮT 100% ÂM THANH GỐC TRONG 3.2S ĐẦU (`volume=0.0`):** Triệt tiêu hoàn toàn hiện tượng chồng tiếng / lẫn tạp âm gốc.
    - **KHÔNG chèn nhạc nền mặc định:** Để sạch chỉ có giọng đọc để người dùng tự thêm nhạc nền/nhạc trend sau khi đăng (chỉ chèn Lo-fi khi người dùng yêu cầu riêng).
- **Phần Video chính (Từ 3.2s trở đi đến hết clip):**
  - **Chuyển cảnh tại mốc 3.2s (`zoomin`) & Nhịp cắt thích ứng ≤ 3s (Adaptive Scene-Aware Cutting):** Tại mốc `3.2s` **bắt buộc dùng `zoomin`** (`0.50s–0.80s`) để tạo cú hút thị giác rõ nét chuyển từ Hook sang Video chính; đồng thời sắp xếp cảnh ngay sau `3.2s` sang góc/cảnh khác (nhà máy, cận cảnh khác hoặc `hflip`) để không lặp lại đúng cảnh Hook. Từ các mốc sau trở đi, Agent đo độ chuyển cảnh của video gốc để xử lý thích ứng:
    - **Đoạn gốc đã chuyển cảnh nhanh (`≤ 3.0s` đầu ra):** giữ nhịp cắt tự nhiên vốn có, không cắt vụn thừa và không zoom thừa.
    - **Đoạn gốc tĩnh / kéo dài quá `3.0s` đầu ra:** **tự động chia nhỏ thành các nhịp `~2.4s–2.8s`** (tuyệt đối không để 1 khung hình đứng yên quá 3s) kết hợp **luân phiên Punch-in nhẹ `+8%` zoom** (tối đa `1.22x`) giữa các đoạn con chẵn/lẻ để mắt người xem thấy rõ nhịp đổi góc dứt khoát mà không zoom lố cận mặt.
    - **Đảo nhẹ thứ tự cảnh thông minh (Smart Scene Reordering):** Với video có **≥ 4 cảnh rời nhau khoe sản phẩm / cận cảnh** (không ràng buộc trình tự trước–sau), **đảo nhẹ từng cặp cụm cảnh nguyên vẹn** (`Cảnh 1 ↔ Cảnh 2`, `Cảnh 3 ↔ Cảnh 4`…) để phá chuỗi thời gian gốc chống quét reup mà không cắt ngược chuyển động bên trong từng cảnh. Với video **quy trình bước làm / trước–sau** (mở hộp → lắp → kết quả, nấu ăn…) hoặc **video quay liền 1 góc tĩnh**, **giữ nguyên chiều thời gian** để tránh ngược mạch.
    - Chỉ dùng **3 kiểu chuyển cảnh sạch, chuyên nghiệp**: **cắt thẳng (`Hard Cut` `0s`)**, **mờ chéo nhanh (`dissolve` / `fade` `0.25s–0.30s`)**, và **`zoomin` nhanh (`0.35s`)** ở các cú chuyển ý lớn — không dùng hiệu ứng trượt/lật rườm rà và không lặp lại cùng một hiệu ứng liên tiếp.
  - **Nhịp dựng bán hàng:** Giữ nhịp nhanh tự nhiên (`1.15x–1.30x`) theo đúng độ dài thật của các clip nguồn (chỉ lặp tối đa 1 đoạn ngắn đảo góc `hflip` nếu thật sự cần khớp vài giây cuối, tuyệt đối không lặp vòng 2–3 lần).
  - **Đồng bộ tốc độ 1.3x để lời bình khớp với hình (Video bán hàng / có thoại):** Video chính chạy **1.3x** và giọng đọc cũng tăng tốc **1.3x** (`atempo=1.3`, áp dụng cho cả giọng hook và giọng bình luận) — cả hai cùng nhanh lên một nhịp nên lời bình vẫn khớp cảnh. Hook giữ 3.2s (giọng hook 1.3x còn ~2.4s, vừa trong khung hook). Với video thường không có thoại bán hàng thì dùng tốc độ **1.2x**.
  - **Lật góc / Cắt cảnh:** Tùy chọn giữ nguyên, lật ngang toàn bộ (`hflip`) trước khi chèn thẻ, hoặc lật trái ↔ phải luân phiên mỗi 4s (`split_flip`) mà không đổi nội dung.
  - **Khung hình 1080 tự nhiên:** Giữ góc rộng thấy trọn vẹn chủ thể/nhân vật, **tuyệt đối KHÔNG zoom cận mặt** quá mức.
  - Bỏ toàn bộ âm thanh gốc (tắt 100% suốt video, `volume=0.0`) và **không chèn nhạc nền mặc định**, chỉ giữ sạch giọng đọc để người dùng tự thêm nhạc sau.
- **Chế độ Thoại Bình Luận Xuyên Suốt:**
  - Khi người dùng yêu cầu bình luận / lồng tiếng từ đầu đến cuối video, Agent **xem kỹ từng khung hình trên contact sheet** để viết lời thoại như một hơi buôn chuyện tự nhiên nối tiếp NGAY SAU câu Hook (phần thân không lặp lại ý hook, **mắt thấy cảnh nào nói đúng cảnh đó**, không bịa "hiểu nhầm" hay "mẹo bảo quản" nếu clip không có):
    - **Phân tích bán hàng trước khi viết (bắt buộc):** Xác định rõ *món đồ là gì, ai cần nhất, nỗi phiền nào nó giải quyết, 1–3 điểm bán chứng minh được bằng hình (kèm mốc giây), và 1 chi tiết tạo tin tưởng*. Thẻ, hook và lời thoại đều dựa trên phân tích này.
    - **Khung bán hàng TikTok Shop 6 nhịp (kể tự nhiên, không gạch đầu dòng):** *(1) Hook cảnh báo + gọi đúng tệp & bác bỏ cách cũ* → *(2) Xoáy nỗi đau 1 câu cụ thể* → *(3) Giới thiệu "em này / ẻm"* → *(4) Demo 2–3 lợi ích & so sánh cũ–mới đúng hình* → *(5) Cách dùng đơn giản + 1 lưu ý thực tế (nếu clip có)* → *(6) Độ bền/dùng lâu (không nói giá) + Chốt CTA gọi đúng tệp*. Clip ngắn (<16s) được gộp nhịp (2)+(3) và bỏ (5) nếu clip không có thao tác, nhưng **không bao giờ bỏ Demo và Chốt**.
    - **Viết Lại Nhẹ Theo Thoại Gốc (Light Rewrite):** Khi video nguồn đã có sẵn lời thoại hay, Agent nghe/bóc lại thoại gốc rồi **paraphrase nhẹ ~20–30% từ ngữ/cách diễn đạt** để tránh trùng lặp, **giữ nguyên cấu trúc, thứ tự ý và nhịp độ của bản gốc** (không tự ý bịa thêm hay đổi mạch chuyện).
  - Canh độ dài lời bình **vừa vặn với phần thân clip** (`~3.8 – 4.3 từ/giây` sau khi tăng tốc `1.30x`, chừa vài nhịp thở `0.2–0.4s` ở cảnh đẹp để không bị ngộp) và **luân phiên 4 kiểu kết/CTA gọi tệp tự nhiên** (gọi tệp + nhu cầu chỉ góc trái, gọi tệp rủ lấy luôn không nhắc giá, chọn phân loại/cỡ, gắn theo tình huống vừa kể). Luôn tắt toàn bộ tiếng gốc (`volume=0.0`).

### 2. Xử lý Thị giác & Khung hình (Visual Anti-Detection)
- **Bộ lọc màu Đen mờ (`dark_matte` — MẶC ĐỊNH cho Agent, tối lì nhẹ + lớp phủ đen 4% chống quét thị giác):**
  ```
  eq=contrast=1.04:brightness=-0.005:saturation=0.97:gamma=0.99,
  colorbalance=rs=-0.01:gs=-0.01:bs=0.008:rm=-0.01:gm=-0.01:bm=0.008,
  drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.04:t=fill,
  unsharp=lx=3:ly=3:la=0.50,
  vignette=PI/12
  ```
  - Lớp phủ đen than mờ **4%** (`#0B0E14@0.04`) kết hợp `unsharp` làm nét vi sợi và `vignette=PI/12` nhẹ.
  - **Tùy chọn màu Sáng tự nhiên (`natural_warm` — khi người dùng yêu cầu sáng trong):** `eq=contrast=1.05:brightness=0.048:saturation=1.13:gamma=1.02,colorbalance=rs=-0.004:gs=0.006:bs=0.010:rm=0.004:gm=0.006:bm=0.004,unsharp=lx=3:ly=3:la=0.50,vignette=PI/12`.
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
- **Chế độ phụ: 2 video song song (`split_2` — khi người dùng yêu cầu chia đôi màn hình):**
  - Nửa trên (`Y = 0..1310`) chia đôi dọc thành 2 ô **`539×1310`** chạy song song Trái | Phải (ngăn cách rãnh mảnh `2px` `#0B0E14`, `hstack`, `pad=1080:1920:0:0:color=#0B0E14`) bên trên thẻ trắng cố định `Y = 1310..1690`.
  - Nếu có 2+ clip: ô trái chạy clip 1, ô phải chạy clip 2. Nếu chỉ có 1 clip: ô trái chạy nửa đầu, ô phải chạy nửa sau (cao trào) kèm `hflip` để không trùng khung.
  - Áp dụng đồng bộ `natural_warm`, `noise=alls=4:allf=t+u`, `30 FPS`, `yuv420p`, `1.3x` + pitch `+4.5%`, tắt 100% tiếng gốc và che chữ Trung/logo tương tự chế độ thường. (Script tách riêng tại `split_screen_renderer.py`.)
