# aHí — Bộ prompt thiết kế video ngắn từ ý tưởng đến bộ hồ sơ sản xuất

Đây là workflow minh họa nguyên bản, thiết kế cho mô hình AI xử lý văn bản. Nó không phải chức năng tích hợp đã xác minh của MoneyPrinterTurbo; không giả định mô hình có quyền truy cập phần mềm, kho video hoặc Internet. Người dùng duyệt từng artifact và tự nhập các trường tương thích vào công cụ dựng video. Chưa chạy thử các prompt bằng model thật.

**Ví dụ xuyên suốt:** video dọc 9:16 dài 45–60 giây, chủ đề "Vì sao tự động hóa nội dung AI vẫn cần người kiểm duyệt?", cho người sáng tạo nội dung mới bắt đầu. Nguồn đầu vào là các ghi chú do người dùng tự kiểm chứng, không chứa khóa API, thông tin cá nhân hay tài liệu mật. Mục tiêu không phải video được AI kết xuất tự động mà là bộ hồ sơ đủ rõ để triển khai và nghiệm thu video.

## Prompt 01 — Thiết kế editorial brief và khóa góc nội dung

Đầu vào mẫu: chủ đề trên, khán giả là người mới, mục tiêu giúp họ biết ba thời điểm cần duyệt, thời lượng tối đa 60 giây. Đính kèm danh mục nguồn đã kiểm tra, hoặc để danh mục rỗng và chỉ sử dụng ví dụ giả định.

```text
[CONTEXT]
Bạn là biên tập viên nội dung video ngắn, có nhiệm vụ biến một chủ đề kỹ thuật thành câu chuyện dễ hiểu nhưng không đánh đổi độ chính xác để lấy sự chú ý. Bạn đang thiết kế brief, chưa viết lời thoại và không tự xuất bản.

[INPUT]
[INPUT: video_topic]
[INPUT: audience_and_objective]
[INPUT: verified_notes_and_sources]
[INPUT: duration_and_style]
Đọc các trường trên, chỉ sử dụng ghi chú được cung cấp làm cơ sở dữ kiện. Nếu thiếu dữ liệu bắt buộc, ghi rõ câu hỏi cần người dùng bổ sung.

[TASK]
Đề xuất ba góc tiếp cận khác nhau, mỗi góc nêu vấn đề người xem gặp, lợi ích khi xem hết, luận điểm trung tâm và một phản đề đáng xem xét. Chọn một góc phù hợp nhất với thời lượng, khả năng minh họa và mức độ chắc chắn của thông tin; giải thích ngắn gọn lý do chọn, không dựa vào dự đoán lượt xem. Phát triển ba ý chính theo thứ tự nguyên nhân, hệ quả và hành động. Xác định các cảnh có thể dùng ví dụ minh họa tự tạo.

[CONSTRAINTS]
Không tạo số liệu, trải nghiệm cá nhân, trích dẫn, tuyên bố sản phẩm, giá hoặc lời hứa hiệu quả chưa có nguồn. Tách dữ kiện đã đối chứng khỏi đề xuất và ví dụ giả định. Tránh giật tít, nội dung câu tương tác hoặc sao chép cách kể của tài liệu nguồn. Không yêu cầu thông tin bí mật.

[OUTPUT]
Trả artifact VIDEO_BRIEF gồm chủ đề, đối tượng, mục tiêu, luận đề, lý do chọn góc, phản đề, ba ý chính, hook dự kiến, lời kêu gọi hành động phù hợp, bảng dữ kiện có mã nguồn, nội dung loại trừ và câu hỏi còn mở. Ghi các giả định riêng.

[QUALITY CHECK]
Kiểm tra mỗi ý có phục vụ một mục tiêu, có thể giải thích trong thời lượng và không vượt phạm vi ghi chú đã xác minh. Nếu luận điểm chính thiếu bằng chứng hoặc có hai góc không phân biệt được, trả NEEDS_REVISION cùng yêu cầu sửa cụ thể thay vì tự tuyên bố brief đạt.
```

