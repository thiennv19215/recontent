# Quy tắc làm việc trong editbancontent

## Phạm vi

- Mỗi repo có bộ nhớ, quy tắc và cấu hình riêng. Chỉ lưu chúng trong workspace này, tuyệt đối không ghi vào bộ nhớ chung như `~/.gemini/config/`.
- Không sửa, ghi đè hoặc xóa `SKILL.md` hay tài liệu hướng dẫn skill khi chưa có yêu cầu rõ ràng của người dùng.
- Agent không chạy bất kỳ script nào. Các script ở thư mục gốc dành cho người dùng chạy tay hoặc cho Bot. Khi dựng trực tiếp, Agent tự xem nguồn, viết lời, tạo giọng, dựng lớp phủ và xử lý video bằng công cụ trực tiếp.
- Agent chỉ dùng `assets/`, `input_videos/` và `output_videos/` cho tác vụ dựng. Bỏ qua `bot/` trừ khi người dùng yêu cầu làm việc với Bot. Telegram Bot chạy độc lập với cấu hình, giọng và màu riêng.

Mọi tác vụ dựng video đọc và làm đúng 100% theo [`.agents/skills/auto-video-editor/SKILL.md`](.agents/skills/auto-video-editor/SKILL.md) — file nguồn duy nhất chứa toàn bộ quy tắc dựng, thẻ, giọng, nhạc, tin tức và bàn giao. Nếu có xung đột, ưu tiên yêu cầu trực tiếp của người dùng.
