"""``export_drill_data`` が書き出した JSON を 1 ユーザーへ取り込む。

設計:

- カードは **問題番号** で照合する。無ければ作成（JSON の ``source`` を引き継ぐ）、
  既存なら既定では触らない（``--overwrite-questions`` で上書き）
- 履歴（○△×・出題記録・AI 採点・相談ログ）は **追記**。ただし同じ
  （問題番号, 時刻[, 内容]）の行が既にあれば重複投入しない（再実行しても増えない）
- セッションは JSON の UUID をそのまま使い、既存なら再利用する
- ``auto_now_add`` の時刻は作成後に ``update()`` で元の値へ差し替える
"""

import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.dateparse import parse_datetime

from drill.management.commands.export_drill_data import FORMAT
from drill.models import (
    AnswerReview,
    ChatMessage,
    ChatThread,
    DrillSession,
    Question,
    QuestionEncounter,
    QuestionLink,
    ScoreRecord,
    Tag,
)


def _dt(value):
    if not value:
        return None
    parsed = parse_datetime(value)
    if parsed is None:
        raise CommandError(f'日時を解釈できません: {value!r}')
    return parsed


class Importer:
    """1 回の取り込み処理。集計値は ``stats`` に貯める。"""

    def __init__(self, owner, data: dict, *, overwrite_questions: bool):
        self.owner = owner
        self.data = data
        self.overwrite_questions = overwrite_questions
        self.stats = {
            'questions_created': 0,
            'questions_updated': 0,
            'questions_skipped': 0,
            'sessions': 0,
            'scores': 0,
            'encounters': 0,
            'reviews': 0,
            'messages': 0,
        }
        self.questions: dict[int, Question] = {}
        self.sessions: dict[str, DrillSession] = {}

    def run(self):
        self._import_tags()
        self._import_questions()
        self._import_sessions()
        self._import_scores()
        self._import_encounters()
        self._import_reviews()
        self._import_threads()

    # --- questions -------------------------------------------------------

    def _tag(self, name: str) -> Tag:
        tag, _ = Tag.objects.get_or_create(owner=self.owner, name=name)
        return tag

    def _import_tags(self):
        for name in self.data.get('tags', []):
            self._tag(name)

    def _import_questions(self):
        for item in self.data.get('questions', []):
            number = int(item['number'])
            existing = Question.objects.filter(owner=self.owner, number=number).first()
            if existing is not None and not self.overwrite_questions:
                self.questions[number] = existing
                self.stats['questions_skipped'] += 1
                continue

            fields = {
                'source': item.get('source', Question.SOURCE_VAULT),
                'title': item.get('title', ''),
                'question_text': item['question_text'],
                'hint_text': item.get('hint_text', ''),
                'answer_text': item['answer_text'],
                'explanation_text': item.get('explanation_text', ''),
                'source_file': item.get('source_file', ''),
                'locally_edited_at': _dt(item.get('locally_edited_at')),
            }
            if existing is None:
                question = Question.objects.create(owner=self.owner, number=number, **fields)
                self.stats['questions_created'] += 1
            else:
                for key, value in fields.items():
                    setattr(existing, key, value)
                existing.save()
                question = existing
                self.stats['questions_updated'] += 1

            question.tags.set([self._tag(name) for name in item.get('tags', [])])
            question.links.all().delete()
            QuestionLink.objects.bulk_create(
                QuestionLink(
                    question=question,
                    url=link['url'],
                    label=link.get('label', ''),
                    note=link.get('note', ''),
                    order=link.get('order', index),
                )
                for index, link in enumerate(item.get('links', []))
            )
            self.questions[number] = question

        # JSON に無いが取り込み先に既にあるカードも履歴の参照先として拾う
        for question in Question.objects.filter(owner=self.owner):
            self.questions.setdefault(question.number, question)

    def _question(self, number) -> Question | None:
        return self.questions.get(int(number))

    # --- sessions --------------------------------------------------------

    def _import_sessions(self):
        for item in self.data.get('sessions', []):
            started_at = _dt(item['started_at'])
            # id が使えなかった場合に備え、(user, started_at) でも既存を探す。
            # これが無いと UUID 衝突時に再実行でセッションが増えてしまう。
            session = (
                DrillSession.objects.filter(id=item['id'], user=self.owner).first()
                or DrillSession.objects.filter(user=self.owner, started_at=started_at).first()
            )
            if session is None:
                # 同じ UUID が他ユーザーのものとして既に存在する場合（同一 DB 内での
                # 別アカウントへの取り込み等）は新しい UUID を振り、元 id で対応付ける
                session_id = (
                    None if DrillSession.objects.filter(id=item['id']).exists() else item['id']
                )
                session = DrillSession.objects.create(
                    **({'id': session_id} if session_id else {}),
                    user=self.owner,
                    mode=item['mode'],
                    tag=self._tag(item['tag']) if item.get('tag') else None,
                    weak_only=item.get('weak_only', False),
                    set_size=item.get('set_size'),
                    completed_at=_dt(item.get('completed_at')),
                )
                DrillSession.objects.filter(pk=session.pk).update(started_at=started_at)
                self.stats['sessions'] += 1
            self.sessions[item['id']] = session

    def _session(self, session_id) -> DrillSession | None:
        return self.sessions.get(session_id) if session_id else None

    # --- append-only histories ------------------------------------------

    def _import_scores(self):
        for item in self.data.get('scores', []):
            question = self._question(item['question_number'])
            if question is None:
                continue
            answered_at = _dt(item['answered_at'])
            if ScoreRecord.objects.filter(
                user=self.owner, question=question, answered_at=answered_at, result=item['result']
            ).exists():
                continue
            record = ScoreRecord.objects.create(
                user=self.owner,
                question=question,
                session=self._session(item.get('session_id')),
                result=item['result'],
            )
            ScoreRecord.objects.filter(pk=record.pk).update(answered_at=answered_at)
            self.stats['scores'] += 1

    def _import_encounters(self):
        for item in self.data.get('encounters', []):
            question = self._question(item['question_number'])
            if question is None:
                continue
            seen_at = _dt(item['seen_at'])
            if QuestionEncounter.objects.filter(
                user=self.owner, question=question, seen_at=seen_at
            ).exists():
                continue
            encounter = QuestionEncounter.objects.create(
                user=self.owner, question=question, session=self._session(item.get('session_id'))
            )
            QuestionEncounter.objects.filter(pk=encounter.pk).update(seen_at=seen_at)
            self.stats['encounters'] += 1

    def _import_reviews(self):
        for item in self.data.get('reviews', []):
            question = self._question(item['question_number'])
            if question is None:
                continue
            created_at = _dt(item['created_at'])
            if AnswerReview.objects.filter(
                user=self.owner, question=question, created_at=created_at
            ).exists():
                continue
            review = AnswerReview.objects.create(
                user=self.owner,
                question=question,
                answer_text=item['answer_text'],
                verdict=item['verdict'],
                score=item.get('score'),
                feedback=item.get('feedback', ''),
            )
            AnswerReview.objects.filter(pk=review.pk).update(created_at=created_at)
            self.stats['reviews'] += 1

    def _import_threads(self):
        for item in self.data.get('threads', []):
            question = self._question(item['question_number'])
            if question is None:
                continue
            thread, created = ChatThread.objects.get_or_create(user=self.owner, question=question)
            if created and item.get('created_at'):
                ChatThread.objects.filter(pk=thread.pk).update(created_at=_dt(item['created_at']))
            for message in item.get('messages', []):
                created_at = _dt(message['created_at'])
                if ChatMessage.objects.filter(
                    thread=thread, role=message['role'], created_at=created_at
                ).exists():
                    continue
                saved = ChatMessage.objects.create(
                    thread=thread, role=message['role'], content=message['content']
                )
                ChatMessage.objects.filter(pk=saved.pk).update(created_at=created_at)
                self.stats['messages'] += 1


