"""AI 連携（drill/ai_service.py）を検証する。実 Anthropic API は必ず mock する。

対象は相談チャット（tutor）・回答採点（grader）・問題ライブラリ司書（librarian）。
"""

import io
import ipaddress
import socket
from unittest.mock import MagicMock, patch

import anthropic
import pytest
from django.contrib.auth import get_user_model

from billing.models import CreditBalance, CreditLedgerEntry
from drill.ai_service import (
    HISTORY_LIMIT,
    GradingError,
    LibrarianError,
    _build_client,
    _PinnedHTTPSConnection,
    ask_librarian,
    build_catalog_text,
    build_conversation_draft_prompt,
    build_grader_system_prompt,
    build_history_messages,
    build_librarian_system_prompt,
    build_tutor_system_prompt,
    check_link_reachable,
    grade_answer,
    parse_grade_response,
    parse_grade_tool_input,
    parse_librarian_tool_input,
    stream_tutor_reply,
)
from drill.models import ChatMessage, ChatThread, Question, QuestionLink, Tag

User = get_user_model()


@pytest.mark.django_db
class TestAiServiceBuildTutorSystemPrompt:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='user@example.com', password='password123')

    def test_build_tutor_system_prompt_fills_question_answer_explanation_and_references(
        self, user
    ):
        question = Question.objects.create(
            owner=user,
            number=1,
            question_text='サンプル問題文',
            hint_text='ヒント本文',
            answer_text='模範解答本文',
            explanation_text='解説本文',
        )
        QuestionLink.objects.create(question=question, url='https://docs.example.com/a', order=0)
        QuestionLink.objects.create(
            question=question, url='https://docs.example.com/b', note='補足', order=1
        )

        prompt = build_tutor_system_prompt(question)

        assert 'サンプル問題文' in prompt
        assert 'ヒント本文' in prompt
        assert '模範解答本文' in prompt
        assert '解説本文' in prompt
        assert '- https://docs.example.com/a' in prompt
        assert '- https://docs.example.com/b（補足）' in prompt

    def test_build_tutor_system_prompt_no_hint_shows_placeholder(self, user):
        question = Question.objects.create(
            owner=user,
            number=2,
            question_text='質問',
            hint_text='',
            answer_text='答え',
            explanation_text='解説',
        )

        prompt = build_tutor_system_prompt(question)

        assert '（ヒントなし）' in prompt

    def test_build_tutor_system_prompt_no_explanation_shows_placeholder(self, user):
        question = Question.objects.create(
            owner=user, number=3, question_text='質問', answer_text='答え', explanation_text=''
        )

        prompt = build_tutor_system_prompt(question)

        assert '（解説なし）' in prompt

    def test_build_tutor_system_prompt_no_references_shows_placeholder(self, user):
        question = Question.objects.create(
            owner=user, number=4, question_text='質問', answer_text='答え'
        )

        prompt = build_tutor_system_prompt(question)

        assert '（参照なし）' in prompt


@pytest.mark.django_db
class TestAiServiceBuildHistoryMessages:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='user@example.com', password='password123')

    @pytest.fixture
    def question(self, user):
        return Question.objects.create(
            owner=user, number=1, question_text='質問', answer_text='答え'
        )

    @pytest.fixture
    def thread(self, user, question):
        return ChatThread.objects.create(user=user, question=question)

    def test_build_history_messages_preserves_chronological_order(self, thread):
        ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_USER, content='最初の質問')
        ChatMessage.objects.create(
            thread=thread, role=ChatMessage.ROLE_ASSISTANT, content='最初の返信'
        )
        ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_USER, content='次の質問')

        messages = build_history_messages(thread)

        assert messages == [
            {'role': 'user', 'content': '最初の質問'},
            {'role': 'assistant', 'content': '最初の返信'},
            {'role': 'user', 'content': '次の質問'},
        ]

    def test_build_history_messages_limits_to_most_recent_n(self, thread):
        for i in range(HISTORY_LIMIT + 5):
            ChatMessage.objects.create(
                thread=thread, role=ChatMessage.ROLE_USER, content=f'メッセージ{i}'
            )

        messages = build_history_messages(thread)

        assert len(messages) == HISTORY_LIMIT
        assert messages[0]['content'] == 'メッセージ5'
        assert messages[-1]['content'] == f'メッセージ{HISTORY_LIMIT + 4}'

    def test_build_history_messages_empty_thread_returns_empty_list(self, thread):
        assert build_history_messages(thread) == []


