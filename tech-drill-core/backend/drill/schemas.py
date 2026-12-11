"""drill API の入出力スキーマ。"""

from datetime import datetime
from uuid import UUID

from ninja import Schema


class TagSchema(Schema):
    id: int
    name: str
    question_count: int = 0


class QuestionLinkSchema(Schema):
    url: str
    label: str = ''
    note: str = ''


class QuestionStatsSchema(Schema):
    correct: int = 0
    partial: int = 0
    wrong: int = 0
    weakness: float | None = None  # 苦手度 0.0〜1.0（未回答は None）
    last_answered_at: datetime | None = None


class QuestionSchema(Schema):
    id: UUID
    number: int
    title: str
    question_text: str
    hint_text: str
    answer_text: str
    explanation_text: str
    tags: list[str]
    links: list[QuestionLinkSchema]
    locally_edited_at: datetime | None = None


class QuestionUpdateIn(Schema):
    """アプリ内編集の入力。渡されたフィールドだけ更新する（None は据え置き）。"""

    title: str | None = None
    question_text: str | None = None
    hint_text: str | None = None
    answer_text: str | None = None
    explanation_text: str | None = None
    links: list[QuestionLinkSchema] | None = None


class QuestionListItemSchema(Schema):
    id: UUID
    number: int
    title: str
    tags: list[str]
    stats: QuestionStatsSchema


class NextQuestionResponse(Schema):
    question: QuestionSchema | None = None
    message: str = ''


class AnswerIn(Schema):
    question_id: UUID
    result: str  # correct（○） / partial（△） / wrong（×）
    session_id: UUID | None = None


class AnswerOut(Schema):
    id: int
    question_id: UUID
    result: str
    answered_at: datetime


class SessionStartIn(Schema):
    mode: str = 'endless'  # endless / set
    tag_id: int | None = None
    weak_only: bool = False
    set_size: int | None = None


class SessionSchema(Schema):
    id: UUID
    mode: str
    tag_id: int | None = None
    tag_name: str | None = None
    weak_only: bool
    set_size: int | None = None
    answered: int
    correct: int
    partial: int
    wrong: int
    started_at: datetime
    completed_at: datetime | None = None


class ScoreHistoryItemSchema(Schema):
    id: int
    question_id: UUID
    question_number: int
    question_title: str
    result: str
    answered_at: datetime


class SummarySchema(Schema):
    total_questions: int
    answered_questions: int
    total_answers: int
    weak_questions: int
    tags: list[TagSchema]


class ChatMessageSchema(Schema):
    id: int
    role: str
    content: str
    created_at: datetime


class ChatThreadSchema(Schema):
    id: UUID
    question_id: UUID
    messages: list[ChatMessageSchema]


class ChatSendIn(Schema):
    message: str


class GradeIn(Schema):
    answer_text: str


class GradeOut(Schema):
    review_id: int
    verdict: str  # AI の推奨（correct/partial/wrong）。記録は学習者の ○△× が正
    score: int | None = None  # 0-100
    feedback: str


class AnswerReviewSchema(Schema):
    """過去の AI 採点 1 件（問題詳細ページで振り返る用）。"""

    id: int
    answer_text: str
    verdict: str
    score: int | None = None
    feedback: str
    created_at: datetime


class EncounterItemSchema(Schema):
    """最近出題されたカード 1 件（問題ごとに最新の 1 行）。"""

    question_id: UUID
    question_number: int
    question_title: str
    seen_at: datetime
    last_result: str | None = None  # 直近の自己評価（未評価なら None）


class LibraryAskIn(Schema):
    prompt: str


class LibraryMatchSchema(Schema):
    """検索結果 1 件（既存カードへのリンク用）。"""

    number: int
    title: str
    reason: str = ''


class DraftLinkSchema(Schema):
    url: str
    reachable: bool = False  # 到達確認の結果。false は URL が怪しいという警告


class QuestionDraftSchema(Schema):
    """AI が生成した新規カードの下書き（未保存）。"""

    title: str
    tag_name: str = ''
    question_text: str
    hint_text: str = ''
    answer_text: str
    explanation_text: str = ''
    links: list[DraftLinkSchema] = []


class LibraryAskOut(Schema):
    intent: str  # search / generate
    message: str
    matches: list[LibraryMatchSchema] = []
    drafts: list[QuestionDraftSchema] = []


class DraftFromChatIn(Schema):
    """相談の会話からカード下書きを作る入力。"""

    instruction: str = 'この会話で出てきた別の論点をカードにしてください'


class QuestionCreateIn(Schema):
    """下書きを採用して新規カードとして保存する入力。"""

    title: str
    tag_name: str = ''
    question_text: str
    hint_text: str = ''
    answer_text: str
    explanation_text: str = ''
    links: list[QuestionLinkSchema] = []


class ErrorSchema(Schema):
    message: str
