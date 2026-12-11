"""drill API（/api/drill/、JWT 認証必須）を検証する。

accounts/tests/test_api の書き方に合わせ、``accounts.auth.get_tokens_for_user`` で
発行した実 JWT を Authorization ヘッダに載せて ``ninja.testing.TestClient`` で叩く。
Anthropic API への呼び出しは必ず ``drill.api.stream_tutor_reply`` /
``drill.api.grade_answer`` を patch する。
"""

import json

import pytest
from django.contrib.auth import get_user_model
from ninja.testing import TestClient

from accounts.auth import get_tokens_for_user
from billing.services import grant_admin_credits
from drill.ai_service import GradingError, LibrarianError
from drill.api import router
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

client = TestClient(router)


@pytest.fixture
def user():
    return User.objects.create_user(email='user@example.com', password='password123')


@pytest.fixture
def other_user():
    return User.objects.create_user(email='other@example.com', password='password123')


@pytest.fixture
def auth_headers(user):
    tokens = get_tokens_for_user(user)
    return {'Authorization': f'Bearer {tokens["access"]}'}


@pytest.fixture
def other_auth_headers(other_user):
    tokens = get_tokens_for_user(other_user)
    return {'Authorization': f'Bearer {tokens["access"]}'}


def _create_question(owner, number=1, **kwargs):
    defaults = {'question_text': 'サンプル問題', 'answer_text': 'サンプル答え'}
    defaults.update(kwargs)
    return Question.objects.create(owner=owner, number=number, **defaults)


def _sse_events(response):
    """SSE レスポンスを data: 行ごとの dict リストへ変換する。

    ninja TestClient は streaming body を content に集約済み。
    """
    body = response.content.decode('utf-8')
    events = []
    for chunk in body.split('\n\n'):
        chunk = chunk.strip()
        if not chunk:
            continue
        assert chunk.startswith('data: ')
        events.append(json.loads(chunk[len('data: ') :]))
    return events


@pytest.mark.django_db
class TestDrillApiAuthentication:
    def test_unauthenticated_request_returns_401(self):
        response = client.get('/tags/')
        assert response.status_code == 401


@pytest.mark.django_db
class TestDrillApiListTags:
    def test_list_tags_scoped_to_owner(self, user, other_user, auth_headers):
        tag = Tag.objects.create(owner=user, name='タグA')
        question = _create_question(user, number=1)
        question.tags.set([tag])
        Tag.objects.create(owner=other_user, name='他人のタグ')

        response = client.get('/tags/', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]['name'] == 'タグA'
        assert data[0]['question_count'] == 1