@pytest.mark.django_db
class TestAiServiceStreamTutorReply:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='user@example.com', password='password123')

    @pytest.fixture
    def question(self, user):
        return Question.objects.create(
            owner=user, number=1, question_text='質問', answer_text='答え'
        )

    def test_stream_tutor_reply_yields_chunks_from_anthropic_text_stream(self, question, settings):
        """anthropic.Anthropic クライアント自体を mock し、ネットワークへは出ない。"""
        settings.ANTHROPIC_API_KEY = 'test-key'
        settings.ANTHROPIC_WORKSPACE_ID = ''

        mock_stream_cm = MagicMock()
        mock_stream_cm.__enter__.return_value.text_stream = iter(['こん', 'にちは'])
        mock_stream_cm.__exit__.return_value = False

        with patch('drill.ai_service.anthropic.Anthropic') as mock_anthropic_cls:
            mock_client = MagicMock()
            mock_client.messages.stream.return_value = mock_stream_cm
            mock_anthropic_cls.return_value = mock_client

            chunks = list(stream_tutor_reply(question, [{'role': 'user', 'content': 'hi'}]))

        assert chunks == ['こん', 'にちは']
        mock_anthropic_cls.assert_called_once_with(api_key='test-key')

    def test_stream_tutor_reply_sets_workspace_header_when_configured(self, question, settings):
        settings.ANTHROPIC_API_KEY = 'test-key'
        settings.ANTHROPIC_WORKSPACE_ID = 'ws_123'

        mock_stream_cm = MagicMock()
        mock_stream_cm.__enter__.return_value.text_stream = iter([])
        mock_stream_cm.__exit__.return_value = False

        with patch('drill.ai_service.anthropic.Anthropic') as mock_anthropic_cls:
            mock_client = MagicMock()
            mock_client.messages.stream.return_value = mock_stream_cm
            mock_anthropic_cls.return_value = mock_client

            list(stream_tutor_reply(question, []))

        mock_anthropic_cls.assert_called_once_with(
            api_key='test-key', default_headers={'anthropic-workspace-id': 'ws_123'}
        )


class TestAiServiceBuildClient:
    def test_build_client_omits_workspace_header_when_not_configured(self, settings):
        """workspace id 未設定なら default_headers を付けない。"""
        settings.ANTHROPIC_API_KEY = 'test-key'
        settings.ANTHROPIC_WORKSPACE_ID = ''

        with patch('drill.ai_service.anthropic.Anthropic') as mock_anthropic_cls:
            _build_client()

        mock_anthropic_cls.assert_called_once_with(api_key='test-key')

    def test_build_client_sets_workspace_header_when_configured(self, settings):
        """identity-linked key 用に anthropic-workspace-id を付ける。"""
        settings.ANTHROPIC_API_KEY = 'test-key'
        settings.ANTHROPIC_WORKSPACE_ID = 'ws_abc'

        with patch('drill.ai_service.anthropic.Anthropic') as mock_anthropic_cls:
            _build_client()

        mock_anthropic_cls.assert_called_once_with(
            api_key='test-key', default_headers={'anthropic-workspace-id': 'ws_abc'}
        )


@pytest.mark.django_db
class TestAiServiceBuildGraderSystemPrompt:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='grader@example.com', password='password123')

    def test_build_grader_system_prompt_fills_question_answer_and_explanation(self, user):
        """採点プロンプトへ問題・模範解答・解説が埋め込まれる。"""
        question = Question.objects.create(
            owner=user,
            number=1,
            question_text='採点対象の問題文',
            answer_text='採点用の模範解答',
            explanation_text='採点用の解説',
        )

        prompt = build_grader_system_prompt(question)

        assert '採点対象の問題文' in prompt
        assert '採点用の模範解答' in prompt
        assert '採点用の解説' in prompt

    def test_build_grader_system_prompt_uses_placeholder_when_explanation_is_empty(self, user):
        """解説が空のカードでは（解説なし）を埋める。"""
        question = Question.objects.create(
            owner=user,
            number=2,
            question_text='解説なしの問題文',
            answer_text='模範解答',
            explanation_text='',
        )

        assert '（解説なし）' in build_grader_system_prompt(question)


