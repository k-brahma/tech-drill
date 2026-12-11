"""export_drill_data / import_drill_data（本番移行用の JSON 往復）を検証する。"""

import json

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from drill.management.commands.export_drill_data import FORMAT, export_owner_data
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

User = get_user_model()


@pytest.fixture
def source_user(db):
    return User.objects.create_user(email='source@example.com', password='password123')


@pytest.fixture
def target_user(db):
    return User.objects.create_user(email='target@example.com', password='password123')


def _build_dataset(owner):
    """カード・セッション・各履歴を 1 通り作る。"""
    tag = Tag.objects.create(owner=owner, name='サンプルカテゴリ')
    vault_card = Question.objects.create(
        owner=owner,
        number=1,
        source=Question.SOURCE_VAULT,
        title='vault カード',
        question_text='vault の問題',
        hint_text='ヒント',
        answer_text='vault の答え',
        explanation_text='解説',
        source_file='サンプルカテゴリ/サンプルQ01.md',
    )
    vault_card.tags.set([tag])
    QuestionLink.objects.create(
        question=vault_card, url='https://docs.example.com/a', note='注記', order=0
    )
    app_card = Question.objects.create(
        owner=owner,
        number=Question.APP_NUMBER_START,
        source=Question.SOURCE_APP,
        title='app カード',
        question_text='app の問題',
        answer_text='app の答え',
        locally_edited_at=timezone.now(),
    )
    app_card.tags.set([tag])

    session = DrillSession.objects.create(
        user=owner, mode=DrillSession.MODE_SET, set_size=2, tag=tag
    )
    ScoreRecord.objects.create(
        user=owner, question=vault_card, session=session, result=ScoreRecord.RESULT_CORRECT
    )
    ScoreRecord.objects.create(
        user=owner, question=app_card, result=ScoreRecord.RESULT_WRONG
    )
    QuestionEncounter.objects.create(user=owner, question=vault_card, session=session)
    AnswerReview.objects.create(
        user=owner,
        question=vault_card,
        answer_text='学習者の回答',
        verdict=ScoreRecord.RESULT_PARTIAL,
        score=55,
        feedback='講評',
    )
    thread = ChatThread.objects.create(user=owner, question=vault_card)
    ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_USER, content='質問')
    ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_ASSISTANT, content='回答')
    return {'tag': tag, 'vault_card': vault_card, 'app_card': app_card, 'session': session}


@pytest.mark.django_db
class TestExportDrillDataExportOwnerData:
    def test_export_owner_data_includes_all_sections(self, source_user):
        """カード・セッション・各履歴をすべて含む。"""
        _build_dataset(source_user)

        data = export_owner_data(source_user)

        assert data['format'] == FORMAT
        assert data['owner_email'] == source_user.email
        assert len(data['questions']) == 2
        assert len(data['sessions']) == 1
        assert len(data['scores']) == 2
        assert len(data['encounters']) == 1
        assert len(data['reviews']) == 1
        assert data['threads'][0]['messages'][0]['content'] == '質問'

    def test_export_owner_data_uses_question_number_as_key(self, source_user):
        """履歴は PK ではなく問題番号で参照する。"""
        _build_dataset(source_user)

        data = export_owner_data(source_user)

        assert {score['question_number'] for score in data['scores']} == {
            1,
            Question.APP_NUMBER_START,
        }

    def test_export_owner_data_keeps_card_source_and_links(self, source_user):
        """source と参照リンクを保持する。"""
        _build_dataset(source_user)

        data = export_owner_data(source_user)

        sources = {q['number']: q['source'] for q in data['questions']}
        assert sources[1] == Question.SOURCE_VAULT
        assert sources[Question.APP_NUMBER_START] == Question.SOURCE_APP
        vault = next(q for q in data['questions'] if q['number'] == 1)
        assert vault['links'][0]['url'] == 'https://docs.example.com/a'

    def test_export_owner_data_excludes_other_users(self, source_user, target_user):
        """他ユーザーのデータは含まない。"""
        _build_dataset(source_user)
        Question.objects.create(
            owner=target_user, number=1, question_text='他人', answer_text='他人'
        )

        data = export_owner_data(source_user)

        assert all(q['question_text'] != '他人' for q in data['questions'])


@pytest.mark.django_db
class TestExportDrillDataCommand:
    def test_command_writes_json_file(self, source_user, tmp_path):
        """JSON ファイルを書き出す。"""
        _build_dataset(source_user)
        out = tmp_path / 'export.json'

        call_command('export_drill_data', '--owner', source_user.email, '--out', str(out))

        data = json.loads(out.read_text(encoding='utf-8'))
        assert data['format'] == FORMAT

    def test_command_requires_existing_owner(self, tmp_path):
        """存在しないユーザーは CommandError。"""
        with pytest.raises(CommandError):
            call_command(
                'export_drill_data',
                '--owner',
                'nobody@example.com',
                '--out',
                str(tmp_path / 'x.json'),
            )


