# v3.0.3 — Precision Completion Recovery

## Kết luận từ lượt chạy 52531799878-1

Ứng dụng v3.0.2 kết thúc DEFERRED sau 509,93 giây, có 21 chủ đề đủ điều kiện và 3 bản nháp bị từ chối. 24 Gemini attempts gồm 17 thành công, 5 HTTP 503, 1 HTTP 504 và 1 MAX_TOKENS. 176.708 token được ghi nhận. Không có lỗi quota ngày được ghi nhận, không có ready_output_paths. State giữ một lịch sử tạo bài MoneyPrinterTurbo cũ, 7 pending topics. Không được xóa/reset state để xử lý vấn đề này.

- Cursor: 91/100, 1.530 từ văn xuôi, 5 mục phát triển; chỉ còn `Reader answer has no traceable evidence: 1`. Tìm thấy Article trong cache người dùng có SHA-256 đúng `97e0eef00dfc9e123773526eddf981d8c1647180102ad951fe677bc5fab9a1fc`. Bản kiểm tra trong cache dùng câu tiếng Anh từ tài liệu nguồn, không có nguyên văn trong mục section_2 của bài tiếng Việt. Đây là lỗi truy vết hồ sơ kiểm duyệt; không tự động chuyển verdict thành pass. Bản nháp có đoạn diễn giải Voice Chat và Dictation, nhưng vẫn phải được đánh giá ý nghĩa bởi reviewer.
- Caveman: 2.502 từ tổng, 1.508 từ văn xuôi, đủ cấu trúc; một lỗi `Claim excerpt not present verbatim or outside length bounds` còn tồn tại sau một lần sửa cả bài. Không có điểm quality thực tế vì chưa qua preflight.
- OpenAI Prompt Engineering: 2.993 từ tổng, chỉ 1.301 từ văn xuôi; cần thêm 199 từ văn xuôi (floor 1.500) mặc dù đã đủ số mục. Không thể coi prompt/code dài là văn xuôi.
- RSS v3.0.2 chưa lập được index: `published_feed.status=unavailable`, `posts_indexed=0`, cả RSS và Atom bị lỗi robots. Không có căn cứ cho rằng không có bài đã đăng.

## Sửa đúng lỗi, giữ nguyên tiêu chuẩn xuất bài

### 1. Traceable manuscript anchors

Khi một bản ghi depth/answer còn thiếu hoặc không có đoạn trích hợp lệ, Python tách các block hiện hành thành cửa sổ văn bản nguyên văn (26 token khoảng trắng, chồng lấn 8 token, kiểm tra giới hạn 10–50 từ của gate). Mỗi đoạn có ID `section_2#p9` và block_id. Reviewer vẫn tự đánh giá câu trả lời, chọn đúng anchor_id và giải thích rationale. Python chỉ thay ID khớp đúng block bằng chính đoạn có sẵn, sau đó chạy lại toàn bộ integrity validator. Raw excerpt hợp lệ như phiên bản trước vẫn được hỗ trợ. ID không tồn tại, sai block, verdict negative, trích đoạn không hợp lệ hoặc rationale thiếu đều không được pass. Các bản ghi không bị lỗi không cần đánh giá lại trong cùng phiên audit. Không tự bịa excerpt hoặc chuyển verdict negative thành positive. Phần trích dẫn chỉ chứng minh vị trí đoạn văn, không tự chứng minh kết luận đúng.

Các audit checkpoint vẫn gắn với digest của bài, chỉ dẫn, brief, plan, dữ liệu và toàn văn nguồn thu thập. Khi bất kỳ thành phần nào thay đổi, phải kiểm tra lại. Việc thay prompt v3.0.3 có thể khiến một audit cũ cần chạy lại lần đầu; không sử dụng cache cũ như phê duyệt.

### 2. Targeted claim repair

Nếu claim.excerpt không có nguyên văn trong nguồn hiện hành hoặc sai độ dài, chọn các đoạn nguồn có thật dài tối đa 20 token khoảng trắng, ưu tiên trùng từ với trích đoạn cũ/claim. Tối đa 8 lựa chọn mỗi claim, tối đa 6 claim trong một batch. AI nhận block chứa claim và chọn đoạn hỗ trợ toàn bộ claim, hoặc đánh dấu unsupported/uncertain. Với source_id tài liệu hợp lệ, không đổi sang tài liệu khác. Chỉ cập nhật source_id (legacy alias) và excerpt khi model chọn ID hợp lệ và Python xác minh lại. Giữ nguyên nội dung factual claim, câu văn, heading, prompt. Không tự chọn một đoạn có nhiều từ giống như bằng chứng ngữ nghĩa. Nếu không sửa được, vẫn giữ blocker, fallback sửa nội dung theo logic cũ khi phù hợp. Cuối cùng full quality/integrity review vẫn bắt buộc.

