# AI Trend & Blog Intelligence — v3.3.2

## 1. Mục tiêu và quyết định release

**Provider-resilient Execution**: sửa scheduler và retry, không bổ sung gate nội dung. Bản nâng cấp là ứng viên triển khai để nghiệm thu production, chưa phải release đã được xác minh live. Mục tiêu cuối cùng không phải 100% run có file, mà 100% bài được duyệt xuất bản thực sự đạt chuẩn và tỷ lệ tạo bài thành công tăng dần. Không tự đăng Blogger.

Gói là overlay mã nguồn cho repository v3.3.1. Giữ config/, state/, .github/, secrets, lịch chạy, published index, history, model allowlist và rate profile. Không nạp checkpoint/bản thảo/cache editorial từ run trước. Đổi application/editorial/strict policy version marker thành 3.3.2, không đổi điều kiện kiểm duyệt.

## 2. Rà soát các run thực tế đã có

Nguồn: 7 report do người vận hành cung cấp, không đại diện mọi lần chạy. `generated_articles` là machine-ready, không chứng minh đăng lên Blogger.

| Version | Run | Requests | Reported tokens | Seconds | Ready | Status |
|---|---|---:|---:|---:|---:|---|
| 3.2.5 | 52763353913-1 | 125 | 1360185 | 2206.20 | 0 | QUALITY_REJECTED |
| 3.2.6 | 52775535489-1 | 35 | 335835 | 656.15 | 0 | DEFERRED |
| 3.2.7 | 52813422172-1 | 125 | 842615 | 2209.91 | 0 | DEFERRED |
| 3.2.8 | 52887394038-1 | 164 | 1860852 | 1014.14 | 0 | QUALITY_REJECTED |
| 3.2.9 | 52897528180-1 | 100 | 1086655 | 997.27 | 0 | DEFERRED |
| 3.3.0 | 52902605943-1 | 152 | 1644344 | 780.17 | 0 | DEFERRED |
| 3.3.1 | 52911191222-1 | 8 | 47487 | 391.33 | 0 | DEFERRED |
| Total | 7 supplied runs | 709 | 7177973 | 8255.17 | 0 | |

v3.3.1 chưa đi qua kiểm duyệt cuối: hai topic deferred, 0 manuscript, 0 strict audit, 5/8 request thành công, 3 HTTP 503. Chỉ Gemini 3.5 Flash-Lite còn khả dụng theo ledger, các model khác daily block, đủ response RPD hoặc cooldown 404. RPD còn lại 237 chỉ là upper bound từ local observations. Không chứng minh quota live.

DeepSeek: research 503 rồi thành công, prewrite và blueprint thành công, draft sections 1–2 lỗi 503. Wait 120.22s bị từ chối vì còn 119.20s. Sau đó pipeline bỏ tiến độ, chờ 120.23s cho cùng model rồi chuyển Niels. Niels research và finding repair thành công, prewrite 503; wait 120.64s bị từ chối vì reserve giả làm chỉ còn 118.97s. Run kết thúc trong 391.33/2220s. 241.03s là chờ, 1828.67s runtime an toàn chưa dùng. Không có thông tin Retry-After thật; kiểm thử 180s là synthetic negative regression từ lỗi adapter đã tái hiện.

## 3. Các thay đổi đã triển khai

### 3.1 Provider adapter (`src/ai.py`)

- Adaptive transient cooldown khi fresh-only và có deadline. Các lỗi HTTP 408/500/502/503/504 và timeout/connection được phân loại riêng; mỗi model có streak trong run. Backoff 5,10,20,40,60 giây, rồi mở circuit sau lỗi liên tiếp thứ 5. Transport trả response reset streak; response sai schema vẫn phải qua xử lý contract. Model có circuit mở không được sử dụng lại trong run. Mode tương thích giữ retry cũ, nhưng tuân thủ provider delay.
- Parse Retry-After không phân biệt hoa thường và Google RPC RetryInfo. Chờ tối thiểu giá trị provider, không rút ngắn nếu vượt ngưỡng nội bộ. Mandatory cooldown được giữ qua lần gọi/run sau, không tự rút ngắn bởi legacy migration. Ví dụ provider yêu cầu 180s: nếu `transient_wait_seconds=300`, deadline và ngân sách cho phép thì đợi >=180s; nếu cấu hình 150s, defer an toàn, không gọi lại ở 120s.
- 429 shared/không rõ phạm vi trong fresh deadline-bound run được bảo toàn theo phạm vi chung, không rotate để lách; lưu `provider_shared_rate_until`. Model-scoped daily block, shared daily quota, 401/403, 404, typed 400 vẫn xử lý riêng. Không đổi quota logic hay charge count; SDK retry vẫn tắt.
- Retry cùng stage trong chính lời gọi `ask`: giữ đối tượng research/plan/blueprint, draft slots và audit đã xử lý ở các caller. Telemetry `request_id` hash chính xác của yêu cầu; mỗi unique completed stage được tính tiến độ một lần. Không chuyển dữ liệu từ run khác. Đây là in-place continuation, **không** phải coroutine hoặc resume sau khi stack đã unwound.

