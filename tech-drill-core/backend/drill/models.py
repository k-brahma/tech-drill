"""ドリル（一問一答フラッシュカード）のモデル群。

設計方針:

- ``Question`` は外部の markdown カード集（Obsidian vault）からの import 専用。
  アプリ内では編集しない。直すなら vault を直して再 import する。
- ``ScoreRecord`` は自己評価（○△×）の**追記型**履歴。上書き・集計キャッシュは持たず、
  「苦手」判定は :mod:`drill.services` が履歴から都度計算する（式は将来差し替え予定）。
- AI 相談は Question ごとのスレッド（``ChatThread`` / ``ChatMessage``）に保存する。
"""

import uuid

from django.conf import settings
from django.db import models


class Tag(models.Model):
    """出題カテゴリ。import 時にカードの親ディレクトリ名から owner ごとに作られる。"""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_tags'
    )
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        unique_together = [('owner', 'name')]

    def __str__(self):
        return self.name


class Question(models.Model):
    """一問一答カード。vault の 1 ファイル = 1 レコード。

    ``owner`` はカードの持ち主。import コマンドの ``--owner`` で紐付け、
    API は常に owner スコープで返す（他ユーザーのカードは見えない）。
    将来の問題共有機能を入れる場合はこのスコープの緩和として設計する。

    編集の正は原則 vault（markdown）だが、アプリ内編集も可能。
    アプリ内で編集したカードは ``locally_edited_at`` が付き、以後の再 import で
    上書きされない（vault 側の変更より、アプリ内で育てた内容が優先される）。

    ``number`` は owner のカード集内で一意な通し番号（frontmatter の ``number``）。
    再 import 時の upsert キーとして使い、レコード ID を安定に保つことで
    ScoreRecord / ChatThread が再 import 後も生き残る。

    アプリ内で新規作成したカード（``source='app'``）は ``APP_NUMBER_START`` 以降を
    採番し、vault 側の採番と衝突しないようにする。
    """

    #: vault（markdown）由来。番号は frontmatter の number（〜999 を想定）
    SOURCE_VAULT = 'vault'
    #: アプリ内で作成（AI 生成の採用を含む）。番号は APP_NUMBER_START 以降を採番
    SOURCE_APP = 'app'
    SOURCE_CHOICES = [(SOURCE_VAULT, 'Vault'), (SOURCE_APP, 'App')]

    #: アプリ内作成カードの採番開始値。vault 側の番号と衝突させないための下限。
    #:
    #: 番号は ``import_cards`` の upsert キー（owner, number）なので、vault と
    #: アプリで同じ番号を使うと再 import 時にカードが上書きされ、紐づく履歴が
    #: 中身の違うカードを指してしまう。帯を分けてこれを構造的に防ぐ。
    APP_NUMBER_START = 1000

    #: アプリ内作成カードへ自動で付けるタグ（一覧・絞り込みで見分けるため）
    APP_TAG_NAME = '司書作成'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_questions'
    )
    number = models.PositiveIntegerField()
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=SOURCE_VAULT)
    title = models.CharField(max_length=255, blank=True, default='')
    question_text = models.TextField()
    hint_text = models.TextField(blank=True, default='')
    answer_text = models.TextField()
    explanation_text = models.TextField(blank=True, default='')
    tags = models.ManyToManyField(Tag, related_name='questions', blank=True)
    source_file = models.CharField(max_length=500, blank=True, default='')
    #: アプリ内で編集された日時。set されているカードは再 import でスキップされる
    #: （import_cards --overwrite-edited で明示的に上書き可能）
    locally_edited_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['number']
        unique_together = [('owner', 'number')]

    def __str__(self):
        return f'Q{self.number:02d} {self.title}'


class QuestionLink(models.Model):
    """カードの参照リンク（公式ドキュメント等）。1 問に複数ぶら下がる。"""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='links')
    url = models.URLField(max_length=500)
    label = models.CharField(max_length=255, blank=True, default='')
    note = models.CharField(max_length=500, blank=True, default='')
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order']
        unique_together = [('question', 'order')]

    def __str__(self):
        return self.url


class DrillSession(models.Model):
    """出題セッション。

    - ``MODE_ENDLESS``: 1 問ずつエンドレス。やめたくなったら complete。
    - ``MODE_SET``: ``set_size`` 問を出し切ったら結果サマリを見せる。
    - 出題対象は ``tag``（null なら全カテゴリ）と ``weak_only`` で絞る。
    """

    MODE_ENDLESS = 'endless'
    MODE_SET = 'set'
    MODE_CHOICES = [(MODE_ENDLESS, 'Endless'), (MODE_SET, 'Set')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_sessions'
    )
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default=MODE_ENDLESS)
    tag = models.ForeignKey(Tag, on_delete=models.SET_NULL, null=True, blank=True)
    weak_only = models.BooleanField(default=False)
    set_size = models.PositiveIntegerField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']


class ScoreRecord(models.Model):
    """○△× 自己評価の 1 回分。追記のみで上書きしない。"""

    RESULT_CORRECT = 'correct'  # ○
    RESULT_PARTIAL = 'partial'  # △
    RESULT_WRONG = 'wrong'  # ×
    RESULT_CHOICES = [
        (RESULT_CORRECT, '○'),
        (RESULT_PARTIAL, '△'),
        (RESULT_WRONG, '×'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_scores'
    )
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='scores')
    session = models.ForeignKey(
        DrillSession, on_delete=models.SET_NULL, null=True, blank=True, related_name='scores'
    )
    result = models.CharField(max_length=10, choices=RESULT_CHOICES)
    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-answered_at']
        indexes = [
            models.Index(fields=['user', 'question', '-answered_at']),
            models.Index(fields=['user', '-answered_at']),
        ]


class QuestionEncounter(models.Model):
    """カードが出題された記録（追記型）。

    ``ScoreRecord`` は ○△× を押したときだけ増えるため、「答えを見ただけ」
    「AI 採点だけして次へ進んだ」カードは成績履歴に残らない。学習の足あととして
    「最近どの問題を見たか」を追えるよう、出題した時点でここに 1 行足す。
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_encounters'
    )
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='encounters')
    session = models.ForeignKey(
        DrillSession, on_delete=models.SET_NULL, null=True, blank=True, related_name='encounters'
    )
    seen_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-seen_at']
        indexes = [models.Index(fields=['user', '-seen_at'])]


class AnswerReview(models.Model):
    """AI 採点の 1 回分。学習者が書いた回答と、AI の判定・講評を保存する。

    ここでの verdict は **AI の推奨**であり、成績として記録されるのは
    学習者自身が選んだ ○△×（:class:`ScoreRecord`）である点に注意。
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_answer_reviews'
    )
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='answer_reviews')
    answer_text = models.TextField()
    verdict = models.CharField(max_length=10, choices=ScoreRecord.RESULT_CHOICES)
    score = models.PositiveIntegerField(null=True, blank=True)  # 0-100（AI 申告値）
    feedback = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'question', '-created_at'])]


class ChatThread(models.Model):
    """問題ごとの AI 相談スレッド。1 ユーザー × 1 問題につき 1 本。"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drill_chat_threads'
    )
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='chat_threads')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('user', 'question')]
        ordering = ['-updated_at']


class ChatMessage(models.Model):
    """スレッド内の 1 メッセージ。role は Anthropic API と同じ user / assistant。"""

    ROLE_USER = 'user'
    ROLE_ASSISTANT = 'assistant'
    ROLE_CHOICES = [(ROLE_USER, 'User'), (ROLE_ASSISTANT, 'Assistant')]

    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
