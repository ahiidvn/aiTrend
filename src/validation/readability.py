"""Readability, aHí style and AI-stereotype heuristics (Python-measured, no AI).

Everything here is a *measurement* of the Markdown body (with internal [S#] codes): counts, ratios and
the offending snippets, so the Quality Gate can apply calibrated caps and the writer gets concrete revision
instructions. Calibration lives in ``tests/test_qa_editorial_*.py`` (a genuinely good analytical article must
not trip these signals; generic AI boilerplate, tip listicles and padded drafts must).

Signals (all normalised per 1,000 words where a density makes sense):

* ``cliches`` / ``ai_phrase_hits``  — formulaic Vietnamese boilerplate that never belongs in aHí writing
  ("Trong thời đại…", "Hãy cùng…", "Không thể phủ nhận", "Tóm lại", "kỷ nguyên mới"…);
* ``ai_soft_hits``                 — stock phrases acceptable once, stereotyped in density ("đóng vai trò quan
  trọng", "mở ra cơ hội", evaluative adjective triplets "nhanh, gọn và hiệu quả"…);
* ``generic_opening`` / ``recap_ending`` / ``generic_headings`` / ``pros_cons_template``;
* ``transition_openers``           — sentences opening with "Bên cạnh đó", "Ngoài ra", "Điều này"…;
* ``rhetorical_questions``, ``hedges``, ``bold_spans``, ``emoji_count``;
* ``generic_sections``             — H2 sections with no concrete specific (number, version, inline code, code
  block, quotation, named entity other than the topic's own entities);
* ``stance_sentences``             — first-person editorial judgements ("mình cho rằng…", "aHí đánh giá…");
* ``tip_heading_ratio`` / ``list_word_share`` — "list of tips" structure;
* ``repeated_sentences`` / ``repetition_ratio`` — padding by near-duplicate sentences;
* ``promised_code_missing``        — "đoạn mã dưới đây:" followed by no code block.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass, field

from src.seo.meta import EMOJI
from src.utils.text import (
    FENCE_ANY,
    INLINE_CODE,
    markdown_to_plain,
    nfc,
    split_paragraphs,
    split_sentences,
    strip_inline_code,
)

# --------------------------------------------------------------------------- phrase lexicons
# Sáo ngữ "cứng": công thức mở/kết/độn chữ không bao giờ hợp văn phong aHí (so khớp giữ dấu, theo ranh giới từ).
CLICHES = [
    "trong thời đại công nghệ 4.0", "trong thời đại công nghệ số", "trong thời đại công nghệ", "trong thời đại số",
    "trong kỷ nguyên số", "cách mạng công nghiệp 4.0", "như vũ bão", "hãy cùng", "cùng tìm hiểu", "cùng khám phá",
    "bài viết này sẽ", "trong bài viết này", "bài viết dưới đây", "tóm lại", "nhìn chung", "tổng kết lại",
    "không thể phủ nhận", "như chúng ta đã biết", "như chúng ta đều biết", "không còn xa lạ", "vô cùng quan trọng",
    "hy vọng bài viết", "hy vọng qua bài viết", "qua bài viết", "trên đây là", "đừng quên theo dõi", "đừng bỏ lỡ",
    "chắc chắn bạn sẽ", "thay đổi cuộc chơi", "kỷ nguyên mới", "mang tính cách mạng", "bước tiến vượt bậc",
    "đột phá chưa từng có", "chưa từng có tiền lệ", "chìa khóa giúp", "chìa khóa vàng", "giải pháp toàn diện",
    "tất tần tật", "mọi điều bạn cần biết", "vô cùng hữu ích", "một cách nhanh chóng và hiệu quả",
]
# Cụm "mềm": dùng một lần thì được, dày đặc là dấu hiệu văn mẫu AI.
SOFT_MARKERS = [
    "đóng vai trò quan trọng", "đóng vai trò then chốt", "mở ra cơ hội", "mở ra nhiều cơ hội", "ngày càng phổ biến",
    "ngày càng phát triển", "phát triển mạnh mẽ", "một cách hiệu quả", "một cách đáng kể", "nâng cao trải nghiệm",
    "có thể nói", "có thể thấy", "điều này cho thấy", "điều quan trọng là", "không chỉ vậy", "hứa hẹn sẽ",
    "xu hướng tất yếu", "không thể thiếu", "góp phần", "mang lại nhiều lợi ích", "mang lại trải nghiệm",
    "thân thiện với người dùng", "đáp ứng nhu cầu", "tầm quan trọng của", "một số hạn chế nhất định",
    "trong thời gian tới", "nhanh chóng và hiệu quả", "chắc chắn sẽ", "tín hiệu tích cực", "đón đầu xu hướng",
]
HEDGES = ["có lẽ", "dường như", "có vẻ như", "ở một mức độ nào đó", "phần nào", "nhất định", "tương đối",
          "có thể sẽ", "khá là", "không hẳn"]
# Từ nhấn mạnh/cường điệu: văn AI tiếng Việt rải dày đặc ("khắc phục triệt để", "hoàn toàn", "tuyệt đối",
# "cực kỳ nghiêm ngặt") thay cho điều kiện/số liệu — E2E 30/11/2026: 8/1.000 từ. Spec §9: không cường điệu hóa.
INTENSIFIERS = ["hoàn toàn", "tuyệt đối", "triệt để", "cực kỳ", "cực kì", "vô cùng", "lập tức", "hết sức",
                "hoàn hảo", "đáng kinh ngạc", "vượt trội", "siêu việt", "tuyệt vời", "mạnh mẽ"]
# Viện dẫn bằng chứng mơ hồ không nêu nguồn ("thực tế triển khai tại nhiều nhóm … cho thấy", "nhiều chuyên gia cho
# rằng") — dạng bịa bằng chứng phổ biến của văn AI; chỉ tính khi câu KHÔNG có mã nguồn [S#] (E2E 30/11/2026).
_VAGUE_EVIDENCE = re.compile(
    r"(?:(?:^|[,;:]\s+|(?<!\w)(?:nhưng|song)\s+)\W*thực tế"  # "Thực tế … cho thấy" (không phải "ảnh thực tế")
    r"(?:\s+(?:triển khai|áp dụng|sử dụng|vận hành))?(?:\s+(?:tại|ở|của)\s+[^,.;]{1,50})?"
    r"\s+(?:đã\s+)?(?:cho thấy|chứng minh)"
    r"|(?<!\w)(?:nhiều|các|giới|đa số|phần lớn|một bộ phận|một số)\s+(?:các\s+)?(?:chuyên gia|nhà phân tích|"
    r"phân tích|nhà nghiên cứu|nghiên cứu|khảo sát|báo cáo|thống kê|doanh nghiệp|công ty|nhóm phát triển|đội ngũ|"
    r"kỹ sư|người dùng|người làm nghề|nhà đầu tư|đầu tư|đánh giá|thử nghiệm)"
    r"(?:\s+[^,.;]{0,60}?)?\s+(?:đã\s+)?(?:cho thấy|chỉ ra|chứng minh|khẳng định|ghi nhận|thừa nhận|tin rằng|"
    r"cho rằng|nhận định|đánh giá|đưa ra|lo ngại|cảnh báo|phản biện|lập luận)"
    r"|(?<!\w)(?:theo|dựa trên)\s+(?:các|nhiều|một số)\s+(?:chuyên gia|nghiên cứu|khảo sát|thống kê|báo cáo)"
    r"(?!\s+(?:của|từ|do))"
    r"|(?<!\w)ai cũng biết|(?<!\w)đã được chứng minh(?:\s+là)?)(?!\w)", re.I)
_CITE_MARK = re.compile(r"\[S\d+\]")
TRANSITIONS = ["bên cạnh đó", "ngoài ra", "hơn nữa", "thêm vào đó", "không chỉ vậy", "điều này", "có thể nói",
               "có thể thấy", "nhìn chung", "tóm lại", "đặc biệt", "thứ nhất", "thứ hai", "thứ ba", "trước hết",
               "tiếp theo", "cuối cùng", "mặt khác", "như vậy"]
# Từ đánh giá hay gặp trong "bộ ba tính từ" của văn mẫu: "gọn gàng, khoa học và đẹp mắt".
_EVALUATIVE = frozenset("""nhanh nhanh-chóng hiệu-quả gọn-gàng đẹp-mắt khoa-học hiện-đại chuyên-nghiệp thân-thiện
tiện-lợi linh-hoạt mạnh-mẽ an-toàn tiết-kiệm dễ-dàng dễ-sử-dụng toàn-diện tối-ưu ổn-định mượt-mà hài-hòa thông-minh
sáng-tạo độc-đáo hấp-dẫn thời-gian công-sức chi-phí đơn-giản tiện-dụng bền-vững chính-xác""".split())


def _phrase_regex(phrases: list[str]) -> re.Pattern[str]:
    ordered = sorted(set(phrases), key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(p) for p in ordered) + r")(?!\w)")


# So khớp GIỮ NGUYÊN dấu và theo ranh giới từ: "hay cũng" không phải "hãy cùng", "cũng tìm hiểu" không phải
# "cùng tìm hiểu".
_CLICHE_PATTERNS = [(c, re.compile(r"(?<!\w)" + re.escape(c) + r"(?!\w)")) for c in CLICHES]
_SOFT = _phrase_regex(SOFT_MARKERS)
_HEDGE = _phrase_regex(HEDGES)
_INTENSIFIER = _phrase_regex(INTENSIFIERS)
_TRANSITION_START = re.compile(r"^(?:" + "|".join(re.escape(t) for t in sorted(TRANSITIONS, key=len, reverse=True))
                               + r")(?!\w)")
_TRIPLET = re.compile(r"(?<!\w)([\wÀ-ỹ]+(?: [\wÀ-ỹ]+)?), ([\wÀ-ỹ]+(?: [\wÀ-ỹ]+)?) (?:và|hay|cùng) "
                      r"([\wÀ-ỹ]+(?: [\wÀ-ỹ]+)?)(?!\w)")

GENERIC_OPENING = re.compile(
    r"^(?:trong (?:thời đại|bối cảnh|kỷ nguyên)|ngày nay|hiện nay|thời gian gần đây|công nghệ (?:đang|ngày càng)|"
    r"bạn (?:đã bao giờ|có bao giờ)|có bao giờ bạn|như chúng ta (?:đã|đều) biết|không thể phủ nhận|"
    r"thế giới công nghệ|cùng với sự phát triển|với sự phát triển|"
    # Danh từ hóa mở bài kiểu AI (E2E 30/11–01/12/2026: "Sự xuất hiện của…", "Sự bùng nổ của…")
    r"sự (?:xuất hiện|bùng nổ|ra đời|trỗi dậy|lên ngôi|phát triển (?:mạnh mẽ|vượt bậc|nhanh chóng)) của)", re.I)
# Khuôn heading lặp lại giữa các bài của model (E2E: "Cú sốc…" ở 4/10 bài, "Giải phẫu/Giải mã/Bóc tách/Vạch trần…",
# "Nhãn: Khi …"): heading phải là nhận định cụ thể bằng lời thường, không phải công thức giật tít.
_FORMULA_HEADING = re.compile(
    r"^(?:cú (?:sốc|phanh|hích|đấm|chốt|lừa|bẻ lái|nổ)|giải phẫu|giải mã|bóc tách|bóc trần|vạch trần|đọc vị|mổ xẻ|"
    r"sự thật (?:đằng sau|về)|"
    r"bí mật (?:đằng sau|của)|cơn địa chấn|canh bạc|cuộc chiến)(?!\w)|^[^:]{3,80}:\s*khi(?!\w)(?!\s+nào)"
    # Mục kết mặc định "… cho lập trình viên/đội ngũ kỹ thuật/doanh nghiệp (tại) Việt Nam" (E2E #7, #8)
    r"|(?:lập trình viên|kỹ sư|doanh nghiệp|đội ngũ|cộng đồng|người dùng|nhà phát triển)[^:]{0,60}?Việt Nam\s*$",
    re.I)
_RECAP_HEADING = re.compile(r"^(?:kết luận|lời kết|tổng kết|tóm lại|tóm tắt|kết bài|thay lời kết|"
                            r"những điểm chính|tổng quan lại)\b", re.I)
_RECAP_PHRASE = re.compile(r"(?<!\w)(?:tóm lại|nhìn chung|tổng kết lại|qua bài viết|hy vọng bài viết|trên đây là|"
                           r"như vậy,? có thể thấy|bài viết đã (?:giúp|trình bày|phân tích))(?!\w)", re.I)
_GENERIC_HEADING = re.compile(
    r"^(?:giới thiệu|tổng quan|kết luận|lời kết|tổng kết|tóm tắt|lời mở đầu|ưu điểm|nhược điểm|ưu và nhược|"
    r"ưu nhược điểm|lợi ích|những lợi ích|tương lai của|câu hỏi thường gặp|faq|thông tin chi tiết|"
    r"những điều cần biết|tác động của|ý nghĩa của|những lưu ý|lưu ý khi|cách sử dụng .{0,40}hiệu quả)"
    r"|(?:là gì|có gì đặc biệt|có gì mới|có ý nghĩa gì[^?]*)\??$", re.I)
_TIP_HEADING = re.compile(r"^(?:\d+[.):]\s|(?:mẹo|bí quyết|tip|thủ thuật)\s*(?:số\s*)?\d*\b)", re.I)
_PROS = re.compile(r"(?<!\w)ưu điểm(?!\w)", re.I)
_CONS = re.compile(r"(?<!\w)(?:nhược điểm|khuyết điểm)(?!\w)", re.I)

_STANCE = re.compile(
    r"(?<!\w)(?:(?:mình|aHí)\s+(?:cho rằng|nghĩ|thấy|tin|đánh giá|đề xuất|chọn|không đồng ý|đồng ý|khuyên|"
    r"ưu tiên|không xem|xem|sẽ chọn|sẽ dùng|sẽ làm|không nghi ngờ|nghiêng về|muốn nhấn mạnh|không khuyên|"
    r"phản đối|ủng hộ)|theo mình|với mình|câu trả lời của mình|quan điểm của mình|điều mình|góc nhìn của mình|"
    r"theo aHí|góc nhìn của aHí|điều aHí|quy tắc mình|lựa chọn của mình|đánh giá của mình"
    # Nhận định không ngôi (chính kiến nằm trong lập luận, không cần tự xưng): "chỉ đáng dùng khi", "bạn chưa nên",
    # "điểm mấu chốt là", "lựa chọn hợp lý", "sai lầm phổ biến"…
    r"|(?:không|chưa|chỉ)\s+đáng\s+(?:dùng|thử|đầu tư|nâng cấp|bận tâm|cân nhắc|lo ngại|đánh đổi)"
    r"|(?:chưa|không) nên vội|(?:chưa|không) cần vội"
    r"|nếu (?:bạn|doanh nghiệp|đội ngũ|nhóm|tổ chức)[^.;]{3,160}?(?:chưa|không) (?:cần|nên)"
    r"|là (?:chưa|không) cần thiết|là bước (?:đi )?bắt buộc"
    r"|(?:sẽ )?là (?:một )?bước đi (?:chiến lược|lãng phí|đúng|sai|hợp lý|vội vàng|khôn ngoan)"
    r"|có thể lập luận rằng|lập luận (?:này|đó) bỏ qua|không đơn thuần là|thực chất (?:là|chỉ là)"
    r"|chưa bao giờ là|đánh đổi (?:thật sự|thực sự) (?:là|nằm ở)"
    r"|(?:không|chưa) nên (?:áp dụng|vội|chuyển|nâng cấp|đầu tư)[^.;]{0,30}?(?:cứng nhắc|ngay|toàn bộ|vội)"
    r"|điểm mấu chốt(?: là)?|vấn đề thật sự|câu hỏi đúng|lựa chọn hợp lý|cách tiếp cận đúng"
    r"|sai lầm (?:phổ biến|lớn nhất)"
    r"|quan trọng hơn (?:nhiều )?(?:so với|là)|đánh giá công bằng|kết luận (?:thực tế|hợp lý))(?!\w)", re.I)
# Câu khuôn tự xưng (E2E: "Mình cho rằng…" tới 5 lần/bài, "Từ góc nhìn của aHí…" 11/21 bài) và tự nhận chuyên gia:
# chính kiến phải nằm ở lập luận, không ở việc lặp lại đại từ hay tự giới thiệu.
# Nhận định không ngôi = từ phán đoán + điều kiện/đối lập trong cùng câu ("Nếu bạn vận hành…, mô hình này sẽ không
# đáp ứng được…", "…nên áp dụng…; tuy nhiên… vẫn bắt buộc…"). Câu khuyên mẫu "Bạn nên dùng X." không có vế cân nhắc.
_JUDGEMENT = re.compile(
    r"(?<!\w)(?:nên|không nên|chưa nên|bắt buộc|đáng|lãng phí|hướng đi|bước đi|sai lầm|hợp lý|phù hợp|"
    r"không phù hợp|không đủ|không đáp ứng|đáp ứng đủ|hiệu quả hơn|rủi ro hơn|đánh đổi|thắng|thua thiệt)(?!\w)", re.I)
_WEIGHING = re.compile(r"(?<!\w)(?:nếu|ngược lại|tuy nhiên|chỉ khi|trừ khi|thay vì|dù vậy|miễn là|trong khi)(?!\w)",
                       re.I)


def is_stance(sentence: str) -> bool:
    """An editorial judgement: a stance phrase, or a judgement word weighed by a condition/contrast."""
    return bool(_STANCE.search(sentence) or (_JUDGEMENT.search(sentence) and _WEIGHING.search(sentence)))


_SELF_FORMULA = re.compile(
    r"(?<!\w)(?:mình (?:cho rằng|nghĩ rằng|nghĩ|tin rằng|đánh giá|khuyên bạn|khuyên)|theo (?:góc nhìn )?(?:của )?mình|"
    r"(?:từ|theo|dưới) góc nhìn (?:của )?(?:aHí|mình)|aHí (?:cho rằng|đánh giá|tin rằng|khuyên))(?!\w)", re.I)
_EXPERT_CLAIM = re.compile(
    r"(?<!\w)(?:với|bằng) (?:kinh nghiệm|nhiều năm) (?:(?:\w+\s+){0,3})?(?:làm|trong|của)|(?:là|với tư cách) (?:một )?"
    r"(?:chuyên gia|người làm nghề lâu năm|người trong nghề)|theo kinh nghiệm (?:của )?(?:mình|aHí)|"
    r"(?:mình|aHí) (?:đã từng|nhiều năm) (?:làm|triển khai|xây dựng)", re.I)
_REASONING = _phrase_regex([
    "vì", "bởi vì", "bởi", "do đó", "vì vậy", "vì thế", "nghĩa là", "tức là", "khiến", "dẫn tới", "dẫn đến",
    "nhờ", "thay vì", "trong khi", "nếu", "chỉ khi", "miễn là", "trừ khi", "hệ quả", "cái giá", "đánh đổi",
    "chứ không", "nên",
])
_CODE_NOUN = re.compile(r"(?<!\w)(?:đoạn|khối|tệp|file|mẫu)\s+(?:\w+\s+){0,2}?(?:mã|code|css|html|javascript|js|"
                        r"python|sql|script|lệnh|prompt|json|yaml|xml)(?!\w)|(?<!\w)(?:prompt|lệnh|mã|code)"
                        r"(?:\s+[\wÀ-ỹ]+){0,3}?\s+(?:sau|dưới đây|sau đây|như sau|bên dưới)(?!\w)", re.I)
_POINTER = re.compile(r"(?:dưới đây|sau đây|như sau|bên dưới)|:\s*$", re.I)

# Câu tác giả (mình/aHí/tôi) tự nhận đã dùng thử/kiểm thử/triển khai. Loại trừ "tự mình", "bạn … mình"
# (phản thân: "bạn tự mình thử nghiệm") và "cho/để/giúp mình".
FABRICATED_EXPERIENCE = re.compile(
    r"(?<!tự )(?<!bạn )(?<!cho )(?<!để )(?<!giúp )(?<!chính )(?<![\w])(mình|aHí|tôi)\s+"
    r"(?:đã\s+|từng\s+|vừa\s+|có\s+)?(?:tự\s+)?"
    r"(dùng thử|thử nghiệm|test thử|trải nghiệm thực tế|cài đặt thử|cài thử|chạy thử|triển khai cho|benchmark|"
    r"đo đạc|kiểm thử)(?!\w)",
    re.I,
)
# Cụm sở hữu "của mình" chỉ là bịa trải nghiệm khi chủ ngữ là tác giả; với "bạn …", câu mệnh lệnh ("hãy kiểm tra
# dự án của mình") hay chủ ngữ là bên thứ ba ("các nhà phát triển … dự án của mình") thì "của mình" là phản thân.
_OWN_WORK = re.compile(
    r"(?<!\w)(dự án của mình|khách hàng của mình|kinh nghiệm thực tế của mình|khi mình làm việc tại|"
    r"qua nhiều năm làm)(?!\w)", re.I)
_READER_CONTEXT = re.compile(
    r"(?<!\w)(bạn|các bạn|người đọc|độc giả|hãy|đừng|mỗi người|ai cũng|nhà phát triển|lập trình viên|"
    r"nhà thiết kế|người dùng|người làm|doanh nghiệp|công ty|đội ngũ|họ|mọi người|quản trị viên)(?!\w)", re.I)
_AUTHOR_CONTEXT = re.compile(r"(?<!\w)(mình|aHí|tôi)\s+(?:đã|từng|vừa)(?!\w)", re.I)
_QUOTED = re.compile(r"[\"“][^\"”]*[\"”]")
_LIST_LINE = re.compile(r"^\s*([-*+]|\d+[.)])\s+")
_EMOJI = EMOJI
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__")
_CITE = re.compile(r"\[(?:S|L)\d+\]")
_WORD = re.compile(r"\w[\w.+#-]*")
_CLICHE_ANY = _phrase_regex(CLICHES)  # đếm không chồng lấn ("trong thời đại công nghệ số" là MỘT lần)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?:\s?%)?")
_QUOTE_SPAN = re.compile(r"[\"“][^\"”\n]{6,}[\"”]")
_GENERIC_ENTITIES = frozenset({"việt nam", "internet", "web", "website", "ahí", "ahi", "mình", "bạn"})

# Ngưỡng hiệu chỉnh (xem tests/test_qa_editorial_style.py).
NEAR_DUPLICATE_JACCARD = 0.6
MIN_SECTION_WORDS = 90


@dataclass
class SectionProfile:
    heading: str
    words: int = 0
    specifics: int = 0
    reasoning: int = 0
    stance: int = 0
    questions: int = 0
    generic_heading: bool = False


@dataclass
class ReadabilityReport:
    paragraphs: int = 0
    list_lines: int = 0
    list_ratio: float = 0.0
    single_sentence_paragraphs: int = 0
    single_sentence_ratio: float = 0.0
    avg_sentence_words: float = 0.0
    long_sentences: int = 0
    cliches: list[str] = field(default_factory=list)
    fabricated_experience: list[str] = field(default_factory=list)
    emoji_count: int = 0
    blockquotes: int = 0
    tables: int = 0
    pronoun_minh: int = 0
    pronoun_ahi: int = 0
    # ---- văn mẫu AI / chiều sâu (đo bằng Python)
    words: int = 0
    sentences: int = 0
    ai_phrase_hits: int = 0  # số lần xuất hiện sáo ngữ "cứng"
    ai_phrase_per_1k: float = 0.0
    ai_soft_hits: int = 0  # cụm mềm + bộ ba tính từ đánh giá
    ai_soft_per_1k: float = 0.0
    soft_phrases: list[str] = field(default_factory=list)
    evaluative_triplets: list[str] = field(default_factory=list)
    generic_opening: str = ""
    recap_ending: str = ""
    generic_headings: list[str] = field(default_factory=list)
    formula_headings: list[str] = field(default_factory=list)  # heading công thức "Cú sốc…", "Giải mã…", "X: Khi …"
    pros_cons_template: bool = False
    transition_openers: dict[str, int] = field(default_factory=dict)
    transition_opener_ratio: float = 0.0
    rhetorical_questions: int = 0
    question_sections: int = 0
    hedges: int = 0
    hedge_per_1k: float = 0.0
    intensifiers: int = 0
    intensifier_per_1k: float = 0.0
    intensifier_words: list[str] = field(default_factory=list)
    bold_spans: int = 0
    bold_per_1k: float = 0.0
    h2_count: int = 0
    tip_heading_ratio: float = 0.0
    list_word_share: float = 0.0
    sections: list[SectionProfile] = field(default_factory=list)
    generic_sections: list[str] = field(default_factory=list)  # H2 không có chi tiết cụ thể nào
    claimless_sections: list[str] = field(default_factory=list)  # H2 không có lập luận/nhận định nào
    reasoning_per_1k: float = 0.0
    stance_sentences: int = 0
    self_formula_sentences: int = 0  # câu khuôn tự xưng ("Mình cho rằng…", "Từ góc nhìn của aHí…")
    expertise_claims: list[str] = field(default_factory=list)  # câu tự nhận chuyên gia/kinh nghiệm
    repeated_sentences: list[str] = field(default_factory=list)
    repeated_words: int = 0
    repetition_ratio: float = 0.0
    paragraph_length_cv: float = 0.0
    promised_code_missing: list[str] = field(default_factory=list)
    foreign_script: list[str] = field(default_factory=list)  # ký tự chữ viết lạ (đầu ra hỏng) trong văn xuôi
    vague_evidence: list[str] = field(default_factory=list)  # câu viện dẫn mơ hồ ("nhiều chuyên gia…") không có [S#]
    plain: str = field(default="", repr=False)  # văn bản thuần (đối chiếu trích dẫn bằng chứng của AI reviewer)

    # ------------------------------------------------------------------ derived verdicts
    @property
    def effective_words(self) -> int:
        """Words after removing near-duplicate sentences (padding does not count toward length)."""
        return max(0, self.words - self.repeated_words)

    @property
    def boilerplate_signals(self) -> list[str]:
        """Independent, objective signs of generic AI boilerplate (used for the mandatory check)."""
        signals = []
        if self.ai_phrase_hits >= 2:
            signals.append(f"{self.ai_phrase_hits} sáo ngữ ({self.ai_phrase_per_1k:g}/1.000 từ): "
                           + ", ".join(self.cliches[:5]))
        if self.generic_opening:
            signals.append(f"mở bài sáo rỗng ('{self.generic_opening}')")
        if self.recap_ending:
            signals.append(f"kết bài tóm tắt lại ('{self.recap_ending}')")
        if len(self.generic_headings) >= 2:
            signals.append("heading chung chung: " + ", ".join(f"'{h}'" for h in self.generic_headings[:4]))
        if self.pros_cons_template:
            signals.append("khuôn 'Ưu điểm/Nhược điểm' đối xứng")
        if self.ai_soft_per_1k >= 8:
            signals.append(f"mật độ cụm văn mẫu {self.ai_soft_per_1k:g}/1.000 từ")
        if self.transition_opener_ratio >= 0.2:
            signals.append(f"{self.transition_opener_ratio:.0%} câu mở bằng từ nối rập khuôn")
        return signals

    @property
    def tips_structure(self) -> bool:
        """'List of tips' layout: most H2 are numbered tips, or most words sit in bullet lists."""
        return (self.h2_count >= 5 and self.tip_heading_ratio >= 0.5) or self.list_word_share >= 0.35

    @property
    def bullets_dominate(self) -> bool:
        """Objective: the article is mostly bullet points (no prose, or >= half of the words in lists)."""
        return self.list_word_share >= 0.5 or (self.paragraphs == 0 and self.list_lines > 0)

    def summary_line(self) -> str:
        """One line for the AI Quality Reviewer's Python-check summary (objective facts, Vietnamese)."""
        parts = [
            f"sáo ngữ {self.ai_phrase_hits} lần ({self.ai_phrase_per_1k:g}/1.000 từ)",
            f"cụm văn mẫu {self.ai_soft_hits} ({self.ai_soft_per_1k:g}/1.000 từ)",
            f"câu mở bằng từ nối {self.transition_opener_ratio:.0%}",
            f"câu hỏi tu từ {self.rhetorical_questions}",
            f"từ cường điệu {self.intensifiers} ({self.intensifier_per_1k:g}/1.000 từ)",
            f"câu nêu chính kiến của aHí {self.stance_sentences}",
            f"mục H2 thiếu chi tiết cụ thể {len(self.generic_sections)}/{self.h2_count}",
            f"câu lặp ý {len(self.repeated_sentences)} ({self.repetition_ratio:.0%} số từ)",
        ]
        if self.generic_opening:
            parts.append("mở bài sáo rỗng")
        if self.recap_ending:
            parts.append("kết bài tóm tắt lại")
        if self.tips_structure:
            parts.append("cấu trúc danh sách mẹo")
        return "- Văn mẫu/chiều sâu: " + "; ".join(parts)


