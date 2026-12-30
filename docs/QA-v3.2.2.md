# QA evidence — v3.2.2

## Results on source tree

- 339 distinct pytest cases collected: 321 inherited + 18 added in `tests/test_release_qa_v322.py`.
- All 339 passed in five independent pytest groups (80 + 80 + 80 + 80 + 19). Group durations: 12.89 s, 15.45 s, 14.84 s, 19.25 s, 3.77 s. The groups ran concurrently in separate processes, not a single uninterrupted suite. A previous monolithic test attempt timed out; no PASS is claimed for that attempt.
- 59 focused tests also passed in 12.01 s. These overlap the 339 tests, not an additional 59 distinct cases.
- No real Gemini provider, product CLI execution, or production GitHub runner was used. Provider replies and HTTP fixtures are synthetic; quota clock is simulated in tests. Bash -n only checks syntax.

## Regression cases

1. Original DiodeBug erroneous review step contains CLI, unresolved placeholder, and unsupported-by-fixture combined flags. Detect all three. A parser-only check does not detect semantic flag incompatibility.
2. Complete invocation matching rejects flag union, prefix-only matching and changed example arguments without evidence. An unmatched variant is unconfirmed, not necessarily invalid in the real product.
3. Documented examples in synthetic fixtures are accepted with source IDs, but no assertion that they execute on real DiodeBug. The fixture abstracts example commands/constraints; it is not the actual project's full README or CLI parser.
4. Invalid shell placeholder and chained command, genuine prompt preservation, code-not-prompt classification.
5. Local correction fixes command and preserves narrative. Direct prompt-test path refuses literal CLI.
6. Score 100 with a negative publication criterion cannot export. Missing QA record and invalid block IDs fail.
7. Same-publisher doc fetch and constraint-context extraction, low-star new tool not hot by default.
8. Integration with mocked provider: current-scan research/section generation, correct bad command, final QA/integrity, paired Markdown/HTML, footer references and final digest binding.

## Remaining acceptance work

This is a verified software regression, not certification of the production editorial outcome. Run fresh full on GitHub with the user's own existing Free Tier settings. Review actual articles and their command provenance. Verify compatibility of real examples and external products separately; no guaranteed Internet-wide plagiarism detection, exact UX installation success, or objective personal voice score. The stronger gates can reject valid but undocumented custom commands and reduce output frequency. Supplemental documents and expanded review schema may increase token consumption. Production decisions must reflect these trade-offs, not merely test counts.