@pytest.mark.django_db
class TestImportDrillDataCommand:
    def _export_to(self, owner, tmp_path):
        out = tmp_path / 'export.json'
        call_command('export_drill_data', '--owner', owner.email, '--out', str(out))
        return out

    def test_import_recreates_cards_and_histories_for_another_user(
        self, source_user, target_user, tmp_path
    ):
        """別ユーザーへカードと履歴を移送できる。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)

        call_command('import_drill_data', '--owner', target_user.email, str(path))

        assert Question.objects.filter(owner=target_user).count() == 2
        assert ScoreRecord.objects.filter(user=target_user).count() == 2
        assert QuestionEncounter.objects.filter(user=target_user).count() == 1
        assert AnswerReview.objects.filter(user=target_user).count() == 1
        assert ChatMessage.objects.filter(thread__user=target_user).count() == 2

    def test_import_preserves_timestamps(self, source_user, target_user, tmp_path):
        """auto_now_add の時刻を元の値へ復元する。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)
        original = ScoreRecord.objects.filter(user=source_user).earliest('answered_at')

        call_command('import_drill_data', '--owner', target_user.email, str(path))

        restored = ScoreRecord.objects.filter(user=target_user).earliest('answered_at')
        assert restored.answered_at == original.answered_at

    def test_import_keeps_app_card_source_and_number(self, source_user, target_user, tmp_path):
        """アプリ内作成カードは source と番号を保つ。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)

        call_command('import_drill_data', '--owner', target_user.email, str(path))

        card = Question.objects.get(owner=target_user, number=Question.APP_NUMBER_START)
        assert card.source == Question.SOURCE_APP
        assert card.locally_edited_at is not None

    def test_import_is_idempotent_across_repeated_runs(
        self, source_user, target_user, tmp_path
    ):
        """複数回取り込んでも履歴が二重にならない。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)

        for _ in range(3):
            call_command('import_drill_data', '--owner', target_user.email, str(path))

        assert Question.objects.filter(owner=target_user).count() == 2
        assert ScoreRecord.objects.filter(user=target_user).count() == 2
        assert DrillSession.objects.filter(user=target_user).count() == 1
        assert ChatMessage.objects.filter(thread__user=target_user).count() == 2

    def test_import_does_not_touch_existing_cards_by_default(
        self, source_user, target_user, tmp_path
    ):
        """既定では取り込み先の既存カードを上書きしない。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)
        Question.objects.create(
            owner=target_user,
            number=1,
            title='取り込み先の既存カード',
            question_text='既存',
            answer_text='既存',
        )

        call_command('import_drill_data', '--owner', target_user.email, str(path))

        assert Question.objects.get(owner=target_user, number=1).title == '取り込み先の既存カード'

    def test_import_overwrite_questions_replaces_existing_cards(
        self, source_user, target_user, tmp_path
    ):
        """--overwrite-questions なら既存カードを JSON で置き換える。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)
        Question.objects.create(
            owner=target_user,
            number=1,
            title='取り込み先の既存カード',
            question_text='既存',
            answer_text='既存',
        )

        call_command(
            'import_drill_data', '--owner', target_user.email, str(path), '--overwrite-questions'
        )

        assert Question.objects.get(owner=target_user, number=1).title == 'vault カード'

    def test_import_rejects_unknown_format(self, target_user, tmp_path):
        """未対応の format は CommandError。"""
        path = tmp_path / 'bad.json'
        path.write_text(json.dumps({'format': 'other/9'}), encoding='utf-8')

        with pytest.raises(CommandError):
            call_command('import_drill_data', '--owner', target_user.email, str(path))

    def test_import_rejects_missing_file(self, target_user, tmp_path):
        """ファイルが無ければ CommandError。"""
        with pytest.raises(CommandError):
            call_command(
                'import_drill_data', '--owner', target_user.email, str(tmp_path / 'none.json')
            )

    def test_import_rejects_broken_json(self, target_user, tmp_path):
        """壊れた JSON は CommandError。"""
        path = tmp_path / 'broken.json'
        path.write_text('{', encoding='utf-8')

        with pytest.raises(CommandError):
            call_command('import_drill_data', '--owner', target_user.email, str(path))

    def test_import_requires_existing_owner(self, source_user, tmp_path):
        """取り込み先ユーザーが無ければ CommandError。"""
        _build_dataset(source_user)
        path = self._export_to(source_user, tmp_path)

        with pytest.raises(CommandError):
            call_command('import_drill_data', '--owner', 'nobody@example.com', str(path))