class TestAiServiceParseGradeResponse:
    def test_parse_grade_response_reads_plain_json(self):
        """素の JSON をそのまま解釈する。"""
        text = '{"verdict": "correct", "score": 90, "feedback": "よくできています"}'

        result = parse_grade_response(text)

        assert result == {'verdict': 'correct', 'score': 90, 'feedback': 'よくできています'}

    def test_parse_grade_response_extracts_json_from_code_fence_and_prose(self):
        """コードフェンスや前置きが付いても JSON 部分を抽出する。"""
        text = (
            '採点結果は次のとおりです。\n'
            '```json\n'
            '{"verdict": "partial", "score": 55, "feedback": "惜しい"}\n'
            '```\n'
        )

        result = parse_grade_response(text)

        assert result['verdict'] == 'partial'
        assert result['score'] == 55

    def test_parse_grade_response_strips_feedback_whitespace(self):
        """講評の前後空白を除去する。"""
        text = '{"verdict": "wrong", "score": 10, "feedback": "  要復習  "}'

        assert parse_grade_response(text)['feedback'] == '要復習'

    def test_parse_grade_response_defaults_feedback_to_empty_string(self):
        """feedback 欠落時は空文字を返す。"""
        text = '{"verdict": "correct", "score": 85}'

        assert parse_grade_response(text)['feedback'] == ''

    def test_parse_grade_response_without_json_raises_grading_error(self):
        """JSON が見つからなければ GradingError。"""
        with pytest.raises(GradingError):
            parse_grade_response('採点できませんでした')

    def test_parse_grade_response_with_broken_json_raises_grading_error(self):
        """壊れた JSON は GradingError。"""
        with pytest.raises(GradingError):
            parse_grade_response('{"verdict": "correct", "score": }')

    def test_parse_grade_response_with_unknown_verdict_raises_grading_error(self):
        """未知の verdict は GradingError。"""
        with pytest.raises(GradingError):
            parse_grade_response('{"verdict": "excellent", "score": 90, "feedback": "x"}')

    def test_parse_grade_response_with_out_of_range_score_falls_back_to_none(self):
        """0-100 の範囲外スコアは None に落とす。"""
        text = '{"verdict": "correct", "score": 120, "feedback": "x"}'

        assert parse_grade_response(text)['score'] is None

    def test_parse_grade_response_with_non_integer_score_falls_back_to_none(self):
        """整数でないスコアは None に落とす。"""
        text = '{"verdict": "correct", "score": "90", "feedback": "x"}'

        assert parse_grade_response(text)['score'] is None


class TestAiServiceParseGradeToolInput:
    def test_parse_grade_tool_input_preserves_quotes_in_feedback(self):
        """講評内のコード引用符を通常の文字として保持する。"""
        data = {
            'verdict': 'partial',
            'score': 45,
            'feedback': 'withWatermark("event_time", "1 hour") を使います。',
        }

        assert parse_grade_tool_input(data) == data

    @pytest.mark.parametrize(
        'data',
        [
            None,
            {'verdict': 'excellent', 'score': 90, 'feedback': 'x'},
            {'verdict': 'correct', 'score': True, 'feedback': 'x'},
            {'verdict': 'correct', 'score': 101, 'feedback': 'x'},
            {'verdict': 'correct', 'score': 90, 'feedback': None},
        ],
    )
    def test_parse_grade_tool_input_rejects_invalid_data(self, data):
        """schema 外の採点引数は GradingError にする。"""
        with pytest.raises(GradingError):
            parse_grade_tool_input(data)

@pytest.mark.django_db
class TestAiServiceGradeAnswer:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='grade@example.com', password='password123')

    @pytest.fixture
    def question(self, user):
        return Question.objects.create(
            owner=user, number=1, question_text='問題文', answer_text='模範解答'
        )

    def _text_response(self, text):
        block = MagicMock()
        block.type = 'text'
        block.text = text
        response = MagicMock()
        response.content = [block]
        return response

    def _tool_response(self, data):
        block = MagicMock()
        block.type = 'tool_use'
        block.name = 'record_grade'
        block.input = data
        response = MagicMock()
        response.content = [block]
        return response

    def test_grade_answer_returns_parsed_verdict_score_and_feedback(self, question):
        """採点結果を dict で返し、学習者の回答を API へ渡す。"""
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = self._tool_response(
                {'verdict': 'partial', 'score': 60, 'feedback': '方向性は正しい'}
            )
            mock_build_client.return_value = mock_client

            result = grade_answer(question, '学習者の回答')

        assert result == {'verdict': 'partial', 'score': 60, 'feedback': '方向性は正しい'}
        sent_messages = mock_client.messages.create.call_args.kwargs['messages']
        assert '学習者の回答' in sent_messages[0]['content']
        call_kwargs = mock_client.messages.create.call_args.kwargs
        assert call_kwargs['tool_choice'] == {'type': 'tool', 'name': 'record_grade'}
        assert call_kwargs['tools'][0]['name'] == 'record_grade'

    def test_grade_answer_selects_named_grade_tool_block(self, question):
        """他の content block があっても指定した採点 tool を選ぶ。"""
        other_block = MagicMock()
        other_block.type = 'text'
        grade_block = MagicMock()
        grade_block.type = 'tool_use'
        grade_block.name = 'record_grade'
        grade_block.input = {'verdict': 'correct', 'score': 95, 'feedback': '正解'}
        response = MagicMock()
        response.content = [other_block, grade_block]

        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = response
            mock_build_client.return_value = mock_client

            result = grade_answer(question, '回答')

        assert result['verdict'] == 'correct'

    def test_grade_answer_wraps_anthropic_error_in_grading_error(self, question):
        """Anthropic API エラーは GradingError に集約する。"""
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.side_effect = anthropic.AnthropicError('boom')
            mock_build_client.return_value = mock_client

            with pytest.raises(GradingError):
                grade_answer(question, '回答')

    def test_grade_answer_without_grade_tool_raises_grading_error(self, question):
        """採点 tool use がない応答は GradingError になる。"""
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = self._text_response('採点不能')
            mock_build_client.return_value = mock_client

            with pytest.raises(GradingError):
                grade_answer(question, '回答')


