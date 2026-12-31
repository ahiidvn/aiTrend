---
title: Tái cấu trúc hệ thống DNS của GitHub với Excelsior và PowerDNS
seo_title: 'Tái cấu trúc hệ thống DNS GitHub: Xây dựng hạ tầng Excelsior'
slug: tai-cau-truc-he-thong-dns-github-excelsior-powerdns
description: Phân tích cách GitHub thiết kế lại hệ thống DNS nội bộ thông qua dự án Excelsior, loại bỏ điểm nghẽn từ kiến
  trúc cũ bằng hệ sinh thái PowerDNS.
category: coding
tags:
- GitHub
- DNS
- PowerDNS
- Architecture
- Excelsior
blogger_labels:
- Ứng dụng và Lập trình
- GitHub
- DNS
- PowerDNS
- Architecture
- Excelsior
primary_keyword: Re-architecting GitHub’s DNS
secondary_keywords:
- GitHub DNS architecture
- PowerDNS Excelsior
- GitHub internal DNS
semantic_keywords:
- Excelsior
- PowerDNS
- GitHub DNS
- PowerDNS Recursor
- PowerDNS Authoritative Server
- Lightning Stream
- Zone Updater
long_tail_keywords:
- tái cấu trúc hệ thống DNS GitHub
- kiến trúc Excelsior PowerDNS
- giải pháp thay thế Unbound và NSD
related_entities:
- GitHub
- PowerDNS
- Excelsior
- Azure
- Unbound
- NSD
- Amazon Route 53
- NS1
user_questions:
- Tại sao kiến trúc DNS cũ của GitHub lại dễ gặp sự cố khi xử lý lỗi?
- Hệ thống Excelsior giải quyết bài toán phức tạp này như thế nào bằng PowerDNS?
search_intent: Informational
content_type: Technology Explained
product_name: ''
product_id: github-blog
topic_id: c3acacabbe1ae697103bfcfd
event: 'Re-architecting GitHub’s DNS: Building a simpler, more resilient stack'
event_date: null
release_status: unknown
summary: Bài viết phân tích cách GitHub giải quyết bài toán phức tạp trong hạ tầng DNS nội bộ quy mô lớn bằng việc chuyển
  đổi sang kiến trúc Excelsior dựa trên PowerDNS.
generated_at: '2026-12-31T07:15:49.486720+00:00'
publication_date: null
last_verified_at: '2026-12-31T07:15:33.046429+00:00'
sources:
- https://blog.github.com/engineering/architecture-optimization/re-architecting-githubs-dns-building-a-simpler-more-resilient-stack/
cited_sources:
- https://blog.github.com/engineering/architecture-optimization/re-architecting-githubs-dns-building-a-simpler-more-resilient-stack/
suggested_internal_links: []
source_policy: official_primary_only
editorial_status: awaiting_human_review
ai_assisted: true
editorial_version: 3.3.2
integrity_review_passed: true
discovery_class: new_discovery
discovery_reason: Recently dated project or article; popularity not established
source_published_at: '2026-12-28T16:00:00+00:00'
source_updated_at: '2026-12-28T16:00:00+00:00'
risk_review_passed: true
release_state: machine_accepted
publication_qa_passed: true
generation_status: completed
quality_gate_status: passed
output_validation_status: passed
human_approval_status: pending
publication_state: unconfirmed
topic_kind: technical_explainer
strict_release_policy: strict-release-3.3.2
strict_release_audit_passed: true
article_digest: 7b6584fb41bd56d0ed43eb6da687c643c5cba062a4fcec4c235ecbf4b44f1bcd
evidence_digest: e8e4cccde509ffc16f0e6bdb1afe5e33de15114566be34bb9cf6fb54486a855e
verified_internal_links: []
prompt_trial_status: []
---

# Tái cấu trúc hệ thống DNS của GitHub với Excelsior và PowerDNS

Khi quy mô hạ tầng mở rộng từ các trung tâm dữ liệu bare-metal sang môi trường đám mây Azure, việc duy trì một hệ thống phân giải tên miền ổn định trở thành bài toán cốt lõi. Trong hạ tầng cũ của GitHub, một sự cố tra cứu tên miền nội bộ thường khó chẩn đoán do sự phụ thuộc lẫn nhau giữa nhiều hệ thống độc lập. Điều mình quan tâm ở đây là cách GitHub định hình lại bài toán kiến trúc này bằng cách thu gọn các lớp trung gian thay vì tiếp tục vá víu hệ thống cũ.

## Thách thức và điểm yếu của hạ tầng DNS phân tán

Khi một truy vấn tên miền nội bộ gặp sự cố tại GitHub, việc xác định nguyên nhân gốc rễ không phải lúc nào cũng đơn giản vì hệ thống cũ phụ thuộc vào nhiều thành phần độc lập [dfc5dd78d0a4fb3c]. Điều mình quan tâm là cách hạ tầng mạng phát triển từ một số ít trung tâm dữ liệu bare-metal sang môi trường Azure đã làm gia tăng đáng kể độ phức tạp vận hành [dfc5dd78d0a4fb3c]. Khi quy mô mở rộng, việc duy trì một hệ thống phân giải tên miền ổn định trở thành bài toán cốt lõi, trong đó mỗi thành phần lại nắm giữ một nhiệm vụ riêng biệt nhưng có sự liên kết chặt chẽ với nhau [dfc5dd78d0a4fb3c].

