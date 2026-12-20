# Quy tắc làm việc trong editbancontent

## Phạm vi

- Mỗi repo có bộ nhớ, quy tắc và cấu hình riêng. Chỉ lưu chúng trong workspace này, tuyệt đối không ghi vào bộ nhớ chung như `~/.gemini/config/`.
- Không sửa, ghi đè hoặc xóa `SKILL.md` hay tài liệu hướng dẫn skill khi chưa có yêu cầu rõ ràng của người dùng.
- Agent không chạy bất kỳ script nào. Các script ở thư mục gốc dành cho người dùng chạy tay hoặc cho Bot. Khi dựng trực tiếp, Agent tự xem nguồn, viết lời, tạo giọng, dựng lớp phủ và xử lý video bằng công cụ trực tiếp.
- Agent chỉ dùng `assets/`, `input_videos/` và `output_videos/` cho tác vụ dựng. Bỏ qua `bot/` trừ khi người dùng yêu cầu làm việc với Bot. Telegram Bot chạy độc lập với cấu hình, giọng và màu riêng.

## Khi dựng video

Đọc [quy trình biên tập trong repo](.agents/skills/auto-video-editor/SKILL.md) để chọn cảnh, viết thoại, căn thẻ, tạo giọng và xuất file. Nếu tài liệu khác nhau, ưu tiên yêu cầu trực tiếp của người dùng, sau đó đến quy tắc tại đây.

1. Xem toàn bộ video trước khi dựng. Tự xử lý khi thiếu mô tả. Chỉ hỏi **Nhập thông tin sản phẩm** hay **Bỏ qua** khi người dùng bật chế độ hỏi.
2. Lấy tên, chất liệu, công dụng và không gian sử dụng từ thông tin người dùng cung cấp. Nếu có kịch bản sẵn, giữ đúng lời và ý đồ, điều chỉnh nhịp dựng theo kịch bản. Đừng thêm một câu mở đầu khác.
3. Ưu tiên cảnh chứng minh công dụng. **Mặc định là có cắt nhanh** phần thân linh hoạt `1.5–2.2s`/cảnh (tự chọn biến thiên tự nhiên theo lúc đổi góc/xong thao tác — không cắt đều tăm tắp, không cắt bừa giữa thao tác), sao cho câu nào nói tới đâu hình hiện đúng cảnh hay nhất tới đó. Nếu người dùng bảo **không cần cắt** (hoặc tắt cắt nhanh), giữ nguyên cảnh gốc không cắt vụn (hoặc nhịp tự nhiên `2.5–4.5s`/cảnh nếu chỉ giảm nhịp); đảo cặp cảnh và giữ mạch thao tác, không lặp cảnh để đạt chỉ tiêu thời lượng.
   - **Tự căn chỉnh độ dài theo chất liệu hay (không ép giây, không độn thoại):**
     - **Ưu tiên chất lượng hơn độ dài cố định:** chỉ chọn các cảnh thật sự đắt giá (mở hộp gọn, cận chất liệu/tính năng, thao tác thực tế, kết quả rõ), cắt bỏ đoạn chết/lặp/nhòa.
     - **Độ dài linh hoạt theo nội dung:** món đơn giản ít góc thì **14–18 giây** gọn gàng; món nhiều tính năng/màu/bối cảnh (2–3 nguồn clip phong phú) có thể **19–26 giây** để khoe trọn điểm ăn tiền — tuyệt đối không nhồi chữ thừa chỉ để kéo đủ giây.
     - **Khớp lời sau tăng tốc:** luôn tính độ dài thực sau `silenceremove` (bước 1) + `atempo=1.32` (video kể chuyện/lãng mạn `atempo=1.28`), giữ nhịp cắt cảnh **1.5–2.2s/cảnh** sao cho câu nào nói tới đâu hình hiện đúng cảnh hay nhất tới đó.
   - **Quy tắc lật ngang (`hflip`):** Đảo nguồn và **lật ngang (`hflip`) xen kẽ từng cảnh**, nhưng **giữ nguyên chiều** các cảnh cận chữ thương hiệu, bao bì, bàn phím hoặc đồng hồ; cũng giữ nguyên khi người dùng yêu cầu hoặc cảnh phụ thuộc thứ tự thao tác.
   - **Chống trùng lặp hình ảnh (nửa trên `y = 0–925 px`):** Khi có 2–3 video nguồn, **chia đều và xen kẽ cảnh từ các nguồn**, tránh dồn quá 50–60% thời lượng vào 1 nguồn duy nhất; biến thiên nhẹ mức zoom (`1.04×–1.18×`) và góc/tốc độ khác nhau giữa các cảnh liên tiếp để phá bố cục tĩnh; nếu có cảnh thay thế sạch hơn, ưu tiên né các cảnh có vật thể nền hoặc logo/tranh thương hiệu bên thứ ba quá nổi bật.