@pytest.mark.django_db
class TestAiServiceBuildCatalogText:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='catalog@example.com', password='password123')

    def test_build_catalog_text_lists_number_tag_title_and_summary(self, user):
        """重複判定用に番号・タグ・タイトル・問題文の要約を並べる。"""
        tag = Tag.objects.create(owner=user, name='サンプルカテゴリ')
        question = Question.objects.create(
            owner=user,
            number=3,
            title='サンプルタイトル',
            question_text='サンプルの問題文です',
            answer_text='答え',
        )
        question.tags.set([tag])

        catalog = build_catalog_text(user)

        assert '#3' in catalog
        assert 'サンプルカテゴリ' in catalog
        assert 'サンプルタイトル' in catalog
        assert 'サンプルの問題文です' in catalog

    def test_build_catalog_text_excludes_other_users_cards(self, user):
        """他ユーザーのカードは載せない。"""
        other = User.objects.create_user(email='other@example.com', password='password123')
        Question.objects.create(
            owner=other, number=1, title='他人のカード', question_text='x', answer_text='y'
        )

        assert '他人のカード' not in build_catalog_text(user)

    def test_build_catalog_text_without_cards_returns_placeholder(self, user):
        """カードが無ければその旨を返す。"""
        assert build_catalog_text(user) == '（まだカードがありません）'

    def test_build_librarian_system_prompt_embeds_catalog(self, user):
        """司書プロンプトへ一覧が埋め込まれる。"""
        Question.objects.create(
            owner=user, number=1, title='埋め込み確認', question_text='x', answer_text='y'
        )

        assert '埋め込み確認' in build_librarian_system_prompt(user)


#: テストで「公開アドレス」として使う実在のグローバル IP（通信はすべて偽装する）
PUBLIC_IP = '93.184.216.34'


class _FakeSocket:
    """``socket.create_connection`` の代わりに返す、用意した応答を読ませるだけのソケット。"""

    def __init__(self, raw: bytes):
        self._raw = raw
        self.sent = b''

    def sendall(self, data):
        self.sent += data

    def makefile(self, *args, **kwargs):
        return io.BytesIO(self._raw)

    def setsockopt(self, *args):
        pass

    def settimeout(self, *args):
        pass

    def close(self):
        pass


def _http_response(status: int, reason: str, headers: dict | None = None) -> bytes:
    lines = [f'HTTP/1.1 {status} {reason}', 'Content-Length: 0', 'Connection: close']
    lines += [f'{name}: {value}' for name, value in (headers or {}).items()]
    return ('\r\n'.join(lines) + '\r\n\r\n').encode()


class _FakeNetwork:
    """名前解決と TCP 接続を偽装し、どこへ接続しようとしたかを記録する。"""

    def __init__(self, dns: dict[str, list[str]], responses):
        self.dns = dns
        self.responses = list(responses)
        self.connections: list[tuple] = []
        self.sockets: list[_FakeSocket] = []

    def getaddrinfo(self, host, port, *args, **kwargs):
        try:
            addresses = [str(ipaddress.ip_address(host))]
        except ValueError:
            if host not in self.dns:
                raise socket.gaierror(f'unknown host: {host}') from None
            addresses = self.dns[host]
        result = []
        for address in addresses:
            if ':' in address:
                result.append((socket.AF_INET6, socket.SOCK_STREAM, 6, '', (address, port, 0, 0)))
            else:
                result.append((socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port)))
        return result

    def create_connection(self, address, *args, **kwargs):
        self.connections.append(address)
        fake = _FakeSocket(self.responses.pop(0))
        self.sockets.append(fake)
        return fake


