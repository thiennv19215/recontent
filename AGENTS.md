# Quy tắc làm việc trong editbancontent

## Phạm vi

- Kênh 2 Thu Review dùng nền theo [cấu hình kênh 2](assets/templates/mau_4_vang_kem/config.json). Khi dựng và kiểm tra vùng chuyển nền, ưu tiên `background_gradient` (`start_y: 925`, `end_y: 1160`, `curve: smoothstep` `3t² - 2t³`, tham chiếu màu tại `color_source_y: 1160` và ép `alpha = 255` từ `end_y` trở xuống) để vùng sáng trên thoáng (`y = 0–925`) và chuyển nền mượt, không bị vệt cấn ngang tại `y = 1160`. Kênh 2 dùng `layout: "headline"` đồng bộ quy tắc viết tiêu đề và trình bày chữ (`Anton-Regular.ttf`, chữ trắng IN HOA, nhãn `THU REVIEW`, không khung thẻ, không icon/sticker) như kênh 1. Áp dụng cả khi chia đôi.

- Riêng kênh 1 Thien Review, khi dựng và kiểm tra vùng chuyển nền, ưu tiên `background_gradient` (`start_y: 925`, `end_y: 1280`, `curve: smoothstep` `3t² - 2t³`, lấy màu tại `color_source_y: 1280` và ép `alpha = 255` từ `end_y` trở xuống) trong [cấu hình kênh 1](assets/templates/mau_1_xanh/config.json) để vùng sáng trên thoáng (`y = 0–925`) và chuyển nền mượt, không bị vệt cấn ngang tại `y = 1280`. Các kênh khác giữ quy tắc chung.

- Tốc độ giọng đọc mặc định là `atempo=1.25` và âm lượng nhạc nền mặc định là `5%` (`volume=0.05`).

- Mỗi repo có bộ nhớ, quy tắc và cấu hình riêng. Chỉ lưu chúng trong workspace này, tuyệt đối không ghi vào bộ nhớ chung như `~/.gemini/config/`.
- Không sửa, ghi đè hoặc xóa `SKILL.md` hay tài liệu hướng dẫn skill khi chưa có yêu cầu rõ ràng của người dùng.
- Agent không chạy bất kỳ script nào. Các script ở thư mục gốc dành cho người dùng chạy tay hoặc cho Bot. Khi dựng trực tiếp, Agent tự xem nguồn, viết lời, tạo giọng, dựng lớp phủ và xử lý video bằng công cụ trực tiếp.
- Agent chỉ dùng `assets/`, `input_videos/` và `output_videos/` cho tác vụ dựng. Bỏ qua `bot/` trừ khi người dùng yêu cầu làm việc với Bot. Telegram Bot chạy độc lập với cấu hình, giọng và màu riêng.

Mọi tác vụ dựng video đọc và làm đúng 100% theo [`.agents/skills/auto-video-editor/SKILL.md`](.agents/skills/auto-video-editor/SKILL.md) — file nguồn duy nhất chứa toàn bộ quy tắc dựng, thẻ, giọng, nhạc, tin tức và bàn giao. Nếu có xung đột, ưu tiên yêu cầu trực tiếp của người dùng.