def find_cliches(text: str) -> list[str]:
    lowered = nfc(text).lower()
    return [c for c, pattern in _CLICHE_PATTERNS if pattern.search(lowered)]


def count_cliches(text: str) -> int:
    return len(_CLICHE_ANY.findall(nfc(text).lower()))


def find_fabricated_experience(plain_text: str) -> list[str]:
    """Sentences where the AUTHOR claims hands-on experience the dossier cannot back.

    Quoted speech (a CEO saying "tôi đã thử nghiệm…") is ignored."""
    found: list[str] = []
    for sentence in split_sentences(plain_text):
        unquoted = _QUOTED.sub(" ", sentence)
        found.extend(m.group(0) for m in FABRICATED_EXPERIENCE.finditer(unquoted))
        for match in _OWN_WORK.finditer(unquoted):
            if _READER_CONTEXT.search(unquoted) and not _AUTHOR_CONTEXT.search(unquoted):
                continue  # "Bạn nên báo cho khách hàng của mình…" — phản thân, không phải trải nghiệm của aHí
            found.append(match.group(0))
    return found


# --------------------------------------------------------------------------- helpers
def _per_1k(count: int, words: int) -> float:
    return round(count * 1000 / words, 2) if words else 0.0


def _prose(markdown: str) -> str:
    """Markdown without code (fenced + inline), citation codes and link targets — for phrase counting."""
    text = FENCE_ANY.sub("\n\n", nfc(markdown))
    return _CITE.sub("", INLINE_CODE.sub(" ", text))


