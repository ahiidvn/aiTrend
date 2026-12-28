from pydantic import BaseModel,Field,ConfigDict
from typing import Literal

class Strict(BaseModel): model_config=ConfigDict(extra='forbid')
class TopicScores(Strict):
    freshness:int=Field(ge=0,le=20); trend:int=Field(ge=0,le=15); utility:int=Field(ge=0,le=20); search_intent:int=Field(ge=0,le=15); reliability:int=Field(ge=0,le=15); originality:int=Field(ge=0,le=10); depth:int=Field(ge=0,le=5)
class Topic(Strict):
    product:str; event:str; feature:str; event_date:str; release_status:Literal['released','beta','preview','announced','rumor','unknown','evergreen']; title:str; category:str; content_type:Literal['Product Introduction','New Feature Analysis','In-depth Review','How-to Tutorial','Tips & Tricks','Product Comparison','Free Alternatives','Practical Workflow','AI Prompt Guide','Technology Explained','AI News Analysis','Beginner Guide','Advanced Guide','Problem & Solution','Best Practices']; search_intent:str; primary_keyword:str; secondary_keywords:list[str]; semantic_keywords:list[str]; long_tail_keywords:list[str]; related_entities:list[str]; user_questions:list[str]; angle:str; evidence_ids:list[str]; scores:TopicScores; rationale:str
class TopicBatch(Strict): topics:list[Topic]
class Claim(Strict):
    claim:str; source_id:str; excerpt:str
class Section(Strict):
    heading:str; markdown:str; claims:list[Claim]
class Article(Strict):
    title:str; seo_title:str; description:str; slug:str; category:str; tags:list[str]; summary:str; introduction:str; introduction_claims:list[Claim]; sections:list[Section]; conclusion:str; conclusion_claims:list[Claim]; limitations:list[str]; editorial_notes:list[str]
class QualityScores(Strict):
    accuracy:int=Field(ge=0,le=20); sources:int=Field(ge=0,le=15); depth:int=Field(ge=0,le=15); utility:int=Field(ge=0,le=15); originality:int=Field(ge=0,le=10); seo:int=Field(ge=0,le=10); vietnamese:int=Field(ge=0,le=10); formatting:int=Field(ge=0,le=5)
class Review(Strict):
    scores:QualityScores; supported:bool; original:bool; fake_experience:bool; factual_issues:list[str]; issues:list[str]; improvements:list[str]