@pytest.mark.django_db
class TestDrillApiListQuestions:
    def test_list_questions_scoped_to_owner(self, user, other_user, auth_headers):
        _create_question(user, number=1)
        _create_question(other_user, number=1)

        response = client.get('/questions/', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1

    def test_list_questions_filters_by_tag_id(self, user, auth_headers):
        tag = Tag.objects.create(owner=user, name='タグA')
        matching = _create_question(user, number=1)
        matching.tags.set([tag])
        _create_question(user, number=2)

        response = client.get(f'/questions/?tag_id={tag.id}', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]['id'] == str(matching.id)

    def test_list_questions_filters_by_title_query(self, user, auth_headers):
        _create_question(user, number=1, title='サンプルタイトル')
        _create_question(user, number=2, title='別の話題')

        response = client.get('/questions/?q=サンプル', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]['title'] == 'サンプルタイトル'

    def test_list_questions_defaults_to_number_order(self, user, auth_headers):
        """既定は番号順（集計 annotate で Meta.ordering が落ちないこと）。"""
        for number in (30, 5, 12, 1000, 1):
            _create_question(user, number=number)

        response = client.get('/questions/', headers=auth_headers)

        assert response.status_code == 200
        assert [item['number'] for item in response.json()] == [1, 5, 12, 30, 1000]

    def test_list_questions_number_order_is_kept_with_score_history(self, user, auth_headers):
        """回答履歴があっても番号順が崩れない。"""
        first = _create_question(user, number=2)
        second = _create_question(user, number=1)
        ScoreRecord.objects.create(user=user, question=first, result=ScoreRecord.RESULT_WRONG)
        ScoreRecord.objects.create(user=user, question=second, result=ScoreRecord.RESULT_CORRECT)

        response = client.get('/questions/', headers=auth_headers)

        assert [item['number'] for item in response.json()] == [1, 2]

    def test_list_questions_sort_weakness_orders_descending_and_unanswered_last(
        self, user, auth_headers
    ):
        weak = _create_question(user, number=1, title='弱い')
        strong = _create_question(user, number=2, title='強い')
        unanswered = _create_question(user, number=3, title='未回答')
        ScoreRecord.objects.create(user=user, question=weak, result=ScoreRecord.RESULT_WRONG)
        ScoreRecord.objects.create(user=user, question=strong, result=ScoreRecord.RESULT_CORRECT)

        response = client.get('/questions/?sort=weakness', headers=auth_headers)

        assert response.status_code == 200
        ids = [item['id'] for item in response.json()]
        assert ids == [str(weak.id), str(strong.id), str(unanswered.id)]


@pytest.mark.django_db
class TestDrillApiGetQuestion:
    def test_get_question_returns_owned_question(self, user, auth_headers):
        question = _create_question(user, number=1)

        response = client.get(f'/questions/{question.id}/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['id'] == str(question.id)

    def test_get_question_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        question = _create_question(other_user, number=1)

        response = client.get(f'/questions/{question.id}/', headers=auth_headers)

        assert response.status_code == 404


@pytest.mark.django_db
class TestDrillApiNextQuestion:
    def test_next_question_no_cards_returns_null_with_message(self, user, auth_headers):
        response = client.get('/questions/next/', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data['question'] is None
        assert data['message']

    def test_next_question_returns_a_card(self, user, auth_headers):
        _create_question(user, number=1)

        response = client.get('/questions/next/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['question'] is not None

    def test_next_question_filters_by_tag_id(self, user, auth_headers):
        tag = Tag.objects.create(owner=user, name='タグA')
        matching = _create_question(user, number=1)
        matching.tags.set([tag])
        _create_question(user, number=2)

        response = client.get(f'/questions/next/?tag_id={tag.id}', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['question']['id'] == str(matching.id)

    def test_next_question_weak_only_no_weak_cards_returns_message(self, user, auth_headers):
        question = _create_question(user, number=1)
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_CORRECT)

        response = client.get('/questions/next/?weak_only=true', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data['question'] is None
        assert data['message']


@pytest.mark.django_db
class TestDrillApiAdjacentQuestion:
    def test_returns_next_question_without_session(self, user, auth_headers):
        """セッションなしでも番号順の次のカードを返す。"""
        _create_question(user, number=1)
        expected = _create_question(user, number=4)

        response = client.get(
            '/questions/adjacent/?current_number=1&direction=next',
            headers=auth_headers,
        )

        assert response.status_code == 200
        assert response.json()['question']['id'] == str(expected.id)

    def test_returns_message_at_first_question(self, user, auth_headers):
        """先頭より前にカードがなければ案内を返す。"""
        _create_question(user, number=1)

        response = client.get(
            '/questions/adjacent/?current_number=1&direction=previous',
            headers=auth_headers,
        )

        assert response.status_code == 200
        assert response.json()['question'] is None
        assert response.json()['message']


@pytest.mark.django_db
class TestDrillApiRecordAnswer:
    def test_record_answer_created_and_appends_history(self, user, auth_headers):
        question = _create_question(user, number=1)

        first = client.post(
            '/answers/',
            json={'question_id': str(question.id), 'result': 'correct'},
            headers=auth_headers,
        )
        second = client.post(
            '/answers/',
            json={'question_id': str(question.id), 'result': 'wrong'},
            headers=auth_headers,
        )

        assert first.status_code == 201
        assert second.status_code == 201
        assert ScoreRecord.objects.filter(user=user, question=question).count() == 2

    def test_record_answer_invalid_result_returns_400(self, user, auth_headers):
        question = _create_question(user, number=1)

        response = client.post(
            '/answers/',
            json={'question_id': str(question.id), 'result': 'invalid'},
            headers=auth_headers,
        )

        assert response.status_code == 400

    def test_record_answer_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        question = _create_question(other_user, number=1)

        response = client.post(
            '/answers/',
            json={'question_id': str(question.id), 'result': 'correct'},
            headers=auth_headers,
        )

        assert response.status_code == 404

    def test_record_answer_other_users_session_returns_404(
        self, user, other_user, auth_headers
    ):
        question = _create_question(user, number=1)
        other_session = DrillSession.objects.create(user=other_user)

        response = client.post(
            '/answers/',
            json={
                'question_id': str(question.id),
                'result': 'correct',
                'session_id': str(other_session.id),
            },
            headers=auth_headers,
        )

        assert response.status_code == 404


@pytest.mark.django_db
class TestDrillApiScoreHistory:
    def test_score_history_returns_newest_first(self, user, auth_headers):
        question = _create_question(user, number=1)
        first = ScoreRecord.objects.create(
            user=user, question=question, result=ScoreRecord.RESULT_CORRECT
        )
        second = ScoreRecord.objects.create(
            user=user, question=question, result=ScoreRecord.RESULT_WRONG
        )

        response = client.get('/answers/', headers=auth_headers)

        assert response.status_code == 200
        ids = [item['id'] for item in response.json()]
        assert ids == [second.id, first.id]

    def test_score_history_filters_by_question_id(self, user, auth_headers):
        question_a = _create_question(user, number=1)
        question_b = _create_question(user, number=2)
        ScoreRecord.objects.create(
            user=user, question=question_a, result=ScoreRecord.RESULT_CORRECT
        )
        ScoreRecord.objects.create(user=user, question=question_b, result=ScoreRecord.RESULT_WRONG)

        response = client.get(f'/answers/?question_id={question_a.id}', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]['question_number'] == question_a.number

    def test_score_history_items_include_question_id(self, user, auth_headers):
        """履歴から問題ページへリンクできるよう question_id を返す。"""
        question = _create_question(user, number=1)
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_CORRECT)

        response = client.get('/answers/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()[0]['question_id'] == str(question.id)

    def test_score_history_limit_is_clamped(self, user, auth_headers):
        question = _create_question(user, number=1)
        for _ in range(3):
            ScoreRecord.objects.create(
                user=user, question=question, result=ScoreRecord.RESULT_CORRECT
            )

        response = client.get('/answers/?limit=1000', headers=auth_headers)

        assert response.status_code == 200
        # limit は 500 に clamp されるが、実データが 3 件なので 3 件だけ返る
        assert len(response.json()) == 3

        response_zero = client.get('/answers/?limit=0', headers=auth_headers)
        assert response_zero.status_code == 200
        # limit は最低 1 に clamp される
        assert len(response_zero.json()) == 1


@pytest.mark.django_db
class TestDrillApiStartSession:
    def test_start_session_endless_mode(self, user, auth_headers):
        response = client.post('/sessions/', json={'mode': 'endless'}, headers=auth_headers)

        assert response.status_code == 201
        assert response.json()['mode'] == 'endless'

    def test_start_session_set_mode_requires_set_size(self, user, auth_headers):
        response = client.post('/sessions/', json={'mode': 'set'}, headers=auth_headers)

        assert response.status_code == 400

    def test_start_session_set_mode_with_set_size(self, user, auth_headers):
        response = client.post(
            '/sessions/', json={'mode': 'set', 'set_size': 5}, headers=auth_headers
        )

        assert response.status_code == 201
        assert response.json()['set_size'] == 5

    def test_start_session_invalid_mode_returns_400(self, user, auth_headers):
        response = client.post('/sessions/', json={'mode': 'bogus'}, headers=auth_headers)

        assert response.status_code == 400


@pytest.mark.django_db
class TestDrillApiGetSession:
    def test_get_session_other_users_session_returns_404(
        self, user, other_user, auth_headers
    ):
        session = DrillSession.objects.create(user=other_user)

        response = client.get(f'/sessions/{session.id}/', headers=auth_headers)

        assert response.status_code == 404

    def test_get_session_returns_owned_session(self, user, auth_headers):
        session = DrillSession.objects.create(user=user)

        response = client.get(f'/sessions/{session.id}/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['id'] == str(session.id)


@pytest.mark.django_db
class TestDrillApiSessionNextQuestion:
    def test_session_next_question_other_users_session_returns_404(
        self, user, other_user, auth_headers
    ):
        session = DrillSession.objects.create(user=other_user)

        response = client.get(f'/sessions/{session.id}/next/', headers=auth_headers)

        assert response.status_code == 404

    def test_session_next_question_set_mode_excludes_already_answered(self, user, auth_headers):
        session = DrillSession.objects.create(
            user=user, mode=DrillSession.MODE_SET, set_size=5
        )
        answered = _create_question(user, number=1)
        remaining = _create_question(user, number=2)
        ScoreRecord.objects.create(
            user=user, question=answered, session=session, result=ScoreRecord.RESULT_CORRECT
        )

        response = client.get(f'/sessions/{session.id}/next/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['question']['id'] == str(remaining.id)

    def test_session_next_question_set_mode_exhausted_returns_null_with_message(
        self, user, auth_headers
    ):
        session = DrillSession.objects.create(
            user=user, mode=DrillSession.MODE_SET, set_size=1
        )
        question = _create_question(user, number=1)
        ScoreRecord.objects.create(
            user=user, question=question, session=session, result=ScoreRecord.RESULT_CORRECT
        )

        response = client.get(f'/sessions/{session.id}/next/', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data['question'] is None
        assert data['message']


    def test_session_next_question_endless_mode_no_candidates_returns_message(
        self, user, auth_headers
    ):
        session = DrillSession.objects.create(user=user)

        response = client.get(f'/sessions/{session.id}/next/', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data['question'] is None
        assert data['message']


@pytest.mark.django_db
class TestDrillApiSessionAdjacentQuestion:
    def test_returns_adjacent_question_within_session_tag(self, user, auth_headers):
        """セッションのカテゴリ内で番号順の隣接カードを返す。"""
        tag = Tag.objects.create(owner=user, name='対象')
        session = DrillSession.objects.create(user=user, tag=tag)
        current = _create_question(user, number=5)
        current.tags.add(tag)
        expected = _create_question(user, number=8)
        expected.tags.add(tag)
        _create_question(user, number=6)

        response = client.get(
            f'/sessions/{session.id}/adjacent/?current_number=5&direction=next',
            headers=auth_headers,
        )

        assert response.status_code == 200
        assert response.json()['question']['id'] == str(expected.id)

    def test_invalid_direction_returns_400(self, user, auth_headers):
        """未対応の方向は 400 を返す。"""
        session = DrillSession.objects.create(user=user)

        response = client.get(
            f'/sessions/{session.id}/adjacent/?current_number=1&direction=sideways',
            headers=auth_headers,
        )

        assert response.status_code == 400


@pytest.mark.django_db
class TestDrillApiCompleteSession:
    def test_complete_session_sets_completed_at(self, user, auth_headers):
        session = DrillSession.objects.create(user=user)

        response = client.post(f'/sessions/{session.id}/complete/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['completed_at'] is not None

    def test_complete_session_is_idempotent(self, user, auth_headers):
        session = DrillSession.objects.create(user=user)

        first = client.post(f'/sessions/{session.id}/complete/', headers=auth_headers)
        second = client.post(f'/sessions/{session.id}/complete/', headers=auth_headers)

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()['completed_at'] == second.json()['completed_at']


@pytest.mark.django_db
class TestDrillApiSummary:
    def test_summary_reports_totals_and_weak_count(self, user, auth_headers):
        tag = Tag.objects.create(owner=user, name='タグA')
        weak = _create_question(user, number=1)
        weak.tags.set([tag])
        strong = _create_question(user, number=2)
        _create_question(user, number=3)  # 未回答カード（weak 対象外であることの確認用）
        ScoreRecord.objects.create(user=user, question=weak, result=ScoreRecord.RESULT_WRONG)
        ScoreRecord.objects.create(user=user, question=strong, result=ScoreRecord.RESULT_CORRECT)

        response = client.get('/summary/', headers=auth_headers)

        assert response.status_code == 200
        data = response.json()
        assert data['total_questions'] == 3
        assert data['answered_questions'] == 2
        assert data['total_answers'] == 2
        assert data['weak_questions'] == 1
        assert data['tags'][0]['name'] == 'タグA'


@pytest.mark.django_db
class TestDrillApiGetThread:
    def test_get_thread_creates_on_first_call(self, user, auth_headers):
        question = _create_question(user, number=1)

        response = client.get(f'/questions/{question.id}/thread/', headers=auth_headers)

        assert response.status_code == 200
        assert ChatThread.objects.filter(user=user, question=question).count() == 1
        assert response.json()['messages'] == []

    def test_get_thread_second_call_reuses_same_thread(self, user, auth_headers):
        question = _create_question(user, number=1)

        first = client.get(f'/questions/{question.id}/thread/', headers=auth_headers)
        second = client.get(f'/questions/{question.id}/thread/', headers=auth_headers)

        assert first.json()['id'] == second.json()['id']
        assert ChatThread.objects.filter(user=user, question=question).count() == 1

    def test_get_thread_returns_messages_in_order(self, user, auth_headers):
        question = _create_question(user, number=1)
        thread = ChatThread.objects.create(user=user, question=question)
        ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_USER, content='質問1')
        ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_ASSISTANT, content='返信1')

        response = client.get(f'/questions/{question.id}/thread/', headers=auth_headers)

        contents = [m['content'] for m in response.json()['messages']]
        assert contents == ['質問1', '返信1']


@pytest.mark.django_db
class TestDrillApiSendChatMessage:
    def test_send_chat_message_streams_and_saves_messages(self, user, auth_headers):
        question = _create_question(user, number=1)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                'drill.api.stream_tutor_reply',
                lambda question, history: iter(['こん', 'にちは']),
            )
            response = client.post(
                f'/questions/{question.id}/chat/',
                json={'message': 'こんにちは先生'},
                headers=auth_headers,
            )

        assert response.status_code == 200
        events = _sse_events(response)
        assert [e['delta'] for e in events[:-1]] == ['こん', 'にちは']
        assert events[-1]['done'] is True

        thread = ChatThread.objects.get(user=user, question=question)
        messages = list(thread.messages.order_by('created_at'))
        assert [m.role for m in messages] == [ChatMessage.ROLE_USER, ChatMessage.ROLE_ASSISTANT]
        assert messages[0].content == 'こんにちは先生'
        assert messages[1].content == 'こんにちは'

    def test_send_chat_message_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        question = _create_question(other_user, number=1)

        response = client.post(
            f'/questions/{question.id}/chat/',
            json={'message': 'こんにちは'},
            headers=auth_headers,
        )

        assert response.status_code == 404

    def test_send_chat_message_exception_returns_error_event_and_does_not_save_assistant(
        self, user, auth_headers
    ):
        question = _create_question(user, number=1)

        def _raise(question, history):
            raise RuntimeError('boom')
            yield  # pragma: no cover - ジェネレータにするためのダミー yield

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.stream_tutor_reply', _raise)
            response = client.post(
                f'/questions/{question.id}/chat/',
                json={'message': 'こんにちは'},
                headers=auth_headers,
            )

        assert response.status_code == 200
        events = _sse_events(response)
        assert 'error' in events[-1]

        thread = ChatThread.objects.get(user=user, question=question)
        messages = list(thread.messages.all())
        assert len(messages) == 1
        assert messages[0].role == ChatMessage.ROLE_USER


@pytest.mark.django_db
class TestDrillApiGetQuestionByNumber:
    def test_get_question_by_number_returns_owned_question(self, user, auth_headers):
        """permalink 用に問題番号でカードを引ける。"""
        question = _create_question(user, number=42)

        response = client.get('/questions/by-number/42/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()['id'] == str(question.id)

    def test_get_question_by_number_other_users_number_returns_404(
        self, user, other_user, auth_headers
    ):
        """同じ番号でも他ユーザーのカードは引けない。"""
        _create_question(other_user, number=42)

        response = client.get('/questions/by-number/42/', headers=auth_headers)

        assert response.status_code == 404

    def test_get_question_by_number_unknown_number_returns_404(self, user, auth_headers):
        """存在しない番号は 404。"""
        response = client.get('/questions/by-number/999/', headers=auth_headers)

        assert response.status_code == 404

    def test_get_question_by_number_does_not_record_encounter_by_default(
        self, user, auth_headers
    ):
        """解説を読むだけでは出題記録を残さない。"""
        _create_question(user, number=42)

        client.get('/questions/by-number/42/', headers=auth_headers)

        assert not QuestionEncounter.objects.exists()

    def test_get_question_by_number_with_mark_seen_records_encounter(self, user, auth_headers):
        """出題画面からの取得（mark_seen=true）では出題記録を残す。"""
        question = _create_question(user, number=42)

        client.get('/questions/by-number/42/?mark_seen=true', headers=auth_headers)

        assert QuestionEncounter.objects.filter(user=user, question=question).count() == 1


@pytest.mark.django_db
class TestDrillApiUpdateQuestion:
    def test_update_question_updates_only_given_fields_and_marks_locally_edited(
        self, user, auth_headers
    ):
        """渡したフィールドだけ更新し、locally_edited_at を立てる。"""
        question = _create_question(
            user, number=1, question_text='元の問題', answer_text='元の答え', hint_text='元ヒント'
        )

        response = client.put(
            f'/questions/{question.id}/',
            json={'hint_text': '新しいヒント'},
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data['hint_text'] == '新しいヒント'
        assert data['question_text'] == '元の問題'
        assert data['answer_text'] == '元の答え'
        assert data['locally_edited_at'] is not None

        question.refresh_from_db()
        assert question.hint_text == '新しいヒント'
        assert question.locally_edited_at is not None

    def test_update_question_replaces_links_with_order(self, user, auth_headers):
        """links を渡すと旧リンクを削除して order 付きで作り直す。"""
        question = _create_question(user, number=1)
        QuestionLink.objects.create(question=question, url='https://docs.example.com/old', order=0)

        response = client.put(
            f'/questions/{question.id}/',
            json={
                'links': [
                    {'url': 'https://docs.example.com/a', 'label': '', 'note': '注記A'},
                    {'url': 'https://docs.example.com/b', 'label': '', 'note': ''},
                ]
            },
            headers=auth_headers,
        )

        assert response.status_code == 200
        links = list(question.links.order_by('order'))
        assert [link.url for link in links] == [
            'https://docs.example.com/a',
            'https://docs.example.com/b',
        ]
        assert [link.order for link in links] == [0, 1]
        assert links[0].note == '注記A'

    def test_update_question_blank_question_text_returns_400(self, user, auth_headers):
        """問題文を空にはできない。"""
        question = _create_question(user, number=1)

        response = client.put(
            f'/questions/{question.id}/', json={'question_text': '   '}, headers=auth_headers
        )

        assert response.status_code == 400

    def test_update_question_blank_answer_text_returns_400(self, user, auth_headers):
        """答えを空にはできない。"""
        question = _create_question(user, number=1)

        response = client.put(
            f'/questions/{question.id}/', json={'answer_text': ''}, headers=auth_headers
        )

        assert response.status_code == 400

    def test_update_question_with_empty_payload_keeps_locally_edited_at_none(
        self, user, auth_headers
    ):
        """全フィールド未指定なら編集扱いにしない。"""
        question = _create_question(user, number=1)

        response = client.put(f'/questions/{question.id}/', json={}, headers=auth_headers)

        assert response.status_code == 200
        question.refresh_from_db()
        assert question.locally_edited_at is None

    def test_update_question_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        """他ユーザーのカードは編集できない。"""
        question = _create_question(other_user, number=1)

        response = client.put(
            f'/questions/{question.id}/', json={'hint_text': 'x'}, headers=auth_headers
        )

        assert response.status_code == 404


@pytest.mark.django_db
class TestDrillApiGradeUserAnswer:
    def _fake_grade(self, verdict='partial', score=60, feedback='講評本文'):
        return lambda question, answer_text: {
            'verdict': verdict,
            'score': score,
            'feedback': feedback,
        }

    def test_grade_user_answer_returns_review_and_saves_it(self, user, auth_headers):
        """採点結果を返し、AnswerReview として保存する。"""
        question = _create_question(user, number=1)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.grade_answer', self._fake_grade())
            response = client.post(
                f'/questions/{question.id}/grade/',
                json={'answer_text': '学習者が書いた回答'},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data['verdict'] == 'partial'
        assert data['score'] == 60
        assert data['feedback'] == '講評本文'

        review = AnswerReview.objects.get(id=data['review_id'])
        assert review.user == user
        assert review.question == question
        assert review.answer_text == '学習者が書いた回答'

    def test_grade_user_answer_blank_answer_returns_400_without_saving(self, user, auth_headers):
        """空白のみの回答は 400。AnswerReview も作らない。"""
        question = _create_question(user, number=1)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.grade_answer', self._fake_grade())
            response = client.post(
                f'/questions/{question.id}/grade/',
                json={'answer_text': '   '},
                headers=auth_headers,
            )

        assert response.status_code == 400
        assert not AnswerReview.objects.exists()

    def test_grade_user_answer_grading_error_returns_502_without_saving(self, user, auth_headers):
        """AI 採点失敗は 502。AnswerReview も作らない。"""
        question = _create_question(user, number=1)

        def _raise(question, answer_text):
            raise GradingError('boom')

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.grade_answer', _raise)
            response = client.post(
                f'/questions/{question.id}/grade/',
                json={'answer_text': '回答'},
                headers=auth_headers,
            )

        assert response.status_code == 502
        assert not AnswerReview.objects.exists()

    def test_grade_user_answer_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        """他ユーザーのカードは採点できない。"""
        question = _create_question(other_user, number=1)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.grade_answer', self._fake_grade())
            response = client.post(
                f'/questions/{question.id}/grade/',
                json={'answer_text': '回答'},
                headers=auth_headers,
            )

        assert response.status_code == 404

    def test_grade_user_answer_without_auth_returns_401(self, user):
        """未認証は 401。"""
        question = _create_question(user, number=1)

        response = client.post(f'/questions/{question.id}/grade/', json={'answer_text': '回答'})

        assert response.status_code == 401


@pytest.mark.django_db
class TestDrillApiListAnswerReviews:
    def _create_review(self, user, question, **kwargs):
        defaults = {
            'answer_text': '学習者の回答',
            'verdict': ScoreRecord.RESULT_PARTIAL,
            'score': 55,
            'feedback': '講評',
        }
        defaults.update(kwargs)
        return AnswerReview.objects.create(user=user, question=question, **defaults)

    def test_list_answer_reviews_returns_newest_first(self, user, auth_headers):
        """採点履歴を新しい順で返す。"""
        question = _create_question(user, number=1)
        first = self._create_review(user, question, answer_text='1回目')
        second = self._create_review(user, question, answer_text='2回目')

        response = client.get(f'/questions/{question.id}/reviews/', headers=auth_headers)

        assert response.status_code == 200
        assert [item['id'] for item in response.json()] == [second.id, first.id]

    def test_list_answer_reviews_excludes_other_users_reviews(
        self, user, other_user, auth_headers
    ):
        """他ユーザーの採点は混ざらない。"""
        question = _create_question(user, number=1)
        self._create_review(other_user, question)

        response = client.get(f'/questions/{question.id}/reviews/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json() == []

    def test_list_answer_reviews_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        """他ユーザーのカードの採点履歴は見られない。"""
        question = _create_question(other_user, number=1)

        response = client.get(f'/questions/{question.id}/reviews/', headers=auth_headers)

        assert response.status_code == 404

    def test_list_answer_reviews_limit_is_clamped(self, user, auth_headers):
        """limit は 1 未満に落ちない。"""
        question = _create_question(user, number=1)
        self._create_review(user, question)

        response = client.get(f'/questions/{question.id}/reviews/?limit=0', headers=auth_headers)

        assert response.status_code == 200
        assert len(response.json()) == 1


@pytest.mark.django_db
class TestDrillApiLibraryAsk:
    def _fake_ask(self, **overrides):
        result = {'intent': 'search', 'message': '見つかりました', 'matches': [], 'drafts': []}
        result.update(overrides)
        return lambda user, prompt: result

    def test_library_ask_search_returns_matches_with_titles(self, user, auth_headers):
        """検索結果に既存カードのタイトルを補って返す。"""
        question = _create_question(user, number=7, title='サンプルタイトル')
        fake = self._fake_ask(matches=[{'number': question.number, 'reason': '関連するため'}])

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', fake)
            response = client.post(
                '/library/ask/', json={'prompt': 'サンプルの問題ある？'}, headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert data['intent'] == 'search'
        assert data['matches'] == [
            {'number': 7, 'title': 'サンプルタイトル', 'reason': '関連するため'}
        ]

    def test_library_ask_generate_returns_drafts_without_saving(self, user, auth_headers):
        """生成された下書きは返すだけで保存しない。"""
        draft = {
            'title': '新しいお題',
            'tag_name': 'サンプルカテゴリ',
            'question_text': '新しい問題文',
            'hint_text': 'ヒント',
            'answer_text': '答え',
            'explanation_text': '解説',
            'links': [{'url': 'https://docs.example.com/x', 'reachable': True}],
        }
        fake = self._fake_ask(intent='generate', drafts=[draft])

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', fake)
            response = client.post(
                '/library/ask/', json={'prompt': '2問追加して'}, headers=auth_headers
            )

        assert response.status_code == 200
        data = response.json()
        assert data['intent'] == 'generate'
        assert data['drafts'][0]['title'] == '新しいお題'
        assert data['drafts'][0]['links'][0]['reachable'] is True
        assert not Question.objects.filter(owner=user).exists()

    def test_library_ask_blank_prompt_returns_400(self, user, auth_headers):
        """空の要望は 400。"""
        response = client.post('/library/ask/', json={'prompt': '   '}, headers=auth_headers)

        assert response.status_code == 400

    def test_library_ask_librarian_error_returns_502(self, user, auth_headers):
        """AI 失敗は 502。"""

        def _raise(user, prompt):
            raise LibrarianError('boom')

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', _raise)
            response = client.post(
                '/library/ask/', json={'prompt': '追加して'}, headers=auth_headers
            )

        assert response.status_code == 502

    def test_library_ask_without_auth_returns_401(self):
        """未認証は 401。"""
        response = client.post('/library/ask/', json={'prompt': 'x'})

        assert response.status_code == 401


@pytest.mark.django_db
class TestDrillApiDraftFromChat:
    def test_draft_from_chat_returns_drafts_without_saving(self, user, auth_headers):
        """会話からの下書きは返すだけで保存しない。"""
        question = _create_question(user, number=1)
        thread = ChatThread.objects.create(user=user, question=question)
        ChatMessage.objects.create(
            thread=thread, role=ChatMessage.ROLE_USER, content='別の論点はある？'
        )
        draft = {
            'title': '会話から生まれたお題',
            'tag_name': 'サンプルカテゴリ',
            'question_text': '新しい問題文',
            'hint_text': '',
            'answer_text': '答え',
            'explanation_text': '',
            'links': [],
        }

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                'drill.api.ask_librarian',
                lambda user, prompt, force_intent=None, feature=None: {
                    'intent': 'generate',
                    'message': '作りました',
                    'matches': [],
                    'drafts': [draft],
                },
            )
            response = client.post(
                f'/questions/{question.id}/draft-from-chat/',
                json={'instruction': '別の論点をカードにして'},
                headers=auth_headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data['intent'] == 'generate'
        assert data['drafts'][0]['title'] == '会話から生まれたお題'
        assert Question.objects.filter(owner=user).count() == 1  # 増えていない

    def test_draft_from_chat_passes_conversation_as_context(self, user, auth_headers):
        """会話の内容がプロンプトに含まれる。"""
        question = _create_question(user, number=1)
        thread = ChatThread.objects.create(user=user, question=question)
        ChatMessage.objects.create(
            thread=thread, role=ChatMessage.ROLE_ASSISTANT, content='別カードになり得ます'
        )
        captured = {}

        def _fake(user, prompt, force_intent=None, feature=None):
            captured['prompt'] = prompt
            captured['force_intent'] = force_intent
            captured['feature'] = feature
            return {'intent': 'generate', 'message': '', 'matches': [], 'drafts': []}

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', _fake)
            client.post(
                f'/questions/{question.id}/draft-from-chat/',
                json={'instruction': 'カードにして'},
                headers=auth_headers,
            )

        assert '別カードになり得ます' in captured['prompt']
        assert 'カードにして' in captured['prompt']
        assert captured['force_intent'] == 'generate'
        assert captured['feature'] == 'draft_from_chat'

    def test_draft_from_chat_librarian_error_returns_502(self, user, auth_headers):
        """AI 失敗は 502。"""
        question = _create_question(user, number=1)

        def _raise(user, prompt, force_intent=None, feature=None):
            raise LibrarianError('boom')

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', _raise)
            response = client.post(
                f'/questions/{question.id}/draft-from-chat/',
                json={'instruction': 'カードにして'},
                headers=auth_headers,
            )

        assert response.status_code == 502

    def test_draft_from_chat_other_users_question_returns_404(
        self, user, other_user, auth_headers
    ):
        """他ユーザーのカードからは作れない。"""
        question = _create_question(other_user, number=1)

        response = client.post(
            f'/questions/{question.id}/draft-from-chat/',
            json={'instruction': 'カードにして'},
            headers=auth_headers,
        )

        assert response.status_code == 404


@pytest.mark.django_db
class TestDrillApiCreateQuestion:
    def _payload(self, **overrides):
        payload = {
            'title': '新しいお題',
            'tag_name': 'サンプルカテゴリ',
            'question_text': '新しい問題文',
            'hint_text': 'ヒント',
            'answer_text': '答え',
            'explanation_text': '解説',
            'links': [{'url': 'https://docs.example.com/x', 'label': '', 'note': '注記'}],
        }
        payload.update(overrides)
        return payload

    def test_create_question_allocates_number_from_app_range(self, user, auth_headers):
        """アプリ内作成カードは APP_NUMBER_START から採番する。"""
        _create_question(user, number=51)

        response = client.post('/questions/', json=self._payload(), headers=auth_headers)

        assert response.status_code == 201
        data = response.json()
        assert data['number'] == Question.APP_NUMBER_START
        question = Question.objects.get(id=data['id'])
        assert question.source == Question.SOURCE_APP

    def test_create_question_increments_within_app_range(self, user, auth_headers):
        """2 枚目以降は app 帯の続き番号を使う。"""
        Question.objects.create(
            owner=user,
            number=Question.APP_NUMBER_START,
            source=Question.SOURCE_APP,
            question_text='既存',
            answer_text='既存',
        )

        response = client.post('/questions/', json=self._payload(), headers=auth_headers)

        assert response.json()['number'] == Question.APP_NUMBER_START + 1

    def test_create_question_creates_tag_and_links(self, user, auth_headers):
        """カテゴリタグと参照リンクを作成する。"""
        response = client.post('/questions/', json=self._payload(), headers=auth_headers)

        assert response.status_code == 201
        data = response.json()
        assert 'サンプルカテゴリ' in data['tags']
        assert data['links'][0]['url'] == 'https://docs.example.com/x'
        assert Tag.objects.filter(owner=user, name='サンプルカテゴリ').exists()

    def test_create_question_adds_app_tag_for_identification(self, user, auth_headers):
        """一覧で見分けられるよう「司書作成」タグを自動で付ける。"""
        response = client.post('/questions/', json=self._payload(), headers=auth_headers)

        assert Question.APP_TAG_NAME in response.json()['tags']

    def test_create_question_does_not_duplicate_app_tag(self, user, auth_headers):
        """カテゴリ名が司書作成タグと同じでもタグは重複しない。"""
        response = client.post(
            '/questions/', json=self._payload(tag_name=Question.APP_TAG_NAME), headers=auth_headers
        )

        assert response.json()['tags'] == [Question.APP_TAG_NAME]

    def test_create_question_reuses_existing_tag(self, user, auth_headers):
        """同名タグは作り直さない。"""
        Tag.objects.create(owner=user, name='サンプルカテゴリ')

        client.post('/questions/', json=self._payload(), headers=auth_headers)

        assert Tag.objects.filter(owner=user, name='サンプルカテゴリ').count() == 1

    def test_create_question_blank_question_text_returns_400(self, user, auth_headers):
        """問題文が空なら 400。"""
        response = client.post(
            '/questions/', json=self._payload(question_text='  '), headers=auth_headers
        )

        assert response.status_code == 400
        assert not Question.objects.exists()

    def test_create_question_blank_answer_text_returns_400(self, user, auth_headers):
        """答えが空なら 400。"""
        response = client.post(
            '/questions/', json=self._payload(answer_text=''), headers=auth_headers
        )

        assert response.status_code == 400
        assert not Question.objects.exists()

    def test_create_question_is_scoped_to_owner(self, user, other_user, auth_headers):
        """作成したカードは自分の所有になる。"""
        response = client.post('/questions/', json=self._payload(), headers=auth_headers)

        question = Question.objects.get(id=response.json()['id'])
        assert question.owner == user


@pytest.mark.django_db
class TestDrillApiRecentEncounters:
    def test_recent_encounters_returns_latest_row_per_question(self, user, auth_headers):
        """問題ごとに最新 1 行へ畳んで新しい順に返す。"""
        question_a = _create_question(user, number=1)
        question_b = _create_question(user, number=2)
        QuestionEncounter.objects.create(user=user, question=question_a)
        QuestionEncounter.objects.create(user=user, question=question_b)
        QuestionEncounter.objects.create(user=user, question=question_a)

        response = client.get('/encounters/', headers=auth_headers)

        assert response.status_code == 200
        numbers = [item['question_number'] for item in response.json()]
        assert numbers == [question_a.number, question_b.number]

    def test_recent_encounters_includes_questions_without_score(self, user, auth_headers):
        """○△× を押していないカードも含める（last_result は None）。"""
        question = _create_question(user, number=1)
        QuestionEncounter.objects.create(user=user, question=question)

        response = client.get('/encounters/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json()[0]['last_result'] is None

    def test_recent_encounters_reports_latest_self_grade(self, user, auth_headers):
        """自己評価済みなら直近の結果を返す。"""
        question = _create_question(user, number=1)
        QuestionEncounter.objects.create(user=user, question=question)
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_WRONG)
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_CORRECT)

        response = client.get('/encounters/', headers=auth_headers)

        assert response.json()[0]['last_result'] == ScoreRecord.RESULT_CORRECT

    def test_recent_encounters_excludes_other_users(self, user, other_user, auth_headers):
        """他ユーザーの出題記録は返さない。"""
        question = _create_question(other_user, number=1)
        QuestionEncounter.objects.create(user=other_user, question=question)

        response = client.get('/encounters/', headers=auth_headers)

        assert response.status_code == 200
        assert response.json() == []

    def test_recent_encounters_respects_limit(self, user, auth_headers):
        """limit で件数を絞れる。"""
        for number in range(1, 4):
            question = _create_question(user, number=number)
            QuestionEncounter.objects.create(user=user, question=question)

        response = client.get('/encounters/?limit=2', headers=auth_headers)

        assert response.status_code == 200
        assert len(response.json()) == 2


@pytest.mark.django_db
class TestDrillApiCredits:
    """AI を呼ぶ endpoint は、使えるクレジットが無ければ AI を呼ばずに 402 を返す。"""

    @pytest.fixture
    def user(self, settings):
        settings.BILLING_INITIAL_CREDITS = 0
        return User.objects.create_user(email='broke@example.com', password='password123')

    @staticmethod
    def _assert_402(response, reason):
        assert response.status_code == 402
        data = response.json()
        assert data['code'] == 'insufficient_credits'
        assert data['reason'] == reason
        assert data['balance'] == 0
        assert data['has_subscription'] is False

    @staticmethod
    def _must_not_call(*args, **kwargs):
        pytest.fail('AI must not be called')

    def test_chat_returns_402_before_streaming_and_saves_nothing(self, user, auth_headers):
        """相談チャットはストリームを開く前に 402 を返し、質問も保存しない。"""
        question = _create_question(user, number=1)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.stream_tutor_reply', self._must_not_call)
            response = client.post(
                f'/questions/{question.id}/chat/', json={'message': 'hi'}, headers=auth_headers
            )

        self._assert_402(response, 'chat')
        assert not ChatMessage.objects.exists()

    def test_grade_returns_402(self, user, auth_headers):
        """採点は 402 を返し、AnswerReview を作らない。"""
        question = _create_question(user, number=1)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.grade_answer', self._must_not_call)
            response = client.post(
                f'/questions/{question.id}/grade/',
                json={'answer_text': '回答'},
                headers=auth_headers,
            )

        self._assert_402(response, 'grade')
        assert not AnswerReview.objects.exists()

    def test_library_ask_returns_402(self, user, auth_headers):
        """ライブラリ司書は 402。"""
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', self._must_not_call)
            response = client.post('/library/ask/', json={'prompt': '探して'}, headers=auth_headers)

        self._assert_402(response, 'library_ask')

    def test_draft_from_chat_returns_402(self, user, auth_headers):
        """会話からのカード生成は 402。"""
        question = _create_question(user, number=1)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr('drill.api.ask_librarian', self._must_not_call)
            response = client.post(
                f'/questions/{question.id}/draft-from-chat/', json={}, headers=auth_headers
            )

        self._assert_402(response, 'draft_from_chat')

    def test_ai_is_called_when_purchased_credits_remain(self, user, auth_headers):
        """購入分が残っていれば通常どおり AI を呼ぶ。"""
        grant_admin_credits(user, amount=5, reference='seed')
        question = _create_question(user, number=1)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                'drill.api.grade_answer',
                lambda *args: {'verdict': 'correct', 'score': 90, 'feedback': 'ok'},
            )
            response = client.post(
                f'/questions/{question.id}/grade/',
                json={'answer_text': '回答'},
                headers=auth_headers,
            )

        assert response.status_code == 200