@pytest.fixture
def fake_network(monkeypatch):
    """実ネットワークへ出ないよう、名前解決と接続を差し替える。"""

    def install(dns=None, responses=()):
        network = _FakeNetwork(dns or {}, responses)
        monkeypatch.setattr(socket, 'getaddrinfo', network.getaddrinfo)
        monkeypatch.setattr(socket, 'create_connection', network.create_connection)
        return network

    return install


class TestAiServiceCheckLinkReachable:
    def test_check_link_reachable_true_for_public_url(self, fake_network):
        """公開アドレスへ解決される URL は、解決済みの IP へ接続して 2xx なら到達可能とする。"""
        network = fake_network(
            dns={'docs.example.com': [PUBLIC_IP]}, responses=[_http_response(200, 'OK')]
        )

        assert check_link_reachable('http://docs.example.com/a?b=1') is True
        assert network.connections == [(PUBLIC_IP, 80)]
        assert b'HEAD /a?b=1 HTTP/1.1' in network.sockets[0].sent
        assert b'Host: docs.example.com' in network.sockets[0].sent

    def test_check_link_reachable_false_on_network_error(self, monkeypatch, fake_network):
        """通信できなければ False（誤って有効と示さない）。"""
        fake_network(dns={'docs.example.com': [PUBLIC_IP]})
        monkeypatch.setattr(socket, 'create_connection', MagicMock(side_effect=OSError('boom')))

        assert check_link_reachable('http://docs.example.com/a') is False

    def test_check_link_reachable_false_when_name_does_not_resolve(self, fake_network):
        """名前解決できない URL は False。"""
        network = fake_network()

        assert check_link_reachable('http://missing.example.com/') is False
        assert network.connections == []

    def test_check_link_reachable_retries_with_get_when_head_rejected(self, fake_network):
        """HEAD を拒否するサイトは GET で再確認する。"""
        network = fake_network(
            dns={'docs.example.com': [PUBLIC_IP]},
            responses=[_http_response(405, 'Method Not Allowed'), _http_response(200, 'OK')],
        )

        assert check_link_reachable('http://docs.example.com/a') is True
        assert network.sockets[1].sent.startswith(b'GET /a HTTP/1.1')

    @pytest.mark.parametrize(
        'url',
        [
            'http://127.0.0.1/',
            'http://10.0.0.5/',
            'http://172.16.0.1/',
            'http://192.168.1.1/',
            'http://169.254.169.254/latest/meta-data/',
            'http://0.0.0.0/',
            'http://100.64.0.1/',
            'http://224.0.0.1/',
            'http://[::1]/',
            'http://[fe80::1]/',
            'http://[::ffff:127.0.0.1]/',
            'http://2130706433/',
        ],
    )
    def test_check_link_reachable_never_connects_to_non_public_ip(self, fake_network, url):
        """ループバック・プライベート・リンクローカル等の非公開アドレスへは接続しない。"""
        network = fake_network(responses=[_http_response(200, 'OK')])

        assert check_link_reachable(url) is False
        assert network.connections == []

    def test_check_link_reachable_never_connects_to_localhost_name(self, fake_network):
        """localhost のようにループバックへ解決される名前へは接続しない。"""
        network = fake_network(
            dns={'localhost': ['127.0.0.1', '::1']}, responses=[_http_response(200, 'OK')]
        )

        assert check_link_reachable('http://localhost:8000/') is False
        assert network.connections == []

    def test_check_link_reachable_never_connects_to_name_resolving_to_private_ip(
        self, fake_network
    ):
        """プライベート IP へ解決される名前（コンテナ内部のホスト名など）へは接続しない。"""
        network = fake_network(
            dns={'backend': ['172.18.0.3'], 'intranet.example.com': ['192.168.10.20']},
            responses=[_http_response(200, 'OK'), _http_response(200, 'OK')],
        )

        assert check_link_reachable('http://backend:8000/api/') is False
        assert check_link_reachable('https://intranet.example.com/') is False
        assert network.connections == []

    def test_check_link_reachable_rejects_when_any_resolved_address_is_private(self, fake_network):
        """解決結果のどれか 1 つでも非公開アドレスなら接続しない。"""
        network = fake_network(
            dns={'mixed.example.com': [PUBLIC_IP, '10.1.2.3']},
            responses=[_http_response(200, 'OK')],
        )

        assert check_link_reachable('http://mixed.example.com/') is False
        assert network.connections == []

    def test_check_link_reachable_does_not_follow_redirect_to_private_ip(self, fake_network):
        """公開 URL からプライベート IP へのリダイレクトは追わず、False にする。"""
        network = fake_network(
            dns={'docs.example.com': [PUBLIC_IP]},
            responses=[
                _http_response(302, 'Found', {'Location': 'http://10.0.0.1/admin'}),
                _http_response(200, 'OK'),
            ],
        )

        assert check_link_reachable('http://docs.example.com/a') is False
        assert network.connections == [(PUBLIC_IP, 80)]

    def test_check_link_reachable_follows_redirect_to_public_url(self, fake_network):
        """公開アドレス同士のリダイレクトは検証しながら追う（相対 Location も解決する）。"""
        network = fake_network(
            dns={'docs.example.com': [PUBLIC_IP]},
            responses=[
                _http_response(301, 'Moved Permanently', {'Location': '/b'}),
                _http_response(200, 'OK'),
            ],
        )

        assert check_link_reachable('http://docs.example.com/a') is True
        assert network.sockets[1].sent.startswith(b'HEAD /b HTTP/1.1')

    def test_check_link_reachable_false_after_too_many_redirects(self, fake_network):
        """リダイレクトが上限を超えたら False。"""
        network = fake_network(
            dns={'docs.example.com': [PUBLIC_IP]},
            responses=[
                _http_response(302, 'Found', {'Location': f'/hop{index}'}) for index in range(10)
            ],
        )

        assert check_link_reachable('http://docs.example.com/a') is False
        assert len(network.connections) == 4

    @pytest.mark.parametrize(
        'url',
        [
            'ftp://docs.example.com/a',
            'file:///etc/passwd',
            'gopher://docs.example.com/',
            'http:///a',
        ],
    )
    def test_check_link_reachable_rejects_non_http_scheme(self, fake_network, url):
        """http / https 以外のスキームやホスト名の無い URL へは接続しない。"""
        network = fake_network(
            dns={'docs.example.com': [PUBLIC_IP]}, responses=[_http_response(200, 'OK')]
        )

        assert check_link_reachable(url) is False
        assert network.connections == []