### 3.2 Wait allocation

- Tổng cumulative wait tối đa **480s** (bao gồm local rate pacing, backoff và shared wait), candidate mặc định **240s**. Nếu có unique stage đã thành công, cần thêm thời gian, deadline còn đủ và không lấy phần reserve thực tế của queue, cho phép tăng candidate wait limit tới **360s**; tổng run không đổi. 480/360 là quyết định điều phối thực thi, không phải giới hạn request hoặc quota provider.
- Reserve 120s chỉ khi queue có item chưa dispatch và còn đủ thời gian tối thiểu; queue trống/hết lượt/thiếu runway giải phóng reserve. `wait_capacity` không đòi một giây thừa nếu model sẵn sàng. Jitter tùy chọn không được làm vượt giới hạn có thể dùng; mandatory wait không bị cắt. Hard runtime deadline và final runner reserve không đổi.
- `work_capacity_checks` báo estimate từ chi phí ứng viên đã đến review trong run, hoặc baseline planning 24 request fresh / 4 completion. Đây là heuristic, không phải số call chính xác cần còn lại. Pacing/headroom thấp được ghi báo cáo, không override ledger. Chưa tách hard cap 480s thành ngân sách pacing/backoff riêng; chỉ tách accounting để đo trên production và tránh nới giới hạn khi chưa có bằng chứng.

### 3.3 Pipeline (`src/main.py`)

- Không còn nhánh chờ `candidate_switch` và điều kiện một lần chuyển cứng nhắc. Sau khi stage-local recovery hết khả năng, queue gần ready vẫn có ưu tiên theo điều kiện thực tế; nếu xét topic mới phải có model khác sẵn sàng ngay. Nếu cùng model vẫn lỗi/cooldown thì dừng có lý do, không nghiên cứu lại chủ đề khác chỉ để chờ cùng provider. Candidate/research cap và runtime cap vẫn có hiệu lực.
- `editorial_interruptions` lưu tối đa 200 record kỹ thuật riêng với `editorial_attempts` (manuscript outcome), không thêm history/processed/pending. Deferral không tự cấp PASS hoặc ghi output ready.
- `generation_metrics`: stage continuations, stage interruptions, wait reallocations, circuit opens, research_candidates_started và wait_seconds_by_reason; không dùng số 0 audit defect để suy luận chất lượng nếu strict audit chưa chạy.

### 3.4 Không thay đổi quality contract

Không đổi prompt, score 90, mandatory floors, minimum depth, novelty, source integrity, claim entailment, technical QA, privacy guard, prompt trial, Strict Release hoặc Final Integrity. `content_audit.py`, `strict_release.py` chỉ đổi version marker. Không đổi `editorial.py`, `drafting.py`, `current_completion.py`, `claim_evidence.py`, `release_qa.py`, `model_quota.py` hoặc các validator còn lại.

## 4. Đối chiếu yêu cầu QA trước

| ID | Phạm vi | Trạng thái |
|---|---|---|
| DEV-01 | Adaptive Transient Backoff | Implemented, simulated regression |
| DEV-02 | Retry-After Compliance | Implemented, 5 transient HTTP codes + legacy and RPC tests |
| DEV-03 | Progress-aware Wait Budget | Implemented, exact budget incident replays |
| DEV-04 | Actual Queue Reserve | Implemented, empty/active queue and deadline tests |
| DEV-05 | Same-run Stage Continuation | Implemented in-place exact stage retry; not arbitrary stack resume |
| DEV-06 | Provider-aware Candidate Switch | Implemented, no same-model switch wait |
| DEV-07 | Adaptive Recovery Scheduler | Implemented bounded retry and circuit/queue/alternative eligibility |
| DEV-08 | Single-model Resilience | Offline E2E tested, 3 intermittent 503s |
| DEV-09 | Separate Wait Accounting | Implemented accounting; total wait cap unchanged |
| DEV-10 | Quota-aware Completion Admission | Enhanced advisory estimates; exact remaining call prediction not implemented |
| DEV-11 | Stage Interruption Telemetry | Implemented report and bounded diagnostic state |
| DEV-12 | Provider Circuit Breaker | Implemented 5 consecutive failures per model/run |
| DEV-13 | Preserve Editorial Quality | Validators unchanged apart from version IDs; regression suite required |
| DEV-14 | Production Incident Replay | Report/state extracts and virtual clock tests; successful responses simulated |
| DEV-15 | Live End-to-end Acceptance | PENDING; requires real repository and Gemini project |

