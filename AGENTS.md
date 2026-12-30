# Quy tắc làm việc trong editbancontent

## Phạm vi

- Kênh 2 Thu Review dùng nền theo [cấu hình kênh 2](assets/templates/mau_4_vang_kem/config.json). Khi dựng và kiểm tra vùng chuyển nền, ưu tiên `background_gradient` (`start_y: 925`, `end_y: 1160`, `curve: smoothstep` `3t² - 2t³`, tham chiếu màu tại `color_source_y: 1160` và ép `alpha = 255` từ `end_y` trở xuống) để vùng sáng trên thoáng (`y = 0–925`) và chuyển nền mượt, không bị vệt cấn ngang tại `y = 1160`. Kênh 2 dùng `layout: "headline"` đồng bộ quy tắc viết tiêu đề và trình bày chữ (`Anton-Regular.ttf`, chữ trắng IN HOA, nhãn `THU REVIEW`, không khung thẻ, không icon/sticker) như kênh 1. Áp dụng cả khi chia đôi.

- Riêng kênh 1 Thien Review, khi dựng và kiểm tra vùng chuyển nền, ưu tiên `background_gradient` (`start_y: 925`, `end_y: 1280`, `curve: smoothstep` `3t² - 2t³`, lấy màu tại `color_source_y: 1280` và ép `alpha = 255` từ `end_y` trở xuống) trong [cấu hình kênh 1](assets/templates/mau_1_xanh/config.json) để vùng sáng trên thoáng (`y = 0–925`) và chuyển nền mượt, không bị vệt cấn ngang tại `y = 1280`. Các kênh khác giữ quy tắc chung.

- Tốc độ giọng đọc mặc định là `atempo=1.25` và âm lượng nhạc nền mặc định là `5%` (`volume=0.05`).
- Cảm xúc & nội dung mở đầu (Hook): giữ nguyên cấu trúc thân–kết (PAS + CTA mời mua nhẹ nhàng), chỉ thay đổi phần **Hook (0–2,4s)** theo hướng ưu tiên nêu **nghịch lý / thói quen vô lý quen thuộc** hoặc **kết quả bất ngờ có thật trên hình** để giữ chân người xem. Giọng đọc mở đầu (`eleven_v4` Audio Tags) phải hào hứng, thu hút (ví dụ `[excited]`, `[curious]`, `[surprised]`), **không dùng `[sighs]` / tiếng thở dài ở đầu video**, và chọn cảm xúc linh hoạt theo từng kịch bản.
- Kết thúc video (CTA): mặc định mời mọi người tham khảo/mua hàng nhẹ nhàng qua giỏ hàng góc trái (ví dụ: *"Sản phẩm mình để sẵn ở giỏ hàng góc trái cho mọi người tham khảo nhé."* hoặc biến thể tự nhiên tương tự), tránh hô hào thúc ép kiểu *"bấm ngay"*. Chỉ đổi sang câu hỏi mở không nhắc giỏ hàng nếu người dùng yêu cầu riêng.
- Phân tích nguồn trước khi viết lời: bắt buộc **nghe thoại gốc của các video nguồn** (trích âm thanh MP3 ra nghe nếu nguồn có tiếng) kết hợp xem khung hình để **lọc ra câu hook đắt giá và đúng tên, chất liệu, công dụng, chi tiết sản phẩm** có trong video, tuyệt đối **không đoán mò thông tin**. Nếu nguồn có câu hook hay hoặc đoạn thoại hay thì **có thể giữ/bê nguyên**, nhưng **tránh bê nguyên toàn bộ thoại của chỉ 1 video** (ưu tiên chắt lọc, ghép ý từ nhiều nguồn hoặc biến tấu nhịp kể cho tự nhiên).

- Mỗi repo có bộ nhớ, quy tắc và cấu hình riêng. Chỉ lưu chúng trong workspace này, tuyệt đối không ghi vào bộ nhớ chung như `~/.gemini/config/`.
- Không sửa, ghi đè hoặc xóa `SKILL.md` hay tài liệu hướng dẫn skill khi chưa có yêu cầu rõ ràng của người dùng.
- Agent không chạy bất kỳ script nào. Các script ở thư mục gốc dành cho người dùng chạy tay hoặc cho Bot. Khi dựng trực tiếp, Agent tự xem nguồn, viết lời, tạo giọng, dựng lớp phủ và xử lý video bằng công cụ trực tiếp.
- Agent chỉ dùng `assets/`, `input_videos/` và `output_videos/` cho tác vụ dựng. Bỏ qua `bot/` trừ khi người dùng yêu cầu làm việc với Bot. Telegram Bot chạy độc lập với cấu hình, giọng và màu riêng.

Mọi tác vụ dựng video đọc và làm đúng 100% theo [`.agents/skills/auto-video-editor/SKILL.md`](.agents/skills/auto-video-editor/SKILL.md) — file nguồn duy nhất chứa toàn bộ quy tắc dựng, thẻ, giọng, nhạc, tin tức và bàn giao. Nếu có xung đột, ưu tiên yêu cầu trực tiếp của người dùng.