def _clean_sentence(sentence: str) -> str:
    return re.sub(r"^[\s\"“'(*_>-]+", "", sentence).strip()


def _split_sections(markdown: str) -> list[tuple[str, str]]:
    """[(heading, body)] split at H2; the opening (before the first H2) has heading ''."""
    sections: list[tuple[str, str]] = []
    heading = ""
    buffer: list[str] = []
    in_code = False
    for line in markdown.split("\n"):
        if re.match(r"^\s*(?:>\s*)*(`{3,}|~{3,})", line):
            in_code = not in_code
        if not in_code and re.match(r"^##\s+\S", line):
            sections.append((heading, "\n".join(buffer)))
            heading, buffer = line[3:].strip().strip("*_ "), []
        else:
            buffer.append(line)
    sections.append((heading, "\n".join(buffer)))
    return sections


def _is_name(token: str) -> bool:
    return token[:1].isupper() or any(ch.isupper() for ch in token[1:])  # "Acme", "iOS", "JavaScript"


def _entities(text: str) -> list[str]:
    """Proper nouns: capitalised tokens that are not sentence-initial (tokens with inner capitals such as
    "JavaScript"/"iOS" and acronyms count anywhere). Consecutive names form one entity ("Acme Browser 5")."""
    found: list[str] = []
    for sentence in split_sentences(text):
        body = _QUOTED.sub(" ", sentence)
        tokens = list(_WORD.finditer(body))
        index = 0
        while index < len(tokens):
            token = tokens[index].group(0)
            inner_caps = any(ch.isupper() for ch in token[1:])
            after_colon = index > 0 and body[tokens[index - 1].end():tokens[index].start()].strip() in (":", "—")
            if _is_name(token) and (index > 0 or inner_caps) and not after_colon:
                parts = [token]
                nxt = index + 1
                while nxt < len(tokens) and not body[tokens[nxt - 1].end():tokens[nxt].start()].strip() \
                        and (_is_name(tokens[nxt].group(0)) or tokens[nxt].group(0)[:1].isdigit()):
                    parts.append(tokens[nxt].group(0))
                    nxt += 1
                name = " ".join(parts).strip(".")
                if name.lower() not in _GENERIC_ENTITIES:
                    found.append(name)
                index = nxt
                continue
            index += 1
    return found


