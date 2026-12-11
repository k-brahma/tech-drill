"""1 ユーザー分のドリルデータを JSON へ書き出す（本番移行・可搬バックアップ用）。

``dumpdata`` を使わない理由:

- PK を直書きするため取り込み先で PostgreSQL のシーケンスがずれる
- user の PK 整合や MFA secret の暗号鍵に依存し、環境を跨ぐと壊れやすい
- owner 単位で絞れない

ここでは **問題番号を自然キー**にし、user は email で指定する。取り込みは
``import_drill_data`` で行う。JSON の形式は ``FORMAT`` を参照。
"""

import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from drill.models import (
    AnswerReview,
    ChatThread,
    DrillSession,
    Question,
    QuestionEncounter,
    ScoreRecord,
    Tag,
)

FORMAT = 'tech-drill-export/1'


def _iso(value):
    return value.isoformat() if value is not None else None


def export_owner_data(owner) -> dict:
    """owner のカード・セッション・履歴を dict にまとめる（JSON 化はしない）。"""
    questions = (
        Question.objects.filter(owner=owner)
        .prefetch_related('tags', 'links')
        .order_by('number')
    )
    sessions = DrillSession.objects.filter(user=owner).select_related('tag').order_by('started_at')
    scores = (
        ScoreRecord.objects.filter(user=owner)
        .select_related('question')
        .order_by('answered_at', 'id')
    )
    encounters = (
        QuestionEncounter.objects.filter(user=owner)
        .select_related('question')
        .order_by('seen_at', 'id')
    )
    reviews = (
        AnswerReview.objects.filter(user=owner)
        .select_related('question')
        .order_by('created_at', 'id')
    )
    threads = (
        ChatThread.objects.filter(user=owner)
        .select_related('question')
        .prefetch_related('messages')
        .order_by('created_at')
    )

    return {
        'format': FORMAT,
        'owner_email': owner.email,
        'tags': list(
            Tag.objects.filter(owner=owner).order_by('name').values_list('name', flat=True)
        ),
        'questions': [
            {
                'number': q.number,
                'source': q.source,
                'title': q.title,
                'question_text': q.question_text,
                'hint_text': q.hint_text,
                'answer_text': q.answer_text,
                'explanation_text': q.explanation_text,
                'tags': [tag.name for tag in q.tags.all()],
                'links': [
                    {'url': link.url, 'label': link.label, 'note': link.note, 'order': link.order}
                    for link in q.links.all()
                ],
                'source_file': q.source_file,
                'locally_edited_at': _iso(q.locally_edited_at),
            }
            for q in questions
        ],
        'sessions': [
            {
                'id': str(s.id),
                'mode': s.mode,
                'tag': s.tag.name if s.tag else None,
                'weak_only': s.weak_only,
                'set_size': s.set_size,
                'started_at': _iso(s.started_at),
                'completed_at': _iso(s.completed_at),
            }
            for s in sessions
        ],
        'scores': [
            {
                'question_number': r.question.number,
                'session_id': str(r.session_id) if r.session_id else None,
                'result': r.result,
                'answered_at': _iso(r.answered_at),
            }
            for r in scores
        ],
        'encounters': [
            {
                'question_number': e.question.number,
                'session_id': str(e.session_id) if e.session_id else None,
                'seen_at': _iso(e.seen_at),
            }
            for e in encounters
        ],
        'reviews': [
            {
                'question_number': r.question.number,
                'answer_text': r.answer_text,
                'verdict': r.verdict,
                'score': r.score,
                'feedback': r.feedback,
                'created_at': _iso(r.created_at),
            }
            for r in reviews
        ],
        'threads': [
            {
                'question_number': t.question.number,
                'created_at': _iso(t.created_at),
                'messages': [
                    {'role': m.role, 'content': m.content, 'created_at': _iso(m.created_at)}
                    for m in t.messages.all()
                ],
            }
            for t in threads
        ],
    }


class Command(BaseCommand):
    help = '1 ユーザー分のドリルデータ（カード・履歴・AI 記録）を JSON へ書き出す'

    def add_arguments(self, parser):
        parser.add_argument('--owner', required=True, help='対象ユーザー（email）')
        parser.add_argument('--out', required=True, help='出力先 JSON ファイルパス')

    def handle(self, *args, **options):
        User = get_user_model()
        try:
            owner = User.objects.get(email=options['owner'])
        except User.DoesNotExist as exc:
            raise CommandError(f'ユーザーが見つかりません: {options["owner"]}') from exc

        data = export_owner_data(owner)
        out = Path(options['out'])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')

        self.stdout.write(
            self.style.SUCCESS(
                'export_drill_data: '
                f'questions={len(data["questions"])} sessions={len(data["sessions"])} '
                f'scores={len(data["scores"])} encounters={len(data["encounters"])} '
                f'reviews={len(data["reviews"])} threads={len(data["threads"])} -> {out}'
            )
        )
