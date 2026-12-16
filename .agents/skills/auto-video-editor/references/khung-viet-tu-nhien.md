# Chống văn AI khi viết lời thoại video ngắn

Chắt lọc từ `humanizer-tieng-viet` (MIT) để dùng riêng cho kịch bản và voiceover TikTok, Reels, Shorts trong repo này.

## 1. Nguyên tắc văn nói cho TTS
- **Viết để nghe, không viết để đọc mắt:** câu ngắn vừa hơi thở, ưu tiên khẩu ngữ tự nhiên; tránh câu trúc văn viết dài dòng.
- **3 giây đầu phải có chuyện:** vào thẳng chi tiết gây tò mò, nỗi phiền cụ thể hoặc kết quả thấy ngay trên hình; một video chỉ bám một ý chính.
- **Xưng hô nhất quán:** giữ một vai xuyên suốt (ví dụ *mọi người*, *chị em*, *anh em*; hạn chế *các bác*, tránh *các bạn / bạn nào*).
- **Không bịa trải nghiệm:** chỉ nói những gì cảnh quay chứng minh được; không tự nhận đã dùng thử thay người quay.

## 2. Các dấu hiệu văn AI cần gọt trước khi tạo giọng

### A. Dàn dựng vòng vo
- **"Không chỉ… mà còn…", "Không phải X, mà là Y":** bỏ vế phủ định, nói thẳng ý chính.
- **Câu cụt kịch tính giả & câu kết sáo:** *"Không ồn ào. Không phô trương."*, *"Đó mới là điều quan trọng."*, *"Hãy suy ngẫm."* → gộp thành câu có thông tin hoặc xóa.
- **Màn dạo đầu thừa:** *"Xin chào mọi người đã quay trở lại"*, *"Hãy cùng khám phá"*, *"Thành thật mà nói?"*, *"Điều đáng nói là"*, *"Không để mọi người chờ lâu"* → xóa, vào thẳng cảnh.
- **Câu hỏi tu từ rồi tự trả lời:** *"Vậy điều gì làm nên sự khác biệt? Đó chính là…"* → đổi thành một câu khẳng định ngắn.
- **Mở bài vĩ mô / kết hô hào:** *"Trong bối cảnh hiện nay"*, *"Tóm lại"*, *"Nhìn chung"*, *"Đừng quên like, share"* → bỏ, kết bằng chi tiết cuối hoặc gợi ý chọn phân loại/giỏ hàng.

### B. Nhịp câu máy móc & từ nối văn viết
- **Liệt kê 3 vế cố định:** *"nhanh chóng, hiệu quả và tiện lợi"* → chỉ giữ 1–2 ý thật sự nhìn thấy trên hình.
- **Nhịp câu đều tăm tắp:** tránh chuỗi câu dài bằng nhau hoặc chuỗi câu 3–5 chữ cùng khuôn chủ–vị đọc như gạch đầu dòng. Xen câu ngắn nhấn nhá với câu nối tự nhiên (*vì, nên, nhưng, để*) theo nhịp đọc 3,8–4,3 từ/giây.
- **Từ nối đầu câu:** *"Bên cạnh đó"*, *"Ngoài ra"*, *"Hơn thế nữa"*, *"Đồng thời"*, *"Nhờ vậy"* → bỏ quá nửa, nối ý bằng mạch hình ảnh.
- **Bị động kiểu dịch:** *"được thiết kế bởi…"* → đổi sang câu chủ động.

### C. Thổi phồng, từ Hán Việt kêu & giọng quảng cáo
- **Phó từ khuếch đại dồn dập:** *"vô cùng"*, *"hết sức"*, *"cực kỳ"*, *"đặc biệt"*, *"thực sự"* → bỏ. Câu yếu là do thiếu chi tiết trên hình, không phải thiếu phó từ.
- **"Một cách + tính từ":** *"một cách hiệu quả / tinh tế"* → thay bằng động từ hoặc tính từ trực tiếp.
- **Né "là" và "có":** *"đóng vai trò là"*, *"được xem là"*, *"sở hữu"*, *"mang trong mình"* → dùng thẳng **là**, **có**.
- **Từ Hán Việt nặng văn bản:** *hỗ trợ* → **giúp**; *tiến hành / thực hiện việc* → **làm**; *nhằm mục đích* → **để**; *minh chứng cho* → **cho thấy**; *trải nghiệm* → **thử / dùng**.
- **Từ sáo & từ cấm của repo:** tránh *siêu phẩm, chân ái, nâng tầm, đẳng cấp, đột phá, sale sốc, số lượng có hạn, cá nhân mình thấy, dùng khá tiện*.

### D. Khen sáo & cân bằng giả
- **Khen chung chung:** *"rất tiện lợi và đáng mua"* → mỗi nhận xét phải trỏ vào một chi tiết cụ thể trên cảnh.
- **Cân bằng giả:** không tự nhét *"Tuy nhiên cũng cần lưu ý…"* nếu trên hình không có nhược điểm hoặc điều cần cân nhắc thật.

## 3. Bảng sửa nhanh trước khi chốt lời

| Kiểu AI hay viết | Đổi sang văn nói tự nhiên |
|---|---|
| *Không chỉ X mà còn Y* | Nói thẳng Y (hoặc *vừa X vừa Y* nếu cả hai đều có trên hình) |
| *Sở hữu thiết kế / mang trong mình* | *Có…* |
| *Đóng vai trò quan trọng trong việc…* | *Giúp…* (nói thẳng công dụng) |
| *Tiến hành / thực hiện thao tác…* | Dùng động từ chính (*gạt, bấm, lau, lắp…*) |
| *Một cách nhanh chóng và hiệu quả* | *Gọn / nhanh / sạch hẳn* (tả kết quả thấy được) |
| *Bên cạnh đó / Ngoài ra / Hơn thế nữa* | Bỏ, hoặc dùng *còn / với lại* |
| *Thành thật mà nói? / Điều đáng nói là* | Bỏ, vào thẳng ý |
| *Tóm lại / Nhìn chung* | Bỏ, kết bằng kết quả hoặc gợi ý hành động |
