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
3. Ưu tiên cảnh chứng minh công dụng. **Mặc định là có cắt nhanh** phần thân linh hoạt `1.2–2.3s`/cảnh (tự chọn biến thiên tự nhiên: xen kẽ cảnh chuyển nhanh `1.2–1.4s` với cảnh thao tác `1.8–2.3s` theo lúc đổi góc/xong thao tác — không cắt đều tăm tắp, không cắt bừa giữa thao tác). Nếu người dùng bảo **không cần cắt** (hoặc tắt cắt nhanh), giữ nguyên cảnh gốc không cắt vụn (hoặc nhịp tự nhiên `2.5–4.5s`/cảnh nếu chỉ giảm nhịp); xen kẽ nguồn, đảo cặp cảnh và lật ngang (`hflip`) xen kẽ từng cảnh (khi không phụ thuộc thứ tự thao tác và người dùng không yêu cầu giữ nguyên); giữ mạch thao tác và kết quả, không lặp cảnh để đạt chỉ tiêu thời lượng.
4. Khi tự viết lời, chọn một trong hai phong cách theo yêu cầu.
   - **Review sản phẩm và quảng cáo** là mặc định. Dẫn như bản tin giải trí ngắn. Mở thẳng vào nét khác lạ của món đồ hoặc nhu cầu của người mua. Bình một câu có góc nhìn riêng ngay cảnh đáng xem nhất. Giữ đủ cảnh thử để thấy kết quả. Không tự nhận đã thử hoặc bịa độ phổ biến.
   - **CTA mặc định cho cả hai kênh**. Khi tự viết lời bán hàng, kết bằng đúng một câu mời bấm giỏ hàng góc trái, gắn với lợi ích hoặc phân loại vừa giới thiệu. Ví dụ “Thích hương chanh dây thì bấm giỏ hàng góc trái, thử ngay Bubble Fresh nhé!” Dành khoảng 2–4 giây cuối cho câu này, giữ sản phẩm rõ trên hình và nghe lại để tránh mất chữ cuối. Nếu thiếu thời lượng, rút câu thân trước khi thu. Không thêm lần nữa khi đã có CTA, khi người dùng yêu cầu bỏ CTA hoặc khi phải giữ nguyên kịch bản hay bản thu có sẵn.
   - Với `auto_hook_editor.py`, lời tự soạn qua `--commentary` mặc định có CTA. Dùng `--cta-text` để chọn câu riêng, `--no-cta` để giữ nguyên lời hoặc `--content-mode news` cho tin tức. File `--commentary-audio` phải có sẵn phần kết mong muốn.
   - **Tin tức** nêu sự việc chính ngay đầu, tường thuật đúng diễn biến, chỉ dùng chi tiết có căn cứ. Giữ thứ tự sự việc, không thêm lời bán hàng hoặc nhắc giỏ hàng.

## Chuẩn thẻ chung

Với Thien Review và Thu Review, nền chuyển dần từ trong suốt tại y = 925 px đến kín tại y = 1160 px, thay cho mốc 1020 px trong hướng dẫn cũ. Video bán hàng giữ bảng liên tục từ đầu đến hết CTA, kể cả khi chia đôi, trừ khi người dùng yêu cầu khác.

Lấy bảng xanh Thien Review làm chuẩn trên khung 1080×1920. Thẻ sản phẩm và CTA của cả hai kênh, kể cả khi chia đôi, có mép trái 68, phải 1012, trên 1160, dưới 1590 px (rộng 944, cao 430 px, chưa tính bóng). Giữ cùng vị trí khi đổi chữ. Thu Review giữ nền, màu và hai chibi của biến thể đã chọn suốt video. Dùng cấu hình hiện hành thay cho ảnh mẫu cũ.

## Bàn giao và dọn dẹp

Lưu trong `output_videos/<YYYY-MM-DD>/<tên_video>/` theo ngày làm việc.

| Tệp | Nội dung |
|---|---|
| `<tên_video>.mp4` | Video dọc hoàn chỉnh |
| `<tên_video>_audio.mp3` | Âm thanh thành phẩm đồng bộ với video |
| `thumbnail.jpg` | Ảnh bìa 9:16 trích tại giây 1,8 |

Khi được yêu cầu gửi lên Drive, dùng công cụ Drive trực tiếp và gửi video MP4 (chỉ gửi kèm MP3 khi được yêu cầu). Sau khi kiểm tra đủ thành phẩm và hoàn tất việc gửi nếu có, tự động xóa đúng video nguồn đã xử lý trong `input_videos/` và tệp tạm của lượt dựng. Giữ nguồn nếu tác vụ chưa hoàn tất.