class Command(BaseCommand):
    help = 'export_drill_data の JSON を 1 ユーザーへ取り込む（番号キー・履歴は重複なし追記）'

    def add_arguments(self, parser):
        parser.add_argument('--owner', required=True, help='取り込み先ユーザー（email）')
        parser.add_argument('file', help='export_drill_data が書き出した JSON')
        parser.add_argument(
            '--overwrite-questions',
            action='store_true',
            help='既存カードも JSON の内容で上書きする（既定: 既存カードは触らない）',
        )

    def handle(self, *args, **options):
        User = get_user_model()
        try:
            owner = User.objects.get(email=options['owner'])
        except User.DoesNotExist as exc:
            raise CommandError(f'ユーザーが見つかりません: {options["owner"]}') from exc

        path = Path(options['file'])
        if not path.is_file():
            raise CommandError(f'ファイルが見つかりません: {path}')
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except json.JSONDecodeError as exc:
            raise CommandError(f'JSON を解釈できません: {exc}') from exc
        if data.get('format') != FORMAT:
            raise CommandError(
                f'未対応の形式です: {data.get("format")!r}（期待: {FORMAT!r}）'
            )

        importer = Importer(owner, data, overwrite_questions=options['overwrite_questions'])
        with transaction.atomic():
            importer.run()

        s = importer.stats
        self.stdout.write(
            self.style.SUCCESS(
                'import_drill_data: '
                f'questions created={s["questions_created"]} updated={s["questions_updated"]} '
                f'skipped={s["questions_skipped"]} | sessions={s["sessions"]} '
                f'scores={s["scores"]} encounters={s["encounters"]} '
                f'reviews={s["reviews"]} messages={s["messages"]}'
            )
        )