def _bigrams(sentence: str) -> set[tuple[str, str]]:
    tokens = re.findall(r"\w+", sentence.lower())
    return set(zip(tokens, tokens[1:], strict=False))


def _repetitions(sentences: list[str]) -> tuple[list[str], int]:
    """Near-duplicate sentences (bigram Jaccard >= threshold with an EARLIER sentence)."""
    repeated: list[str] = []
    words = 0
    seen: list[set[tuple[str, str]]] = []
    for sentence in sentences:
        grams = _bigrams(sentence)
        if len(grams) >= 7:
            for earlier in seen:
                union = len(grams | earlier)
                if union and len(grams & earlier) / union >= NEAR_DUPLICATE_JACCARD:
                    repeated.append(sentence[:120])
                    words += len(sentence.split())
                    break
            seen.append(grams)
    return repeated, words


def _promised_code_missing(markdown: str) -> list[str]:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", nfc(markdown)) if b.strip()]
    missing = []
    for index, block in enumerate(blocks):
        if block.startswith(("#", "```", "~~~", "|")):
            continue
        last = block.splitlines()[-1]
        if not (_CODE_NOUN.search(block) and _POINTER.search(last)):
            continue
        following = blocks[index + 1] if index + 1 < len(blocks) else ""
        if not re.match(r"^(?:>\s*)*(?:[-*+]\s+|\d+[.)]\s+)?(`{3,}|~{3,})", following):
            missing.append(last[:120])
    return missing