## 5. Lộ trình có cổng nghiệm thu (không tiếp tục bump version theo mỗi run)

### A — Code freeze & offline acceptance (v3.3.2)

Verify zip/checksum. Compile source, all inherited/new regression tests, incident replay, no secret/config/state in package. Report simulated vs live separately. Không chỉ test validator; test đường pipeline deadline-bound với đúng một model và lỗi ở research/prewrite/draft, qua strict + final integrity + export và qa_acceptance.

### B — Controlled live run, cùng version

- Overlay root repo, giữ config, state, workflow và secret hiện tại. Nếu workflow đặt `AI_TREND_EXPECTED_VERSION`, đổi 3.3.2. Chạy job validate offline và kiểm tra application version, git SHA, provider Free Tier/rate profiles thật. Cấu hình `transient_recovery_rounds` > 0 (default 2; run 3.3.1 đã có retry). Không reset ledger hay tăng model limits.
- Chạy `full`, `max_articles=1`, filters trống; chọn thời điểm quota hợp lệ, tránh chạy dồn nhiều run cùng ngày Pacific. Kiểm tra reset theo report/AI Studio; không coi giờ reset là bảo đảm provider khỏe.
- Mốc B1: có manuscript và core QA; nếu chưa có, chỉ sửa blocker thực thi đã chứng minh bằng report/replay. Mốc B2: `generated_articles=1`, `ready_output_paths` có đúng bộ file của run mới; chạy `python -m src.qa_acceptance reports/<run-id>.json` trong GitHub Actions. Không dùng article cũ hoặc checkpoint. Mốc B3: người biên tập đọc nội dung, kiểm tra nguồn, mức độ hữu ích, độ chính xác kỹ thuật, SEO, bản HTML/MD. Chỉ sau khi đạt B3 mới xác nhận bài đủ chuẩn đăng. Không tự publish.
- Nếu lỗi 503 kéo dài/hết quota thì phân loại provider window, không coi đó là lỗi quality. Nếu provider khỏe nhưng không có ready, kiểm tra replay package gồm manuscript, evidence, strict decisions, issue codes và digest, chỉ sửa lỗi đã tái hiện. Không nâng version chỉ vì 0 bài ở một run.

### C — Stabilization (5–10 full runs, không chạy dồn)

Đo trên các run tự nhiên ở điều kiện provider khả dụng; giữ mục tiêu 1 bài/run để so sánh. Ghi tất cả run, kể cả lỗi provider. Metric đề xuất: ready/run, ready/assembled manuscript, editorial acceptance/ready, provider-deferred/run, request/token/ready, tỷ lệ stage recovered, strict contract defects/audit, elapsed/ready, thời gian theo reason. Không chia cho 0; dùng null nếu không có ready. Chỉ mục tiêu kiểm thử đề xuất: có ít nhất một bài ready được human-approved trước khi tăng cadence/volume; tăng dần tỷ lệ tạo bài theo baseline, 100% bài đăng được duyệt thủ công. Không cam kết tỷ lệ thành công tuyệt đối khi nguồn/provider không đủ.

### D — Measured optimization, sau B/C

Nếu còn bottleneck: ưu tiên giảm context lặp bằng exact evidence/record registry, stable IDs, tách contract vs content, không cắt chứng cứ cần kiểm duyệt. Xem pacing và provider backoff riêng; chỉ đề xuất thay cap hoặc pacing policy khi có dữ liệu. Nếu chủ đề lặp nhưng không đạt chuẩn, phân tích feasibility và current-scan ranking trong cùng run, không đưa backlog vào fresh-only. Mọi thay đổi cần replay cũ + test âm tính + nghiệm thu bài live. Không rewrite toàn hệ thống, không thêm gate trừ khi có lỗi nội dung thực sự chưa được chặn.

## 6. Giới hạn đã biết

Không có source/evidence/manuscript đầy đủ của run 52911191222-1 (run dừng trước draft), không có header lỗi Google, không có production config/workflow hoặc API credential trong gói. Các fixture dùng telemetry thật và phản hồi synthetic. Không thể kết luận lỗi 503 phía Google sẽ giảm, xác minh live quota/model, cam kết Gemini sẽ tạo bài đúng, hoặc chứng minh mọi QA fix 3.3.1 đã hoạt động trên live. Full suite kiểm tra hành vi offline; machine-ready không phải human-approved. Stage retry chỉ trong cùng invocation; nếu deadline/circuit/quota không cho phép, output vẫn có thể bằng 0.