Cụ thể hơn, trong mô hình phân tán trước đây, Unbound đóng vai trò là tầng phân giải đệ quy và bộ nhớ đệm, chịu trách nhiệm tiếp nhận các truy vấn, tái sử dụng các câu trả lời đã lưu và chuyển tiếp các yêu cầu cần phân giải thẩm quyền [dfc5dd78d0a4fb3c]. Đứng ở lớp trung gian là NSD, đóng vai trò máy chủ danh quyền trung gian để trả lời cho các vùng đã cấu hình và tạo ra một lớp đệm giữa các bộ resolver với máy chủ chính ẩn giấu [dfc5dd78d0a4fb3c]. Trong khi đó, PowerDNS lại được sử dụng làm máy chủ chính ẩn giấu và nguồn dữ liệu danh quyền, lưu trữ thông tin vùng chuẩn mà lớp phục vụ lấy bản cập nhật [dfc5dd78d0a4fb3c]. Sự phức tạp này càng gia tăng khi kết hợp với hệ thống DNS công cộng sử dụng các nhà cung cấp bên ngoài như Amazon Route 53 và NS1 cho các vùng hướng ra internet, khiến mỗi nhà cung cấp đều có mô hình cấu hình và bề mặt giám sát riêng [dfc5dd78d0a4fb3c].

Thách thức lớn nhất không nằm ở bất kỳ hệ thống đơn lẻ nào mà xuất phát từ các điểm chuyển giao giữa chúng [dfc5dd78d0a4fb3c]. Một lỗi phân giải có thể bắt nguồn từ bộ nhớ đệm, lớp phục vụ trung gian, nguồn danh quyền hoặc đường dẫn đồng bộ kết nối chúng, khiến việc chẩn đoán sự cố trở nên khó khăn và phụ thuộc vào việc thấu hiểu cấu hình của cả ba hệ thống [dfc5dd78d0a4fb3c].

## Kiến trúc Excelsior: Hợp nhất bằng hệ sinh thái PowerDNS

Để giải quyết những điểm yếu cố hữu của mô hình phân tán, đội ngũ kỹ thuật tại GitHub đã thiết kế lại hệ thống nội bộ mang mã nguồn Excelsior nhằm chuẩn hóa toàn bộ hạ tầng trên một nền tảng duy nhất [dfc5dd78d0a4fb3c]. Thay vì duy trì nhiều phần mềm độc lập với các cơ chế giao tiếp phức tạp, PowerDNS được lựa chọn vì cung cấp đầy đủ mọi vai trò DNS cần thiết trong cùng một hệ sinh thái sản phẩm [dfc5dd78d0a4fb3c].

Trong kiến trúc mới này, PowerDNS Recursor chính thức thay thế Unbound để đảm nhận nhiệm vụ phân giải đệ quy và quản lý bộ nhớ đệm [dfc5dd78d0a4fb3c]. Song song đó, PowerDNS Authoritative Server được đưa vào để thay thế hoàn toàn NSD và lớp PowerDNS Authoritative cũ trước đây [dfc5dd78d0a4fb3c]. Sự hợp nhất này giúp loại bỏ các ranh giới rườm rà giữa các tầng phần mềm khác nhau, cho phép mỗi host trong hệ thống có thể trực tiếp xử lý các truy vấn từ các bản ghi có sẵn tại chỗ một cách đồng bộ và nhất quán hơn [dfc5dd78d0a4fb3c].

Việc gom cụm các vai trò cốt lõi vào một hệ sinh thái duy nhất không chỉ đơn giản hóa sơ đồ mạng mà còn làm giảm đáng kể các điểm chuyển giao trung gian từng gây ra sự cố khó dò trong quá trình vận hành trước đây [dfc5dd78d0a4fb3c]. Qua đó, đội ngũ vận hành có thể tập trung theo dõi các chỉ số quan sát từ một nền tảng thống nhất thay vì phải phân tích đồng thời nhiều hệ thống độc lập [dfc5dd78d0a4fb3c].

## Vượt qua giới hạn đồng bộ zone truyền thống

Điều mình quan tâm là phương án đồng bộ dữ liệu giữa các máy chủ trong hạ tầng mới xử lý các điểm nghẽn của cơ chế cũ như thế nào. Mô hình nhân bản DNS truyền thống thường phụ thuộc vào việc chuyển vùng đầy đủ hoặc gia tăng thông qua các giao thức AXFR và IXFR để sao chép dữ liệu từ máy chủ danh quyền chính sang các máy chủ phụ. Tuy nhiên, nếu áp dụng cách làm này, hệ thống sẽ tiếp tục duy trì cấu trúc phân cấp chủ-tớ mà đội ngũ kỹ thuật đang muốn loại bỏ [dfc5dd78d0a4fb3c]. Cơ chế đó đòi hỏi sự phối hợp phức tạp về quyền chuyển vùng, thông báo cập nhật, đồng bộ số thứ tự phiên bản và việc nắm rõ máy chủ nào chịu trách nhiệm sở hữu hoặc tiêu thụ dữ liệu.