# --------------------------------------------------------------------------- main entry
def analyze_readability(markdown_body: str) -> ReadabilityReport:
    report = ReadabilityReport()
    body = nfc(markdown_body)
    blocks = split_paragraphs(body)
    prose_blocks = []
    for block in blocks:
        first = block.lstrip()
        if first.startswith("#"):
            continue
        lines = block.splitlines()
        list_lines = sum(1 for line in lines if _LIST_LINE.match(line))
        report.list_lines += list_lines
        if first.startswith(">"):
            report.blockquotes += 1
            continue
        if first.startswith("|"):
            report.tables += 1
            continue
        if list_lines and list_lines == len(lines):
            continue
        prose_blocks.append(block)
    report.paragraphs = len(prose_blocks)
    sentence_lengths: list[int] = []
    paragraph_lengths: list[int] = []
    for block in prose_blocks:
        plain_block = markdown_to_plain(block)
        sentences = split_sentences(plain_block)
        paragraph_lengths.append(len(plain_block.split()))
        if len(sentences) <= 1:
            report.single_sentence_paragraphs += 1
        for sentence in sentences:
            words = len(sentence.split())
            sentence_lengths.append(words)
            if words > 45:
                report.long_sentences += 1
    if report.paragraphs:
        report.list_ratio = round(report.list_lines / report.paragraphs, 3)
        report.single_sentence_ratio = round(report.single_sentence_paragraphs / report.paragraphs, 3)
    elif report.list_lines:
        report.list_ratio = float(report.list_lines)  # toàn bài là bullet: không có đoạn văn nào để chia
    if sentence_lengths:
        report.avg_sentence_words = round(sum(sentence_lengths) / len(sentence_lengths), 1)
    if len(paragraph_lengths) >= 4 and statistics.mean(paragraph_lengths):
        report.paragraph_length_cv = round(statistics.pstdev(paragraph_lengths) / statistics.mean(paragraph_lengths),
                                           3)
    plain_original = markdown_to_plain(body)
    report.plain = plain_original
    plain = plain_original.lower()
    report.cliches = find_cliches(plain)
    report.fabricated_experience = find_fabricated_experience(plain_original)
    report.emoji_count = len(_EMOJI.findall(body))
    report.pronoun_minh = len(re.findall(r"\bmình\b", plain))
    report.pronoun_ahi = len(re.findall(r"\bahí\b", plain))
    _style_and_depth(report, body)
    report.foreign_script = find_foreign_script(markdown_to_plain(strip_inline_code(_prose(body))))
    report.vague_evidence = find_vague_evidence(FENCE_ANY.sub("\n\n", body))  # giữ mã [S#] để biết câu có nguồn
    return report


