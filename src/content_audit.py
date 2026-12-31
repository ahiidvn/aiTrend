"""Deterministic editorial diagnostics. These are not Google ranking or factuality scores."""
from collections import Counter
import re
import unicodedata
from markdown_it import MarkdownIt
from bs4 import BeautifulSoup
from .intelligence import words

EDITORIAL_VERSION = '3.3.1'
_MD = MarkdownIt('commonmark', {'html': False}).enable('table')
_VALUE_CHECKS = ('answer_complete', 'specific_analysis', 'actionable', 'coherent',
                 'natural_language', 'metadata_faithful')
_CRITERIA = ('accuracy', 'sources', 'depth', 'utility', 'originality', 'seo', 'vietnamese', 'formatting')


def normalize(text):
    return ' '.join(words(unicodedata.normalize('NFC', text)))


def narrative_blocks(markdown):
    # Parse Markdown rather than regex-stripping fences. Ignore code and prompt payloads
    # when measuring editorial prose; inline code/technical names remain visible.
    return [BeautifulSoup(t.content, 'html.parser').get_text(' ', strip=True)
            for t in _MD.parse(markdown) if t.type == 'inline' and t.content.strip()]


def audit_article(article, topic, settings, brief=None):
    from .depth import enabled, adaptive, paragraphs
    measure_blocks=paragraphs if enabled(settings) and adaptive(settings) else narrative_blocks
    blocks = [p for text in (article.introduction, *(x.markdown for x in article.sections),
                              article.conclusion) for p in measure_blocks(text)]
    prose = ' '.join(blocks)
    prose_words = len(words(prose))
    section_counts = [sum(len(words(p)) for p in measure_blocks(x.markdown)) for x in article.sections]
    prompts = sum(len(words(x.prompt)) for x in article.workflow_steps)
    sentences = [normalize(x) for block in blocks for x in re.split(r'(?<=[.!?])\s+|\n+', block)]
    long_sentences = [x for x in sentences if len(x.split()) >= 14]
    frequencies = Counter(long_sentences)
    repeats = {x: n for x, n in frequencies.items() if n > 1}
    repeat_words = sum(len(x.split()) * (n - 1) for x, n in repeats.items())
    ratio = round(repeat_words / max(prose_words, 1), 3)
    errors, warnings = [], []
    # Reject material padding, not legitimate occasional repeated technical terms.
    if (len(repeats) >= 2 and ratio >= .08) or any(n >= 3 for n in repeats.values()):
        errors.append('Repeated long sentences materially inflate editorial prose')
    substantial_blocks = [normalize(p).split() for p in blocks if len(words(p)) >= 55]
    grams = [{tuple(w[i:i+5]) for i in range(len(w)-4)} for w in substantial_blocks]
    near_duplicate_count = 0
    for i, left in enumerate(grams):
        for j, right in enumerate(grams[:i]):
            if len(left & right) / max(1, len(left | right)) >= .85:
                near_duplicate_count += 1
                break
    if near_duplicate_count:
        errors.append('Near-identical long paragraphs repeat instead of adding new editorial value')
    minimum = max(200, min(500, settings.min_article_words // 2))
    if prose_words < minimum:
        errors.append(f'Insufficient explanatory prose outside code/prompt payloads ({prose_words}/{minimum} words)')
    if any(n < 35 for n in section_counts):
        warnings.append('Some sections have fewer than 35 narrative words; check whether they add distinct value')
    generic = [x.heading for x in article.sections if re.fullmatch(
        r'(?:phần|mục|bước|section)\s*\d+|giới thiệu|tổng quan|lợi ích|tính năng|kết luận',
        normalize(x.heading), re.I)]
    if len(generic) >= 2:
        warnings.append('Multiple generic headings; make them describe the actual reader question or task')
    boilerplate = ('trong kỷ nguyên số', 'trong thời đại số', 'hãy cùng khám phá',
                   'không thể phủ nhận', 'mở ra một kỷ nguyên mới', 'thay đổi cuộc chơi')
    normalized_prose = normalize(prose)
    filler = sum(normalized_prose.count(normalize(x)) for x in boilerplate)
    if filler:
        warnings.append('Potential generic AI-style phrases; reviewer should check context and remove filler')
    if normalize(article.description) in {normalize(article.title), normalize(article.seo_title)}:
        errors.append('Meta description repeats the title instead of describing article value')
    if re.search(r'\b(?:top\s*1\s+google|100\s*%\s*(?:chính xác|thành công)|đảm bảo\s+thành công)\b',
                 article.title + ' ' + article.description, re.I):
        warnings.append('Metadata may make an unsupported guarantee; reviewer must verify or remove it')
    if len({normalize(x) for x in article.tags}) != len(article.tags):
        warnings.append('Duplicate Blogger labels')
    keyword = (brief.seo_primary_keyword if brief and brief.seo_primary_keyword else topic.primary_keyword).strip()
    phrase = normalize(keyword)
    occurrence = len(re.findall(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', normalized_prose)) if phrase else 0
    if brief and phrase and not any(phrase in normalize(x) for x in (article.title, article.seo_title, article.introduction)):
        warnings.append('Planned keyword not present verbatim in title or opening; verify intent and natural synonyms, do not force repetition')
    if occurrence >= 8 and occurrence / max(prose_words, 1) > .035:
        warnings.append('High exact phrase repetition; inspect for unnatural keyword stuffing')
    from .depth import enabled, measure
    depth=measure(article,topic,settings) if enabled(settings) else None
    if depth: errors.extend(depth['errors'])
    return {'depth':depth,'policy_version': EDITORIAL_VERSION, 'narrative_words': prose_words,
            'section_narrative_words': section_counts, 'prompt_words': prompts,
            'repeated_long_sentence_count': len(repeats), 'near_duplicate_paragraphs': near_duplicate_count, 'repeated_word_ratio': ratio,
            'generic_headings': generic, 'potential_boilerplate_count': filler,
            'keyword': keyword, 'exact_keyword_occurrences': occurrence,
            'errors': errors, 'warnings': warnings}


def review_value_errors(review):
    errors = []
    for key in _VALUE_CHECKS:
        if not getattr(review.reader_value, key):
            errors.append('Reader-value check failed: ' + key)
    if review.blocking_issues:
        errors.append('Editorial reviewer reported unresolved blocking issues')
    # Require a separate short explanation for each score, not just a numerical verdict.
    for key in _CRITERIA:
        note = getattr(review.criterion_notes, key).strip()
        if len(words(note)) < 5:
            errors.append('Missing substantive score rationale: ' + key)
    return errors