### 3. Append-only narrative repair

Khi lỗi cấu trúc duy nhất là thiếu tổng độ dài văn xuôi, các mục đã đủ phát triển, dùng patch chỉ thêm đoạn mới vào 1–3 mục ngắn nhất. Tính mục tiêu bổ sung từ số thiếu thực tế cộng đệm 60 từ, chia theo số mục. Đoạn bổ sung phải phân tích tình huống, trade-off, điều kiện quyết định hoặc phương pháp kiểm tra, không kéo dài bằng nội dung lặp. Không thay heading, đoạn văn cũ hay workflow. Kiểm tra số từ thật, giảm deficit, không phát sinh loại lỗi mới, không tăng số lỗi claim. Lưu từng phần tiến triển. Khi thiếu mục hoặc đoạn chưa phát triển thì tiếp tục dùng cơ chế structural patch cũ; không đổi floor của bài.

### 4. RSS and HTTP diagnostics

Fetcher hỗ trợ gzip với giới hạn cả kích thước nhận và giải nén; hỗ trợ robots.txt redirect tối đa 5 lượt, kiểm tra URL/DNS công khai và TLS theo cơ chế cũ, chặn HTTPS downgrade, loop, HTML giả robots, explicit disallow, IP riêng. Báo cáo phân biệt robots.txt HTTP status, lỗi kết nối và explicit robots exclusion. Không tắt/bỏ qua robots. Nếu website thực sự chặn crawler, phải sửa cấu hình feed/robots hợp lệ của Blogger hoặc cung cấp nguồn công khai được phép; không có cam kết RSS sẽ thành công chỉ từ bản sửa này. Khi index vẫn unavailable, logic fail-open mặc định của v3.0.2 tiếp tục hoạt động và cảnh báo thiếu độ phủ. Có thể bật strict index nếu chấp nhận hoãn sinh bài khi feed lỗi.

## Triển khai

Gói này áp dụng cho v3.0.2, chỉ chứa src, prompts, tests, README, docs được thay đổi. Giải nén vào root, commit; giữ nguyên config/, state/, output/, rejected/, reports/checkpoints/. Không thay GEMINI_MODELS, rate limits, Free Tier guard, lịch chạy, tiêu chuẩn quality 90/100, điểm sàn, độ sâu, originality hay prompt trials. `editorial_version` giữ 3.0.1 vì chuẩn nội dung không đổi, `application_version` là 3.0.3.

1. Chạy Validate project (no Gemini quota) trên commit mới.
2. Chạy AI Trend & Blog Intelligence: mode=full, max_articles=1, category= coding, topic=Voice Chat, product để trống. Đây là bộ lọc ưu tiên hoàn thiện Cursor đã gần đạt; filter có thể loại bớt nguồn và nếu không đủ nguồn thì chạy lại full không bộ lọc. Chỉ đặt Free Tier confirmation khi đã xác minh project không billing.
3. Kiểm tra `resumed_checkpoints`, `integrity_coverage_repairs` (anchor_options, remaining_ids), `claim_anchor_repairs`, `prose_append_repairs`, `published_feed`, `ready_output_paths`. Khi Cursor bị trùng bài đã đăng hoặc nguồn thay đổi, không cưỡng ép xuất bài. Nếu cần chọn ứng viên khác, bỏ các bộ lọc.
4. Bài ready nằm trong `output/.../article.md`, `article.html`, quality-report và prompt-test-report nếu áp dụng. Bản review trong rejected/checkpoints không phải bài đủ điều kiện. Không đăng tự động.

## Giới hạn

248 kiểm thử offline gồm mock provider; kiểm chứng lỗi cấu trúc và logic sửa đúng phạm vi, không chứng nhận chất lượng nội dung thực. Không có live Gemini credentials hoặc GitHub Actions runner để chạy lại thực tế. Không có toàn văn nguồn của lượt chạy trong state/report nên không thể duyệt thật claim của Caveman, hoặc khẳng định bài Cursor sẽ đạt sau khi reviewer đánh giá lại. Các anchor được chọn theo cửa sổ và từ vựng, có thể thiếu đoạn phù hợp; bài khi không đủ căn cứ vẫn phải DEFERRED. Nội dung thực vẫn cần người biên tập kiểm tra trước khi đăng.