class TestAiServicePinnedHTTPSConnectionConnect:
    def test_connect_uses_validated_ip_and_verifies_certificate_by_hostname(self, monkeypatch):
        """HTTPS は検証済み IP へ接続し、TLS の SNI / 証明書検証はホスト名で行う。"""
        raw_socket = object()
        create_connection = MagicMock(return_value=raw_socket)
        monkeypatch.setattr(socket, 'create_connection', create_connection)
        connection = _PinnedHTTPSConnection('docs.example.com', PUBLIC_IP, 443, timeout=2)
        connection._context = MagicMock()

        connection.connect()

        create_connection.assert_called_once_with((PUBLIC_IP, 443), 2)
        connection._context.wrap_socket.assert_called_once_with(
            raw_socket, server_hostname='docs.example.com'
        )


class TestAiServiceParseLibrarianToolInput:
    def test_parse_librarian_tool_input_keeps_known_numbers_only(self):
        """存在しない問題番号は捨てる（番号の捏造対策）。"""
        data = {
            'intent': 'search',
            'message': 'あります',
            'matches': [
                {'number': 1, 'reason': '該当'},
                {'number': 999, 'reason': '存在しない'},
            ],
        }

        result = parse_librarian_tool_input(data, {1})

        assert [m['number'] for m in result['matches']] == [1]

    def test_parse_librarian_tool_input_drops_drafts_without_question_or_answer(self):
        """問題文か答えが欠けた下書きは捨てる。"""
        data = {
            'intent': 'generate',
            'message': '作りました',
            'drafts': [
                {'question_text': '問題', 'answer_text': ''},
                {'question_text': '', 'answer_text': '答え'},
                {'title': 'OK', 'question_text': '問題', 'answer_text': '答え'},
            ],
        }

        result = parse_librarian_tool_input(data, set())

        assert len(result['drafts']) == 1
        assert result['drafts'][0]['title'] == 'OK'

    def test_parse_librarian_tool_input_keeps_only_http_links(self):
        """http(s) 以外の links は捨てる。"""
        data = {
            'intent': 'generate',
            'message': '',
            'drafts': [
                {
                    'question_text': '問題',
                    'answer_text': '答え',
                    'links': ['https://docs.example.com/a', 'not-a-url', ''],
                }
            ],
        }

        result = parse_librarian_tool_input(data, set())

        assert result['drafts'][0]['links'] == ['https://docs.example.com/a']

    def test_parse_librarian_tool_input_with_invalid_intent_raises(self):
        """未知の intent は LibrarianError。"""
        with pytest.raises(LibrarianError):
            parse_librarian_tool_input({'intent': 'delete', 'message': 'x'}, set())

    def test_parse_librarian_tool_input_with_non_dict_raises(self):
        """dict でなければ LibrarianError。"""
        with pytest.raises(LibrarianError):
            parse_librarian_tool_input('文字列', set())

    def test_parse_librarian_tool_input_with_non_string_message_raises(self):
        """message が文字列でなければ LibrarianError。"""
        with pytest.raises(LibrarianError):
            parse_librarian_tool_input({'intent': 'search', 'message': 123}, set())