def find_vague_evidence(prose_md: str, *, limit: int = 5) -> list[str]:
    """Sentences that appeal to unnamed evidence ("nhiều chuyên gia cho rằng", "thực tế … cho thấy") without a
    source code [S#] — fabricated support for a claim."""
    found: list[str] = []
    for block in split_paragraphs(prose_md or ""):
        if block.lstrip().startswith(("#", "|")):
            continue
        for sentence in split_sentences(strip_inline_code(block)):
            if _VAGUE_EVIDENCE.search(sentence) and not _CITE_MARK.search(sentence):
                found.append(re.sub(r"\s+", " ", sentence).strip()[:160])
                if len(found) >= limit:
                    return found
    return found


# Chữ viết không thuộc bảng chữ Latin (tiếng Việt/Anh) xuất hiện giữa văn xuôi tiếng Việt: dấu hiệu đầu ra hỏng của
# mô hình (E2E 30/11/2026: "xử lý các ngस्ट्र ngoại vi" — ký tự Devanagari lẫn vào câu). Code/inline code không xét.
_ALLOWED_SCRIPTS = ("LATIN", "GREEK", "DIGIT", "COMBINING")


def find_foreign_script(text: str, *, limit: int = 5) -> list[str]:
    """Snippets around letters of non-Latin scripts (Devanagari, CJK, Cyrillic, Arabic, Thai…) in prose."""
    found: list[str] = []
    for index, ch in enumerate(text or ""):
        if not ch.isalpha() or ord(ch) < 0x250:
            continue
        name = unicodedata.name(ch, "")
        if name.startswith(_ALLOWED_SCRIPTS) or "LATIN" in name:
            continue
        snippet = text[max(0, index - 20): index + 20].replace("\n", " ").strip()
        if not any(snippet[:10] in item for item in found):
            found.append(snippet)
        if len(found) >= limit:
            break
    return found