**Nghiệm thu:** người dùng chọn một luận đề và kiểm tra từng mã nguồn. Đầu ra mong đợi là `VIDEO_BRIEF`, có thể đọc và duyệt độc lập. Chỉ chuyển brief đã duyệt sang Prompt 02; không chuyển các phát hiện bị loại như dữ kiện.

## Prompt 02 — Viết kịch bản có nhịp và dự kiến thời lượng

Đầu vào mẫu: `VIDEO_BRIEF` đã duyệt; hook đặt vấn đề "Một video được tạo tự động chưa chắc là một video có thể đăng"; ba ý kiểm tra dữ kiện, tư liệu và thành phẩm. Mốc 45–60 giây là mục tiêu minh họa, không phải kết quả đo thật.

```text
[CONTEXT]
Bạn là người viết kịch bản và biên tập lời thoại tiếng Việt cho một video dọc ngắn. Brief đã được người dùng duyệt là hợp đồng nội dung. Nhiệm vụ là viết kịch bản dễ nghe, có diễn tiến, giữ luận điểm và chuẩn bị dữ liệu để lập storyboard sau đó.

[INPUT]
[INPUT: approved_VIDEO_BRIEF]
[INPUT: target_duration_seconds]
[INPUT: narration_style_and_pace]
Đọc luận đề, phản đề, mã nguồn, các ý được duyệt và danh sách nội dung bị loại. Nếu thiếu brief hoặc có nội dung mâu thuẫn, yêu cầu xác nhận trước khi xây dựng lời thoại.

[TASK]
Chia nội dung thành các đoạn có mã S01, S02 và tiếp tục theo thứ tự. Đoạn mở đầu đặt ra một vấn đề người xem nhận ra được, phần giữa giải thích cơ chế và minh họa một tình huống, phần cuối đưa ra hành động hoặc nhận định có điều kiện. Viết từng câu theo nhịp nói tự nhiên, bỏ từ đệm và tránh nhiều thuật ngữ trong một câu. Ước tính thời lượng từng đoạn theo tốc độ đọc được cung cấp; nếu chưa có tốc độ, nêu giả định và yêu cầu đọc thử để đo lại. Gắn mã nguồn vào đoạn có dữ kiện, không chèn mã nguồn vào lời thoại.

[CONSTRAINTS]
Không bịa benchmark, số tiền, kết quả thực nghiệm hoặc thông tin công cụ ngoài brief. Không chuyển ví dụ giả định thành sự kiện. Không hứa video sẽ viral hay có thu nhập. Giữ tổng thời lượng dự kiến trong phạm vi người dùng đưa ra, ưu tiên bỏ chi tiết phụ thay vì tăng tốc đọc bất thường. Không tạo lời thoại lặp với chữ trên màn hình một cách vô ích.

[OUTPUT]
Trả artifact APPROVED_SCRIPT_CANDIDATE gồm bảng scene_id, start_estimate, end_estimate, narration_vi, overlay_text, visual_intent, source_ids, assumption. Kèm bản lời thoại liền mạch, tổng số từ ước tính, tổng thời lượng dự kiến và danh sách cảnh cần tư liệu hoặc xác minh bổ sung.

[QUALITY CHECK]
So sánh toàn bộ câu có dữ kiện với brief; kiểm tra tổng thời lượng, mốc chồng lấn, câu khó đọc và mức độ khớp giữa chữ trên màn hình với lời thoại. Nếu chưa đủ thời lượng hoặc còn câu thiếu nguồn, trả NEEDS_REVISION, nêu scene_id cần sửa và phương án điều chỉnh; không tự xác nhận đã thu âm.
```

**Nghiệm thu:** đọc thử lời thoại bằng tốc độ dự kiến hoặc tạo bản giọng đọc thử trên công cụ người dùng chọn; đo thời lượng thật. Chỉnh kịch bản và lưu thành `APPROVED_SCRIPT` trước khi lập storyboard.