Thay vào đó, hệ thống Excelsior chọn cách tách biệt rõ ràng giữa việc phân phối dữ liệu vùng và việc làm cho dữ liệu đó có thể truy vấn được trên từng host thông qua các thành phần chuyên biệt. Khi tập hợp các bản ghi thay đổi, một công cụ cập nhật vùng có tên là Zone Updater sẽ tự động viết lại cấu hình phân vùng chuyển tiếp của bộ phân giải đệ quy để các truy vấn hướng thẳng đến máy chủ danh quyền cục bộ [dfc5dd78d0a4fb3c]. Bộ phân giải sau đó có thể tải lại cấu hình mục tiêu mà không cần dựa vào các lệnh chuyển vùng truyền thống để phát hiện và sao chép thủ công [dfc5dd78d0a4fb3c]. Sự tách bạch giữa việc truyền tải trạng thái và điều phối máy chủ mang lại một mô hình đồng bộ dễ quan sát và kiểm soát hơn rất nhiều so với cách làm cũ.

## Chiến lược kiểm thử và bài học cho hạ tầng lớn

Việc thay thế toàn bộ kiến trúc DNS cốt lõi trong một hệ thống lớn đòi hỏi một chiến lược kiểm thử thực tế trước khi chuyển đổi lưu lượng chính thức. Trước khi định tuyến các truy vấn sản xuất sang ngăn xếp mới, đội ngũ GitHub đã tiến hành kiểm tra hành vi của hệ thống dựa trên các luồng truy vấn thực tế, so sánh phản hồi và quan sát hiệu năng dưới tải trọng tương đương môi trường thật [dfc5dd78d0a4fb3c]. Phương pháp chạy song song này cung cấp những bằng chứng thực tế rằng hệ thống đã hợp nhất có thể hoạt động chính xác và đáp ứng nhu cầu tải thực tế trước khi chính thức đóng vai trò phân giải chính [dfc5dd78d0a4fb3c].

Kết quả của quá trình này là một kiến trúc đơn giản hơn với ít điểm chuyển giao hơn, khả năng quan sát nhất quán hơn và một lộ trình chuyển đổi an toàn dựa trên dữ liệu thực tế [dfc5dd78d0a4fb3c]. Khi thiết kế lại các hệ thống hạ tầng mạng quy mô lớn, bài học cốt lõi không nằm ở việc tìm kiếm một công cụ vạn năng mà ở việc giảm thiểu các điểm phụ thuộc không cần thiết giữa các lớp phần mềm độc lập. Bằng cách quy chuẩn hóa các vai trò phân giải và danh quyền về một hệ sinh thái duy nhất, đội ngũ vận hành có thể chẩn đoán sự cố nhanh chóng hơn và giảm thiểu rủi ro khi thay đổi cấu hình hệ thống.

## Quy trình thực hành từng bước

*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*

### Bước 1: Phân tích cấu trúc phân giải hiện tại

**Đầu vào:** Sơ đồ các thành phần phân giải tên miền nội bộ và các điểm chuyển giao

**Thao tác:** Xác định rõ các lớp đệ quy, máy chủ danh quyền và cơ chế đồng bộ đang vận hành.

**Đầu ra mong đợi:** Danh sách các điểm phụ thuộc và rủi ro tiềm ẩn khi xảy ra sự cố tra cứu.

**Kiểm tra:** Kiểm tra sự phù hợp của sơ đồ luồng dữ liệu dựa trên tài liệu chính thức từ GitHub Blog về kiến trúc DNS cũ và mới.

**Chuyển tiếp:** Chuyển sang bước đánh giá phương án hợp nhất các lớp phần mềm.

## Kết luận

Việc tái cấu trúc hạ tầng DNS quy mô lớn qua dự án Excelsior cho thấy việc giảm bớt các lớp trung gian và hợp nhất công nghệ mang lại khả năng quan sát tốt hơn. Dù việc phụ thuộc vào một hệ sinh thái duy nhất đi kèm những cân nhắc riêng, đây là hướng đi thực tế để xử lý các điểm nghẽn hạ tầng lâu năm.

## Giới hạn và lưu ý

- Tài liệu gốc tập trung vào mô tả kiến trúc tổng quan mà không cung cấp số liệu benchmark chi tiết hoặc mã nguồn cấu hình từng bước.
- Các chi tiết về môi trường Azure cụ thể hoặc tham số dòng lệnh triển khai không nằm trong phạm vi công bố.
- Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.

*Bài viết có sử dụng AI hỗ trợ biên tập.*

## Nguồn tham khảo

- [Re-architecting GitHub’s DNS: Building a simpler, more resilient stack](<https://blog.github.com/engineering/architecture-optimization/re-architecting-githubs-dns-building-a-simpler-more-resilient-stack/>) — truy cập 2026-12-31.