4. Khi tự viết lời, chọn một trong hai phong cách theo yêu cầu.
   - **Review sản phẩm và quảng cáo** là mặc định theo **Form PAS + Soft CTA** (`14–26s` linh hoạt theo chất liệu — `14–18s` cho món đơn giản, `19–26s` cho món nhiều tính năng/bối cảnh — gồm 5 nhịp khớp cảnh: Hook tình huống/nỗi đau `< 3s` → Giải pháp ngắn `2s` → Demo 2–3 tính năng cốt lõi `5–13s` → Ngữ cảnh dùng & lợi ích cảm xúc `2–3s` → Kết câu hỏi mềm / Soft CTA `2–3s`). Phiên âm số và đơn vị bằng chữ để TTS đọc tự nhiên; tránh từ giá/khuyến mãi và từ sáo rỗng. Không tự nhận đã thử hoặc bịa độ phổ biến.
   - **CTA mặc định là Soft CTA** (câu hỏi vui/gợi đồng cảm hoặc tò mò ở nhịp 5, tránh thúc ép mua hàng lộ liễu). **Chỉ thay nhịp 5 bằng CTA mời bấm giỏ hàng góc trái** (dành 2–4 giây cuối, giữ sản phẩm rõ trên hình) khi người dùng có yêu cầu chốt giỏ hàng trực tiếp. Không thêm lần nữa khi đã có CTA, khi người dùng yêu cầu bỏ CTA hoặc khi phải giữ nguyên kịch bản hay bản thu có sẵn.
   - Với `auto_hook_editor.py`, lời tự soạn qua `--commentary` mặc định có CTA. Dùng `--cta-text` để chọn câu riêng, `--no-cta` để giữ nguyên lời hoặc `--content-mode news` cho tin tức. File `--commentary-audio` phải có sẵn phần kết mong muốn.
   - **Tin tức** nêu sự việc chính ngay đầu, tường thuật đúng diễn biến, chỉ dùng chi tiết có căn cứ. Giữ thứ tự sự việc, không thêm lời bán hàng hoặc nhắc giỏ hàng.

## Kiểm tra tin tức trước khi xuất cho TikTok

Áp dụng riêng cho tin tức và bình luận sự việc, kể cả khi chỉ đọc 2,4 giây đầu rồi trả về tiếng gốc. Đây là quy tắc biên tập nội bộ để giảm rủi ro vi phạm.

- **Tách tin tức khỏi bán hàng.** Tin thuần túy không gắn sản phẩm, giỏ hàng, mã giảm giá hay CTA. Không dùng tai nạn hoặc bi kịch làm đoạn dẫn bán hàng trên TikTok Shop.
- **Kiểm chứng lời và chữ.** Chỉ mô tả điều thấy rõ hoặc có nguồn đáng tin cậy. Không tự suy đoán nguyên nhân, lỗi, danh tính, thương vong, địa điểm hay thời gian. Không đảo cảnh làm sai diễn biến. Có thể bình luận ngắn, không miệt thị, kích động truy tìm hoặc công kích người trong clip. Ví dụ, dùng “Xe máy băng ngang ngay trước đầu ô tô” thay cho “Đi ẩu gây tai nạn”.
- **Chọn hình an toàn.** Với tai nạn, bạo lực hoặc hành vi nguy hiểm, ưu tiên cảnh toàn và diễn biến trước sự cố. Cắt bỏ cảnh va chạm gây sốc, máu, vết thương, thi thể hoặc người đang đau đớn. Không phóng to, quay chậm, lặp lại hay thêm hiệu ứng để nhấn mạnh cảnh nguy hiểm. Không cổ vũ bắt chước.
- **Bảo vệ người trong clip.** Che thông tin riêng tư và các dấu hiệu nhận diện không cần thiết như mặt nạn nhân, trẻ em, biển số, địa chỉ và số điện thoại. Kiểm tra cả lời nói có thể làm lộ thông tin này.
- **Rà toàn bộ bản xuất.** Xem lại ảnh bìa ở giây 1,8, thẻ, phụ đề, hình và âm thanh đến cuối, nhất là đoạn sau khi ẩn bảng. Cắt hoặc tắt tiếng chửi bới, đe dọa và âm thanh gây sốc. Nếu dùng hình hoặc giọng AI chân thực, nhắc người đăng gắn nhãn AI khi thuộc diện bắt buộc. Không giả lời nhân chứng hoặc dựng giả sự kiện.
- **Nếu còn rủi ro**, thay cảnh, sửa lời hoặc bỏ phần chưa kiểm chứng rồi kiểm tra lại. Nếu không thể giữ đúng sự việc bằng phần an toàn, giữ nguồn và báo rõ đoạn cần xử lý trước khi đăng. Không coi làm mờ hoặc thêm cảnh báo là đủ để đăng cảnh gây sốc.

