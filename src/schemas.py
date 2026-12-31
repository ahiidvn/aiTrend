from pydantic import BaseModel,Field,ConfigDict
from typing import Literal

class Strict(BaseModel): model_config=ConfigDict(extra='forbid')
class TopicScores(Strict):
    freshness:int=Field(ge=0,le=20); trend:int=Field(ge=0,le=15); utility:int=Field(ge=0,le=20); search_intent:int=Field(ge=0,le=15); reliability:int=Field(ge=0,le=15); originality:int=Field(ge=0,le=10); depth:int=Field(ge=0,le=5)
class Topic(Strict):
    product:str; event:str; feature:str; event_date:str; release_status:Literal['released','beta','preview','announced','rumor','unknown','evergreen']; title:str; category:str; content_type:Literal['Product Introduction','New Feature Analysis','In-depth Review','How-to Tutorial','Tips & Tricks','Product Comparison','Free Alternatives','Practical Workflow','AI Prompt Guide','Prompt Workflow','Technology Explained','AI News Analysis','Beginner Guide','Advanced Guide','Problem & Solution','Best Practices']; search_intent:str; primary_keyword:str; secondary_keywords:list[str]; semantic_keywords:list[str]; long_tail_keywords:list[str]; related_entities:list[str]; user_questions:list[str]; angle:str; evidence_ids:list[str]; scores:TopicScores; rationale:str
class TopicBatch(Strict): topics:list[Topic]
class Claim(Strict):
    claim:str; source_id:str; excerpt:str
class Section(Strict):
    heading:str; markdown:str; claims:list[Claim]
class WorkflowStep(Strict):
    kind:Literal['ai_prompt','command','action']='ai_prompt'
    title:str
    input:str
    prompt:str
    expected_output:str
    validation:str
    handoff:str

class Article(Strict):
    title:str; seo_title:str; description:str; slug:str; category:str; tags:list[str]; summary:str; introduction:str; introduction_claims:list[Claim]; sections:list[Section]; conclusion:str; conclusion_claims:list[Claim]; limitations:list[str]; editorial_notes:list[str]; workflow_steps:list[WorkflowStep]=Field(default_factory=list)
class Expansion(Strict):
    sections:list[Section]
    workflow_steps:list[WorkflowStep]

class QualityScores(Strict):
    accuracy:int=Field(ge=0,le=20); sources:int=Field(ge=0,le=15); depth:int=Field(ge=0,le=15); utility:int=Field(ge=0,le=15); originality:int=Field(ge=0,le=10); seo:int=Field(ge=0,le=10); vietnamese:int=Field(ge=0,le=10); formatting:int=Field(ge=0,le=5)
class CriterionNotes(Strict):
    accuracy:str; sources:str; depth:str; utility:str; originality:str; seo:str; vietnamese:str; formatting:str
class ReaderValue(Strict):
    answer_complete:bool; specific_analysis:bool; actionable:bool; coherent:bool; natural_language:bool; metadata_faithful:bool
class QADecision(Strict):
    verdict:Literal['pass','revise']; block_id:str; reason:str
class PublicationQA(Strict):
    technical_accuracy:QADecision
    reader_journey:QADecision
    data_and_cost:QADecision
    scope_and_title:QADecision
    editorial_contribution:QADecision
    voice_and_density:QADecision
class RiskDecision(Strict):
    risk_id:str
    verdict:Literal['supported','editorial','contradicted','insufficient']
    source_id:str
    excerpt:str
    rationale:str
    correction:str

class RelatedDecision(Strict):
    related_id:str
    verdict:Literal['distinct','overlapping','insufficient']
    contribution:str

class Review(Strict):
    scores:QualityScores; supported:bool; original:bool; fake_experience:bool; factual_issues:list[str]; issues:list[str]; improvements:list[str]
    criterion_notes:CriterionNotes
    reader_value:ReaderValue
    blocking_issues:list[str]
    publication_qa:PublicationQA|None=None
    risk_checks:list[RiskDecision]=Field(default_factory=list)
    related_checks:list[RelatedDecision]=Field(default_factory=list)

class QualityScoreResponse(Strict):
    scores:QualityScores
    supported:bool
    original:bool
    fake_experience:bool
    factual_issues:list[str]
    issues:list[str]
    improvements:list[str]
    criterion_notes:CriterionNotes
    reader_value:ReaderValue
    blocking_issues:list[str]

class PublicationDecisionsResponse(Strict):
    publication_qa:PublicationQA
    related_checks:list[RelatedDecision]