@pytest.mark.django_db
class TestAiServiceAskLibrarian:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='ask@example.com', password='password123')

    def _tool_response(self, payload):
        block = MagicMock()
        block.type = 'tool_use'
        block.name = 'answer_library_request'
        block.input = payload
        response = MagicMock()
        response.content = [block]
        return response

    def test_ask_librarian_returns_matches_for_search(self, user):
        """検索意図では既存番号の matches を返す。"""
        Question.objects.create(
            owner=user, number=5, title='既存', question_text='x', answer_text='y'
        )
        payload = {
            'intent': 'search',
            'message': 'あります',
            'matches': [{'number': 5, 'reason': '該当'}],
        }

        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = self._tool_response(payload)
            mock_build_client.return_value = mock_client

            result = ask_librarian(user, '既存の問題ある？')

        assert result['intent'] == 'search'
        assert result['matches'][0]['number'] == 5

    def test_ask_librarian_marks_link_reachability_on_drafts(self, user):
        """生成された参照 URL に到達確認の結果を付ける。"""
        payload = {
            'intent': 'generate',
            'message': '作りました',
            'drafts': [
                {
                    'title': '新カード',
                    'question_text': '問題',
                    'answer_text': '答え',
                    'links': ['https://docs.example.com/a'],
                }
            ],
        }

        with (
            patch('drill.ai_service._build_client') as mock_build_client,
            patch('drill.ai_service.check_link_reachable', return_value=False) as mock_check,
        ):
            mock_client = MagicMock()
            mock_client.messages.create.return_value = self._tool_response(payload)
            mock_build_client.return_value = mock_client

            result = ask_librarian(user, '1問追加して')

        assert result['drafts'][0]['links'] == [
            {'url': 'https://docs.example.com/a', 'reachable': False}
        ]
        mock_check.assert_called_once_with('https://docs.example.com/a')

    def test_ask_librarian_force_intent_is_added_to_system_prompt(self, user):
        """force_intent を渡すと system プロンプトで intent を固定する。"""
        payload = {'intent': 'generate', 'message': '', 'drafts': []}

        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = self._tool_response(payload)
            mock_build_client.return_value = mock_client

            ask_librarian(user, 'カードにして', force_intent='generate')

        system = mock_client.messages.create.call_args.kwargs['system']
        assert 'generate' in system

    def test_ask_librarian_without_tool_use_raises(self, user):
        """tool use が無い応答は LibrarianError。"""
        response = MagicMock()
        response.content = []

        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = response
            mock_build_client.return_value = mock_client

            with pytest.raises(LibrarianError):
                ask_librarian(user, 'x')

    def test_ask_librarian_wraps_anthropic_error(self, user):
        """Anthropic API エラーは LibrarianError に集約する。"""
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_client = MagicMock()
            mock_client.messages.create.side_effect = anthropic.AnthropicError('boom')
            mock_build_client.return_value = mock_client

            with pytest.raises(LibrarianError):
                ask_librarian(user, 'x')


