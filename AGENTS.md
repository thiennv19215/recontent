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
4. Khi tự viết lời bán hàng, giữ giọng review đời thường kiểu Bim Beauty (tò mò/nghi ngờ đi test thử → bất ngờ với kết quả thấy được trên hình, không văn mẫu quảng cáo). Mở bằng chi tiết cụ thể hoặc tình huống người mua muốn kiểm chứng, dùng cảnh thử theo mạch `trước → thao tác → kết quả` để giải thích nó có ý nghĩa gì trong lúc dùng (cảnh test giữ đủ nhịp thấy kết quả rồi mới cắt). Kể chuyện thì khép ở tình huống đời thường. Review trực diện thì nêu điều cần cân nhắc trước khi chọn và chốt ngắn. Nếu chỉ thấy sản phẩm, giới hạn nhận xét ở chi tiết nhìn thấy. Không nhận đã dùng thử thay người quay.

## Bàn giao và dọn dẹp

Lưu trong `output_videos/<YYYY-MM-DD>/<tên_video>/` theo ngày làm việc.

| Tệp | Nội dung |
|---|---|
| `<tên_video>.mp4` | Video dọc hoàn chỉnh |
| `<tên_video>_audio.mp3` | Âm thanh thành phẩm đồng bộ với video |
| `thumbnail.jpg` | Ảnh bìa 9:16 trích tại giây 1,8 |

Khi được yêu cầu gửi lên Drive, dùng công cụ Drive trực tiếp và gửi cả MP4 lẫn MP3. Sau khi kiểm tra đủ thành phẩm và hoàn tất việc gửi nếu có, tự động xóa đúng video nguồn đã xử lý trong `input_videos/` và tệp tạm của lượt dựng. Giữ nguồn nếu tác vụ chưa hoàn tất.