Khi cần đối chiếu, xem [Tiêu chuẩn Cộng đồng TikTok](https://www.tiktok.com/community-guidelines/vi/) và, với nội dung thương mại, [Chính sách nội dung TikTok Shop Việt Nam](https://seller-vn.tiktok.com/university/essay?knowledge_id=10008396) cùng [hướng dẫn về nội dung gây sốc](https://seller-vn.tiktok.com/university/essay?knowledge_id=10011540).

## Chuẩn thẻ chung

Với Thien Review và Thu Review, giữ vùng sáng nửa trên (`y = 0–925 px`) sạch 100% (`alpha = 0`), và áp dụng dải chuyển mờ tuyến tính **`y = 925 → 1160 px`** (`alpha = round(255 * (y - 925) / (1160 - 925))`) hòa vào màu nền gốc của chính template đó (không dùng dải gắt từ `y = 1050`), đạt kín `alpha = 255` tại `y = 1160 px`. **Dùng cố định 1 thẻ sản phẩm xuyên suốt từ đầu đến hết video** (không tạo và không chuyển sang thẻ CTA riêng), kể cả khi chia đôi, trừ khi người dùng yêu cầu khác. Soft CTA chỉ nằm trong lời thoại voiceover.

Lấy bảng xanh Thien Review làm chuẩn trên khung 1080×1920. Thẻ sản phẩm của cả hai kênh, kể cả khi chia đôi, có mép trái 68, phải 1012, trên 1160, dưới 1590 px (rộng 944, cao 430 px, chưa tính bóng). Thu Review giữ nền, màu và hai chibi của biến thể đã chọn suốt video. Dùng cấu hình hiện hành thay cho ảnh mẫu cũ.

**Đẩy sản phẩm lên cao tránh bị che.** Trước khi xuất bản cuối, kiểm tra lưới khung hình toàn bộ các cảnh. Nếu sản phẩm hoặc thao tác chính nằm thấp, chạm dải mờ chuyển nền (`y = 925–1160 px`) hay bị thẻ che, chỉ đẩy/dịch khung sản phẩm lên trên để chủ thể nằm gọn trong vùng sáng phía trên (`y = 0–925 px`), **không cắt nền** hay cắt xén nội dung gốc của video. Không kéo dãn làm méo hình; phần đáy ẩn tự nhiên sau thẻ nền. Cắt sạch chữ thừa trên clip gốc.

## Giọng đọc và nhạc nền mặc định

- **Giọng mặc định cho cả hai kênh** (Kênh 1 - THIEN REVIEW và Kênh 2 - THU REVIEW): khóa giọng nữ **`Zephyr`** (`vi-VN`), đọc nhấn nhá tự nhiên, có cảm xúc, chèn `<short pause>` ở các nhịp chuyển ý. Chỉ đổi giọng khi người dùng yêu cầu.
- **Xử lý giọng bằng FFmpeg tách 2 bước riêng biệt** (không gộp `silenceremove` và `rubberband` chung một chuỗi `-af` để tránh lỗi `R2Stretcher`):
  1. Bước 1: `silenceremove=start_periods=1:start_duration=0.05:start_threshold=-40dB:stop_periods=-1:stop_duration=0.18:stop_threshold=-38dB`, xuất WAV 48kHz mono.
  2. Bước 2: `atempo=1.32,rubberband=pitch=1.03,volume=1.35,alimiter=limit=0.92:level=disabled`. Riêng video kể chuyện/lãng mạn dùng `atempo=1.28,rubberband=pitch=1.02`.
- **Nhạc nền mặc định:** luôn trộn thêm 1 bản nhạc nền an toàn trong `assets/music/` ở mức âm lượng **20%** (**22%** cho video lãng mạn/nhẹ nhàng), fade-in `0.4s` và fade-out `0.8s`.

## Bàn giao và dọn dẹp

Lưu trong `output_videos/<YYYY-MM-DD>/<tên_video>/` theo ngày làm việc.

| Tệp | Nội dung |
|---|---|
| `<tên_video>.mp4` | Video dọc hoàn chỉnh |
| `<tên_video>_audio.mp3` | Âm thanh thành phẩm đồng bộ với video |
| `thumbnail.jpg` | Ảnh bìa 9:16 trích tại giây 1,8 |

**Chất lượng xuất cao nhất:** MP4 `1080x1920`, `30fps`, `libx264 -preset slow -crf 17` (bỏ giới hạn `maxrate 6000k`), `pix_fmt yuv420p`, `AAC 256k`, `-movflags +faststart`. Bàn giao trực tiếp file MP4 chất lượng gốc cho người dùng; tuyệt đối không tự nén nhỏ dưới 7 MB để đẩy lên Drive.

**Kiểm tra QC bắt buộc trước khi bàn giao:** xem thumbnail, lưới 3x3 toàn bộ khung hình và nghe lại file audio đã trộn.

Khi được yêu cầu gửi lên Drive, dùng công cụ Drive trực tiếp và gửi video MP4 (chỉ gửi kèm MP3 khi được yêu cầu). Sau khi kiểm tra đủ thành phẩm và hoàn tất việc gửi nếu có, tự động xóa đúng video nguồn đã xử lý trong `input_videos/` và tệp tạm của lượt dựng. Giữ nguồn nếu tác vụ chưa hoàn tất. Khi dọn dẹp bộ nhớ, chỉ giữ các file video người dùng tải lên tối đa 24 giờ.