class PrewriteNovelty(Strict):
    related_checks:list[RelatedDecision]

class ReleaseReview(Review):
    publication_qa:PublicationQA
    risk_checks:list[RiskDecision]
    related_checks:list[RelatedDecision]

class ResearchFinding(Strict):
    statement:str
    evidence_ids:list[str]
    excerpt:str
    excerpt_source_id:str
    certainty:Literal['verified','qualified','conflicting']

class ResearchBrief(Strict):
    audience:str
    reader_problem:str
    distinct_angle:str
    findings:list[ResearchFinding]
    uncertainties:list[str]
    outline:list[str]
    practical_examples:list[str]
    editorial_risks:list[str]
    source_assessment:str
    workflow_goal:str
    workflow_plan:list[str]
    trend_assessment:str
    reader_outcome:str
    must_answer:list[str]
    practical_scenario:str
    verification_plan:str
    excluded_claims:list[str]
    seo_primary_keyword:str
    seo_secondary_keywords:list[str]
    seo_search_intent:str

# v2.6 uses separate schemas, preserving legacy checkpoints and score schemas.
class FindingAssessment(Strict):
    finding_index:int
    verdict:Literal['supported','qualified','unsupported']
    safe_statement:str
    boundary:str
    rationale:str

class ScopeRevision(Strict):
    field:Literal['reader_outcome','practical_scenario','verification_plan','workflow_goal']
    text:str

class KnowledgeRequirement(Strict):
    explanation: str
    source_id: str
    excerpt: str
    # Proper names or technical identifiers only, verbatim in this passage.
    terms: list[str]

class KnowledgeChunk(Strict):
    chunk_id: str
    disposition: Literal['core','context','out_of_scope']
    rationale: str
    requirements: list[KnowledgeRequirement]

class KnowledgeMap(Strict):
    chunks: list[KnowledgeChunk]

class KnowledgeCheck(Strict):
    requirement_id: str
    verdict: Literal['covered','partial','missing','incorrect']
    block_id: str
    excerpt: str
    rationale: str
    correction: str

class SourceScopeCheck(Strict):
    chunk_id: str
    verdict: Literal['appropriate','omission']
    block_id: str
    rationale: str
    correction: str

class SectionSubstanceCheck(Strict):
    block_id: str
    verdict: Literal['pass','revise']
    excerpt: str
    rationale: str
    correction: str

class SubstanceResponse(Strict):
    knowledge_checks: list[KnowledgeCheck]
    scope_checks: list[SourceScopeCheck]
    section_checks: list[SectionSubstanceCheck]

class EditorialPlan(Strict):
    thesis:str
    reader_decision:str
    counterargument:str
    tradeoff:str
    original_contribution:str
    verification_method:str
    finding_assessments:list[FindingAssessment]
    excluded_claims:list[str]
    scope_revisions:list[ScopeRevision]=Field(default_factory=list)
    knowledge_map: KnowledgeMap | None = None

class FactAssessment(Strict):
    claim_id:str
    verdict:Literal['supported','unsupported','overstated','uncertain']
    rationale:str

class BlockAssessment(Strict):
    block_id:str
    verdict:Literal['pass','revise']
    source_use:Literal['original_synthesis','technical_reference','derivative','uncertain']
    rationale:str

class EditorialAnchor(Strict):
    block_id:str
    excerpt:str
    rationale:str

class IntegrityIssue(Strict):
    block_id:str
    excerpt:str
    reason:str
    correction:str

class DepthAssessment(Strict):
    block_id:str
    verdict:Literal['pass','revise']
    excerpt:str
    rationale:str
    missing:list[str]

class AnswerAssessment(Strict):
    question_index:int
    block_id:str
    verdict:Literal['answered','partial','missing']
    excerpt:str
    rationale:str

class IntegrityReview(Strict):
    fact_checks:list[FactAssessment]
    block_checks:list[BlockAssessment]
    thesis:EditorialAnchor
    counterargument:EditorialAnchor
    conditional_judgment:EditorialAnchor
    original_contribution:EditorialAnchor
    issues:list[IntegrityIssue]
    depth_checks:list[DepthAssessment]=Field(default_factory=list)
    answer_checks:list[AnswerAssessment]=Field(default_factory=list)


class SectionReplacement(Strict):
    index:int
    section:Section

class DepthPatch(Strict):
    replacements:list[SectionReplacement]
    additional_sections:list[Section]
    workflow_steps:list[WorkflowStep]