def _style_and_depth(report: ReadabilityReport, body: str) -> None:
    prose_md = _prose(body)
    prose_plain = markdown_to_plain(prose_md, keep_headings=False)
    lowered = prose_plain.lower()
    report.words = sum(1 for token in prose_plain.split() if any(ch.isalnum() for ch in token))
    words = report.words
    # ---- sáo ngữ & cụm văn mẫu
    report.ai_phrase_hits = count_cliches(lowered)
    report.ai_phrase_per_1k = _per_1k(report.ai_phrase_hits, words)
    soft = [m.group(0) for m in _SOFT.finditer(lowered)]
    triplets = []
    for match in _TRIPLET.finditer(lowered):
        items = [item.replace(" ", "-") for item in match.groups()]
        if sum(item in _EVALUATIVE for item in items) >= 2:
            triplets.append(match.group(0))
    report.soft_phrases = list(dict.fromkeys(soft))
    report.evaluative_triplets = triplets
    report.ai_soft_hits = len(soft) + len(triplets)
    report.ai_soft_per_1k = _per_1k(report.ai_soft_hits, words)
    report.hedges = len(_HEDGE.findall(lowered))
    report.hedge_per_1k = _per_1k(report.hedges, words)
    intensifiers = _INTENSIFIER.findall(lowered)
    report.intensifiers = len(intensifiers)
    report.intensifier_per_1k = _per_1k(report.intensifiers, words)
    report.intensifier_words = list(dict.fromkeys(intensifiers))
    report.bold_spans = sum(1 for line in prose_md.splitlines() if not line.lstrip().startswith("#")
                            for _ in _BOLD.finditer(line))
    report.bold_per_1k = _per_1k(report.bold_spans, words)
    # ---- câu: từ nối mở câu, câu hỏi tu từ, chính kiến, lặp ý
    sentences: list[str] = []
    for block in split_paragraphs(prose_md):
        if block.lstrip().startswith(("#", "|")):
            continue
        sentences.extend(split_sentences(markdown_to_plain(block, keep_headings=False)))
    report.sentences = len(sentences)
    openers: dict[str, int] = {}
    for sentence in sentences:
        match = _TRANSITION_START.match(_clean_sentence(sentence).lower())
        if match:
            openers[match.group(0)] = openers.get(match.group(0), 0) + 1
    report.transition_openers = dict(sorted(openers.items(), key=lambda kv: -kv[1]))
    if sentences:
        report.transition_opener_ratio = round(sum(openers.values()) / len(sentences), 3)
    report.stance_sentences = sum(1 for s in sentences if is_stance(_QUOTED.sub(" ", s)))
    unquoted = [_QUOTED.sub(" ", s) for s in sentences]
    report.self_formula_sentences = sum(1 for s in unquoted if _SELF_FORMULA.search(s))
    report.expertise_claims = [s.strip()[:160] for s in unquoted if _EXPERT_CLAIM.search(s)][:4]
    report.repeated_sentences, report.repeated_words = _repetitions(sentences)
    report.repetition_ratio = round(report.repeated_words / words, 3) if words else 0.0
    report.reasoning_per_1k = _per_1k(len(_REASONING.findall(lowered)), words)
    # ---- mở bài / kết bài / heading / cấu trúc
    sections = _split_sections(body)
    opening_plain = markdown_to_plain(_prose(sections[0][1]), keep_headings=False).strip()
    first_sentence = _clean_sentence(split_sentences(opening_plain)[0]) if opening_plain else ""
    match = GENERIC_OPENING.match(first_sentence)
    if match:
        report.generic_opening = first_sentence[:80]
    elif re.search(r"(?<!\w)(?:hãy cùng|cùng (?:tìm hiểu|khám phá)|bài viết (?:này|dưới đây) sẽ)(?!\w)",
                   " ".join(opening_plain.lower().split()[:120])):
        report.generic_opening = "giới thiệu kiểu 'hãy cùng tìm hiểu'"
    h2 = [(h, text) for h, text in sections if h]
    report.h2_count = len(h2)
    if h2:
        last_heading, last_text = h2[-1]
        last_plain = markdown_to_plain(_prose(last_text), keep_headings=False)
        if _RECAP_HEADING.match(last_heading):
            report.recap_ending = last_heading
        else:
            phrase = _RECAP_PHRASE.search(last_plain.lower())
            if phrase:
                report.recap_ending = phrase.group(0)
    elif opening_plain:
        tail = " ".join(split_sentences(opening_plain)[-3:]).lower()
        phrase = _RECAP_PHRASE.search(tail)
        report.recap_ending = phrase.group(0) if phrase else ""
    report.generic_headings = [h for h, _ in h2 if _GENERIC_HEADING.search(h.lower().strip())]
    report.formula_headings = [h for h, _ in h2 if _FORMULA_HEADING.search(h.strip())]
    headings_and_labels = " ".join(h for h, _ in h2) + " " + " ".join(
        m.group(1) or m.group(2) or "" for m in _BOLD.finditer(body))
    report.pros_cons_template = bool(_PROS.search(headings_and_labels) and _CONS.search(headings_and_labels))
    if h2:
        report.tip_heading_ratio = round(sum(1 for h, _ in h2 if _TIP_HEADING.match(h)) / len(h2), 3)
    list_words = sum(len(markdown_to_plain(line).split()) for line in prose_md.splitlines() if _LIST_LINE.match(line))
    report.list_word_share = round(list_words / words, 3) if words else 0.0
    # ---- từng mục H2: chi tiết cụ thể, lập luận, chính kiến
    all_entities = [e.lower() for e in _entities(prose_plain)]
    counts: dict[str, int] = {}
    for name in all_entities:
        counts[name] = counts.get(name, 0) + 1
    topic_entities = {name for name, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:3]}
    for heading, text in h2:
        profile = SectionProfile(heading=heading, generic_heading=heading in report.generic_headings)
        code_blocks = len(FENCE_ANY.findall(text))
        inline_code = len(INLINE_CODE.findall(text))
        section_prose = markdown_to_plain(_prose(text), keep_headings=False)
        profile.words = len(section_prose.split())
        numbers = len(_NUMBER.findall(section_prose))
        quotes = len(_QUOTE_SPAN.findall(section_prose))
        entities = {e.lower() for e in _entities(section_prose)} - topic_entities
        profile.specifics = code_blocks + inline_code + numbers + quotes + len(entities)
        profile.reasoning = len(_REASONING.findall(section_prose.lower()))
        section_sentences = split_sentences(section_prose)
        profile.stance = sum(1 for s in section_sentences if is_stance(s))
        profile.questions = sum(1 for s in section_sentences if re.search(r"\?[\W_]*$", s)
                                and not _QUOTED.fullmatch(s.strip()))
        report.sections.append(profile)
        if profile.words >= MIN_SECTION_WORDS and profile.specifics == 0:
            report.generic_sections.append(heading)
        if profile.words >= MIN_SECTION_WORDS and profile.reasoning == 0 and profile.stance == 0:
            report.claimless_sections.append(heading)
    opening_questions = sum(1 for s in split_sentences(opening_plain) if re.search(r"\?[\W_]*$", s))
    report.rhetorical_questions = opening_questions + sum(p.questions for p in report.sections)
    report.question_sections = sum(1 for p in report.sections if p.questions)
    report.promised_code_missing = _promised_code_missing(body)