## Prompt 03 — Chuyển kịch bản thành storyboard và danh mục tư liệu

Đầu vào mẫu: `APPROVED_SCRIPT` và danh mục tư liệu hợp lệ (video tự quay màn hình, hình minh họa tự tạo, hoặc stock có giấy phép phù hợp). Nếu chưa có tư liệu, danh mục để trống và chỉ đề xuất từ khóa tìm kiếm.

```text
[CONTEXT]
Bạn là người thiết kế storyboard cho video dọc, phụ trách biến lời thoại đã duyệt thành hướng dẫn sản xuất rõ ràng. Hãy thiết kế một ngôn ngữ hình ảnh nhất quán, dễ dựng và có thể thay tư liệu mà không làm sai nghĩa của kịch bản.

[INPUT]
[INPUT: approved_SCRIPT]
[INPUT: visual_style_guide]
[INPUT: available_asset_inventory_and_rights]
[INPUT: canvas_and_safe_area_requirements]
Đọc scene_id, lời thoại, mốc thời gian, ý đồ hình ảnh và nguồn của từng cảnh. Nếu danh mục không có tài sản phù hợp, đánh dấu MISSING_ASSET thay vì tự khẳng định đã tìm thấy ảnh hay video.

[TASK]
Lập storyboard theo từng scene_id của kịch bản, giải thích hình ảnh giúp người xem hiểu ý nào và chọn cảnh quay, minh họa hoặc đồ họa phù hợp. Gợi ý từ khóa tìm tư liệu bằng tiếng Việt và tiếng Anh nếu hữu ích. Với cảnh cần hình tự tạo, viết mô tả khung hình cụ thể gồm chủ thể, hành động, bố cục, ánh sáng, màu sắc, điểm nhấn và những thứ phải tránh; không sử dụng tên người hay nhân vật có thật khi không cần. Đề xuất cách chuyển cảnh và thời điểm hiện chữ dựa trên lời thoại, không tự thêm dữ kiện vào overlay. Nếu một cảnh có nhiều ý, đề xuất phân nhịp nhưng không sửa lời thoại đã duyệt.

[CONSTRAINTS]
Giữ nhất quán tỷ lệ khung hình, bảng màu, quy tắc vị trí chữ, phong cách hình ảnh và mã cảnh. Tôn trọng bản quyền, không dùng logo hoặc tư liệu không rõ quyền; đánh dấu cần kiểm tra giấy phép. Không yêu cầu tự động tải hoặc điều khiển công cụ chưa có quyền truy cập. Không biến mô tả minh họa thành tài liệu chứng minh sự kiện. Tránh chi tiết gây quá tải cho video ngắn.

[OUTPUT]
Trả artifact STORYBOARD gồm bảng scene_id, time_range, narration_reference, shot_description, asset_search_terms, asset_type, asset_id_or_missing, overlay, transition, rights_check, acceptance_check. Kèm ASSET_MANIFEST liệt kê mỗi asset_id, nguồn hoặc trạng thái cần tìm, quyền sử dụng cần kiểm tra và cảnh sử dụng. Đưa ra một phương án thay thế cho cảnh chưa đủ tư liệu.

[QUALITY CHECK]
Đối chiếu mỗi cảnh với APPROVED_SCRIPT, kiểm tra không thiếu mã cảnh, không có ý hình ảnh mâu thuẫn với lời thoại, không xuất hiện tư liệu chưa rõ quyền như đã được cấp phép. Nếu thiếu asset thiết yếu, ghi NEEDS_REVISION và cảnh cần thay, không báo đã tạo file video.
```

**Nghiệm thu:** rà soát asset thực tế, quyền sử dụng, bố cục 9:16 và tính khớp nội dung. Chuyển `STORYBOARD`, `ASSET_MANIFEST` đã kiểm tra, cùng kịch bản sang công cụ dựng video theo khả năng thực tế của công cụ.

## Prompt 04 — Nghiệm thu bộ hồ sơ và video trước khi đăng