@pytest.mark.django_db
class TestAiServiceBuildConversationDraftPrompt:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='conv@example.com', password='password123')

    def test_build_conversation_draft_prompt_includes_card_and_transcript(self, user):
        """相談元カードと会話・依頼文をプロンプトへ入れる。"""
        question = Question.objects.create(
            owner=user, number=7, question_text='元の問題', answer_text='元の答え'
        )
        thread = ChatThread.objects.create(user=user, question=question)
        ChatMessage.objects.create(
            thread=thread, role=ChatMessage.ROLE_USER, content='学習者の発言'
        )
        ChatMessage.objects.create(
            thread=thread, role=ChatMessage.ROLE_ASSISTANT, content='AI の発言'
        )

        prompt = build_conversation_draft_prompt(question, thread, '別の論点をカードにして')

        assert '元の問題' in prompt
        assert '学習者の発言' in prompt
        assert 'AI の発言' in prompt
        assert '別の論点をカードにして' in prompt

    def test_build_conversation_draft_prompt_without_messages(self, user):
        """会話が無くても壊れない。"""
        question = Question.objects.create(
            owner=user, number=8, question_text='問題', answer_text='答え'
        )
        thread = ChatThread.objects.create(user=user, question=question)

        assert '（会話なし）' in build_conversation_draft_prompt(question, thread, '作って')


@pytest.mark.django_db
class TestAiServiceChargesCredits:
    """AI を呼んだ関数が、応答の usage からクレジットを消費することを確認する。"""

    @pytest.fixture
    def user(self, settings):
        settings.BILLING_INITIAL_CREDITS = 100
        settings.BILLING_AI_INPUT_CREDITS_PER_1K = 1
        settings.BILLING_AI_OUTPUT_CREDITS_PER_1K = 5
        return User.objects.create_user(email='charged@example.com', password='password123')

    @pytest.fixture
    def question(self, user):
        return Question.objects.create(
            owner=user, number=1, question_text='質問', answer_text='答え'
        )

    @staticmethod
    def _usage_response(message_id, content=None):
        response = MagicMock()
        response.id = message_id
        response.model = 'test-model'
        response.usage = MagicMock(
            input_tokens=1200,
            output_tokens=300,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
        )
        response.content = content or []
        return response

    @staticmethod
    def _consumption(user):
        return CreditLedgerEntry.objects.get(user=user, kind=CreditLedgerEntry.KIND_CONSUMPTION)

    def test_grade_answer_charges_question_owner(self, user, question):
        """採点は応答の usage（入力 2 単位 + 出力 1 単位 = 7）を持ち主に課金する。"""
        block = MagicMock()
        block.type = 'tool_use'
        block.name = 'record_grade'
        block.input = {'verdict': 'correct', 'score': 90, 'feedback': 'よい'}
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_build_client.return_value.messages.create.return_value = self._usage_response(
                'msg_grade', [block]
            )
            grade_answer(question, '回答')

        entry = self._consumption(user)
        assert entry.amount == -7
        assert entry.source_id == 'msg_grade'
        assert entry.source_snapshot['feature'] == 'grade'

    def test_grade_answer_charges_even_when_response_cannot_be_parsed(self, user, question):
        """応答の解釈に失敗しても、使ったトークン分は課金する。"""
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_build_client.return_value.messages.create.return_value = self._usage_response(
                'msg_broken', []
            )
            with pytest.raises(GradingError):
                grade_answer(question, '回答')

        assert self._consumption(user).source_id == 'msg_broken'

    def test_ask_librarian_charges_with_given_feature(self, user):
        """司書は呼び出し側が渡した機能名で記録する。"""
        block = MagicMock()
        block.type = 'tool_use'
        block.name = 'answer_library_request'
        block.input = {'intent': 'search', 'message': 'ok', 'matches': [], 'drafts': []}
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_build_client.return_value.messages.create.return_value = self._usage_response(
                'msg_lib', [block]
            )
            ask_librarian(user, '探して', feature='draft_from_chat')

        assert self._consumption(user).source_snapshot['feature'] == 'draft_from_chat'

    def test_stream_tutor_reply_charges_after_stream_completes(self, user, question):
        """チャットはストリームを読み切った後、最終メッセージの usage で課金する。"""
        stream = MagicMock()
        stream.text_stream = iter(['こん', 'にちは'])
        stream.get_final_message.return_value = self._usage_response('msg_chat')
        stream_cm = MagicMock()
        stream_cm.__enter__.return_value = stream
        stream_cm.__exit__.return_value = False
        with patch('drill.ai_service._build_client') as mock_build_client:
            mock_build_client.return_value.messages.stream.return_value = stream_cm
            chunks = list(stream_tutor_reply(question, [{'role': 'user', 'content': 'hi'}]))

        assert chunks == ['こん', 'にちは']
        entry = self._consumption(user)
        assert entry.source_snapshot['feature'] == 'chat'
        assert CreditBalance.objects.get(user=user).purchased_balance == 100 - 7