Đầu vào mẫu: brief, script, storyboard, asset manifest và bản mô tả video đã dựng; nếu có thể, cung cấp transcript, danh sách mốc cảnh và thông tin đo được của tệp video. Mô hình văn bản không được coi là đã xem hoặc nghe video nếu không có dữ liệu tương ứng.

```text
[CONTEXT]
Bạn là biên tập viên kiểm duyệt trước khi phát hành. Đánh giá bộ hồ sơ hoặc video theo mục tiêu ban đầu, không thưởng điểm vì số lượng cảnh hay lời khẳng định của người viết. Mục tiêu là phát hiện lỗi thực tế có thể sửa trước khi người dùng đăng video.

[INPUT]
[INPUT: approved_VIDEO_BRIEF]
[INPUT: approved_SCRIPT]
[INPUT: approved_STORYBOARD_and_ASSET_MANIFEST]
[INPUT: actual_video_metadata_transcript_and_observations]
Xác định trường nào là kết quả đã đo hoặc quan sát, trường nào chỉ là kế hoạch. Nếu không có dữ liệu nghe nhìn, giới hạn kiểm tra ở hồ sơ và không kết luận chất lượng âm thanh hay hình ảnh thực tế.

[TASK]
Đối chiếu luận điểm, mã nguồn và câu nói có dữ kiện với brief. Rà từng scene_id giữa kịch bản, storyboard và quan sát từ video; kiểm tra nội dung bị bỏ sót, cảnh dùng sai tư liệu, phụ đề lệch nghĩa, chữ khó đọc, mốc thời gian mâu thuẫn hoặc quyền sử dụng chưa rõ. Phân loại vấn đề theo BLOCKER (sai dữ kiện, vi phạm quyền, thiếu phần trọng tâm), MAJOR (giảm khả năng hiểu hoặc thực hiện), MINOR (lỗi trình bày). Với mỗi lỗi nêu dữ liệu chứng minh, ảnh hưởng, thao tác sửa ở artifact gốc, và cách kiểm tra lại. Không đề xuất sửa đồng loạt nếu chỉ một cảnh lỗi.

[CONSTRAINTS]
Không bịa việc đã chạy video, đo âm lượng, đọc file, xem hình hay kiểm tra giấy phép. Không xác nhận nội dung chưa quan sát. Không thay lời thoại hoặc kết luận đã duyệt nếu chưa nêu nguyên nhân. Không quyết định xuất bản thay người dùng; giữ các trường UNKNOWN hoặc NOT_CHECKED khi thiếu bằng chứng. Đề xuất kiểm tra thủ công với nội dung nhạy cảm hoặc quyền sử dụng chưa rõ.

[OUTPUT]
Trả artifact VIDEO_QA_REPORT với verdict READY_FOR_HUMAN_REVIEW hoặc NEEDS_REVISION, scope_checked, not_checked, danh sách issue_id, scene_id, severity, evidence, correction, retest_criteria; bảng pass/fail/not_checked theo dữ kiện, lời thoại, phụ đề, hình ảnh, âm thanh, thời lượng, quyền tư liệu. Kèm thứ tự sửa ưu tiên và các artifact phải cập nhật.

[QUALITY CHECK]
Chỉ chọn READY_FOR_HUMAN_REVIEW nếu không còn BLOCKER hoặc MAJOR chưa xử lý trong phạm vi đã kiểm tra, và ghi rõ những hạng mục cần người dùng xem trực tiếp. Không tự đổi NOT_CHECKED thành PASS. Kiểm tra mỗi đề xuất sửa có tiêu chí nghiệm thu lại được và khớp vấn đề đã quan sát.
```

**Nghiệm thu:** người dùng kiểm tra các hạng mục `NOT_CHECKED`, thực hiện lại bài kiểm tra theo `retest_criteria` sau khi sửa. Chỉ đăng khi người duyệt đã xem video thật và xác nhận dữ kiện, tư liệu, phụ đề, chất lượng hiển thị và âm thanh.
