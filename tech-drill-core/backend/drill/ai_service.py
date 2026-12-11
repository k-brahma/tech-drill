"""Anthropic API との連携（相談チャットのストリーミングと回答の採点）。

参考プロジェクトの ``AnthropicService``（一括応答）を下敷きに、SSE 配信向けの
ストリーミング版として実装したもの。モデルは ``settings.ANTHROPIC_MODEL``。

AI を呼んだ関数は、応答を受け取った直後に ``billing.services.charge_anthropic_usage`` で
トークン数に応じたクレジットを消費する（応答の解釈に失敗しても、使ったトークンは課金する）。
呼び出し前の残高確認は API 層（``drill.api``）で行う。
"""

import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
from urllib.parse import urljoin, urlsplit

import anthropic
from django.conf import settings

from billing.services import charge_anthropic_usage
from core.ai_prompts import load_prompt_template

from .models import ChatMessage, ChatThread, Question, ScoreRecord

logger = logging.getLogger(__name__)

MAX_TOKENS = 4096
#: 採点結果（JSON + 短い講評）用の上限
GRADE_MAX_TOKENS = 1024
#: システムプロンプトに含める会話履歴の上限（直近 N 件）
HISTORY_LIMIT = 30

VERDICT_VALUES = {choice for choice, _ in ScoreRecord.RESULT_CHOICES}

GRADE_TOOL_NAME = 'record_grade'
GRADE_TOOL = {
    'name': GRADE_TOOL_NAME,
    'description': 'Record the grading result for the learner answer.',
    'input_schema': {
        'type': 'object',
        'properties': {
            'verdict': {'type': 'string', 'enum': sorted(VERDICT_VALUES)},
            'score': {'type': 'integer', 'minimum': 0, 'maximum': 100},
            'feedback': {'type': 'string'},
        },
        'required': ['verdict', 'score', 'feedback'],
        'additionalProperties': False,
    },
}


LIBRARIAN_MAX_TOKENS = 8192
#: 司書へ渡す既存カード一覧の上限（重複判定に使う。多すぎるとプロンプトが膨らむ）
CATALOG_LIMIT = 400
#: 生成カードの参照 URL 到達確認のタイムアウト（秒）
LINK_CHECK_TIMEOUT = 6
#: 到達確認で追うリダイレクトの上限（各ホップで接続先を検証し直す）
LINK_CHECK_MAX_REDIRECTS = 3
LINK_CHECK_REDIRECT_STATUSES = {301, 302, 303, 307, 308}

LIBRARIAN_TOOL_NAME = 'answer_library_request'
LIBRARIAN_TOOL = {
    'name': LIBRARIAN_TOOL_NAME,
    'description': 'Answer the learner request about the question library.',
    'input_schema': {
        'type': 'object',
        'properties': {
            'intent': {'type': 'string', 'enum': ['search', 'generate']},
            'message': {'type': 'string'},
            'matches': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {
                        'number': {'type': 'integer'},
                        'reason': {'type': 'string'},
                    },
                    'required': ['number', 'reason'],
                    'additionalProperties': False,
                },
            },
            'drafts': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {
                        'title': {'type': 'string'},
                        'tag_name': {'type': 'string'},
                        'question_text': {'type': 'string'},
                        'hint_text': {'type': 'string'},
                        'answer_text': {'type': 'string'},
                        'explanation_text': {'type': 'string'},
                        'links': {'type': 'array', 'items': {'type': 'string'}},
                    },
                    'required': [
                        'title',
                        'tag_name',
                        'question_text',
                        'hint_text',
                        'answer_text',
                        'explanation_text',
                    ],
                    'additionalProperties': False,
                },
            },
        },
        'required': ['intent', 'message'],
        'additionalProperties': False,
    },
}


class GradingError(Exception):
    """AI 採点の応答が取得・解釈できなかったときに送出する。API 層で 502 に変換する。"""


class LibrarianError(Exception):
    """AI 司書の応答が取得・解釈できなかったときに送出する。API 層で 502 に変換する。"""


def build_tutor_system_prompt(question: Question) -> str:
    """カードの内容を埋め込んだ家庭教師システムプロンプトを組み立てる。"""
    references = '\n'.join(
        f'- {link.url}' + (f'（{link.note}）' if link.note else '')
        for link in question.links.all()
    )
    template = load_prompt_template('drill/tutor_system.txt')
    return template.format(
        question=question.question_text,
        hint=question.hint_text or '（ヒントなし）',
        answer=question.answer_text,
        explanation=question.explanation_text or '（解説なし）',
        references=references or '（参照なし）',
    )


def build_history_messages(thread: ChatThread) -> list[dict]:
    """スレッドの会話履歴を Anthropic API の messages 形式へ変換する。"""
    messages = list(thread.messages.order_by('-created_at')[:HISTORY_LIMIT])
    messages.reverse()
    return [{'role': m.role, 'content': m.content} for m in messages]


def _build_client() -> anthropic.Anthropic:
    client_kwargs = {'api_key': settings.ANTHROPIC_API_KEY}
    if settings.ANTHROPIC_WORKSPACE_ID:
        # identity-linked API key はリクエスト先 workspace の明示が必須
        client_kwargs['default_headers'] = {
            'anthropic-workspace-id': settings.ANTHROPIC_WORKSPACE_ID
        }
    return anthropic.Anthropic(**client_kwargs)


def build_grader_system_prompt(question: Question) -> str:
    """カードの内容を埋め込んだ採点システムプロンプトを組み立てる。"""
    template = load_prompt_template('drill/grader_system.txt')
    return template.format(
        question=question.question_text,
        answer=question.answer_text,
        explanation=question.explanation_text or '（解説なし）',
    )


def parse_grade_response(text: str) -> dict:
    """採点応答のテキストから JSON を取り出して検証する。

    モデルがコードフェンスや前置きを付けた場合にも備え、最初の JSON
    オブジェクトを抽出する。解釈できなければ :class:`GradingError`。
    """
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if not match:
        raise GradingError(f'JSON が見つかりません: {text[:200]}')
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise GradingError(f'JSON を解釈できません: {text[:200]}') from exc

    verdict = data.get('verdict')
    if verdict not in VERDICT_VALUES:
        raise GradingError(f'不正な verdict: {verdict!r}')

    score = data.get('score')
    if not isinstance(score, int) or not 0 <= score <= 100:
        score = None

    return {
        'verdict': verdict,
        'score': score,
        'feedback': str(data.get('feedback', '')).strip(),
    }


def parse_grade_tool_input(data: object) -> dict:
    """Tool use の採点引数を検証し、API が返す形式へ正規化する。

    Anthropic SDK が JSON を構造化済みの ``input`` を受け取るため、講評本文に
    コード例の引用符が含まれても、JSON 文字列の再パースは行わない。
    """
    if not isinstance(data, dict):
        raise GradingError('採点 tool の input がオブジェクトではありません')

    verdict = data.get('verdict')
    if verdict not in VERDICT_VALUES:
        raise GradingError(f'不正な verdict: {verdict!r}')

    score = data.get('score')
    if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100:
        raise GradingError(f'不正な score: {score!r}')

    feedback = data.get('feedback')
    if not isinstance(feedback, str):
        raise GradingError('採点 tool の feedback が文字列ではありません')

    return {
        'verdict': verdict,
        'score': score,
        'feedback': feedback.strip(),
    }


def grade_answer(question: Question, answer_text: str) -> dict:
    """学習者の回答を採点し ``{'verdict', 'score', 'feedback'}`` を返す。

    講評は短いためストリーミングせず一括で取得する。
    失敗（API エラー・応答解釈不能）は :class:`GradingError` に集約する。
    """
    client = _build_client()
    try:
        response = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=GRADE_MAX_TOKENS,
            system=build_grader_system_prompt(question),
            messages=[{'role': 'user', 'content': f'学習者の回答:\n{answer_text}'}],
            tools=[GRADE_TOOL],
            tool_choice={'type': 'tool', 'name': GRADE_TOOL_NAME},
        )
    except anthropic.AnthropicError as exc:
        raise GradingError(f'Anthropic API エラー: {exc}') from exc
    # 消費クレジットはカードの持ち主（= 回答者）に付ける
    charge_anthropic_usage(question.owner, feature='grade', message=response)

    grade_block = next(
        (
            block
            for block in response.content
            if block.type == 'tool_use' and block.name == GRADE_TOOL_NAME
        ),
        None,
    )
    if grade_block is None:
        raise GradingError('Anthropic API の応答に採点 tool use がありません')
    return parse_grade_tool_input(grade_block.input)


def build_catalog_text(user) -> str:
    """既存カードの一覧テキスト（重複判定・検索用）を作る。"""
    questions = (
        Question.objects.filter(owner=user)
        .prefetch_related('tags')
        .order_by('number')[:CATALOG_LIMIT]
    )
    lines = []
    for question in questions:
        tags = '/'.join(tag.name for tag in question.tags.all()) or 'なし'
        summary = ' '.join(question.question_text.split())[:120]
        lines.append(f'- #{question.number} [{tags}] {question.title}: {summary}')
    return '\n'.join(lines) or '（まだカードがありません）'


def build_librarian_system_prompt(user) -> str:
    """既存カード一覧を埋め込んだ司書システムプロンプトを組み立てる。"""
    template = load_prompt_template('drill/librarian_system.txt')
    return template.format(catalog=build_catalog_text(user))


class UnsafeLinkError(Exception):
    """到達確認で接続してはいけない URL（公開アドレス以外・http(s) 以外）を示す。"""


def _is_public_ip(address: str) -> bool:
    """グローバルユニキャストのアドレスだけを公開アドレスとみなす。"""
    ip = ipaddress.ip_address(address.split('%', 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and (ip.ipv4_mapped or ip.sixtofour or ip.teredo):
        # IPv4 を埋め込んだ形式は中身の IPv4 で判定をすり抜けられるため一律に拒否する
        return False
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _resolve_public_address(hostname: str, port: int) -> str:
    """名前を解決し、すべての解決結果が公開アドレスのときだけ接続先 IP を返す。

    1 つでも非公開アドレスが混じれば拒否する（DNS の答えを選ばせない）。
    """
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise UnsafeLinkError(f'名前解決できません: {hostname}') from exc
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(_is_public_ip(address) for address in addresses):
        raise UnsafeLinkError(f'公開アドレス以外へ解決されます: {hostname}')
    return addresses[0]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """検証済みの IP へ接続する HTTP 接続（Host ヘッダは元のホスト名のまま）。

    接続時に名前を引き直さないため、検証後に DNS の答えが変わっても接続先は変わらない。
    """

    def __init__(self, host: str, address: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self):
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """検証済みの IP へ接続し、証明書はホスト名で検証する HTTPS 接続。"""

    def __init__(self, host: str, address: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _probe_link(url: str, method: str) -> tuple[int, str | None]:
    """URL へ 1 回だけリクエストし、``(status, Location)`` を返す。リダイレクトは追わない。"""
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise UnsafeLinkError(f'http(s) の URL ではありません: {url}')
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    address = _resolve_public_address(parts.hostname, port)
    connection_class = _PinnedHTTPSConnection if parts.scheme == 'https' else _PinnedHTTPConnection
    connection = connection_class(parts.hostname, address, port, timeout=LINK_CHECK_TIMEOUT)
    path = parts.path or '/'
    if parts.query:
        path = f'{path}?{parts.query}'
    try:
        connection.request(method, path, headers={'User-Agent': 'tech-drill'})
        response = connection.getresponse()
        return response.status, response.getheader('Location')
    finally:
        connection.close()


def check_link_reachable(url: str) -> bool:
    """参照 URL が到達可能かを best-effort で確認する。

    生成された URL は実在しないことがあるため、保存前に警告できるようにする。
    URL はモデルの出力（＝利用者が誘導できる値）なので、サーバーから接続してよいのは
    公開アドレスだけに限る:

    - http / https でホスト名のある URL だけを扱う
    - 名前解決の結果がすべてグローバルユニキャストのときだけ、その IP へ直接接続する
      （ループバック・プライベート・リンクローカル・コンテナ内部名などには接続しない）
    - リダイレクトは自動では追わず、各ホップで同じ検証をして最大
      ``LINK_CHECK_MAX_REDIRECTS`` 回まで追う

    検証で拒否した場合やネットワーク事情で落ちた場合も False を返す
    （誤って「有効」と示さず、利用者へ例外も出さない）。
    """
    try:
        for _ in range(LINK_CHECK_MAX_REDIRECTS + 1):
            status, location = _probe_link(url, 'HEAD')
            if status in (403, 405):
                # HEAD を拒否するサイトがあるため、GET で再確認する
                status, location = _probe_link(url, 'GET')
            if status in LINK_CHECK_REDIRECT_STATUSES and location:
                url = urljoin(url, location)
                continue
            return 200 <= status < 400
        return False
    except Exception:
        return False


def parse_librarian_tool_input(data: object, valid_numbers: set[int]) -> dict:
    """司書 tool の引数を検証し、API が返す形式へ正規化する。

    存在しない問題番号は落とす（モデルが番号を捏造しても壊れないように）。
    """
    if not isinstance(data, dict):
        raise LibrarianError('司書 tool の input がオブジェクトではありません')

    intent = data.get('intent')
    if intent not in ('search', 'generate'):
        raise LibrarianError(f'不正な intent: {intent!r}')

    message = data.get('message')
    if not isinstance(message, str):
        raise LibrarianError('司書 tool の message が文字列ではありません')

    matches = []
    for item in data.get('matches') or []:
        if not isinstance(item, dict):
            continue
        number = item.get('number')
        if isinstance(number, int) and number in valid_numbers:
            matches.append({'number': number, 'reason': str(item.get('reason', '')).strip()})

    drafts = []
    for item in data.get('drafts') or []:
        if not isinstance(item, dict):
            continue
        question_text = str(item.get('question_text', '')).strip()
        answer_text = str(item.get('answer_text', '')).strip()
        if not question_text or not answer_text:
            continue
        links = [
            str(url).strip()
            for url in (item.get('links') or [])
            if str(url).strip().startswith('http')
        ]
        drafts.append(
            {
                'title': str(item.get('title', '')).strip(),
                'tag_name': str(item.get('tag_name', '')).strip(),
                'question_text': question_text,
                'hint_text': str(item.get('hint_text', '')).strip(),
                'answer_text': answer_text,
                'explanation_text': str(item.get('explanation_text', '')).strip(),
                'links': links,
            }
        )

    return {'intent': intent, 'message': message.strip(), 'matches': matches, 'drafts': drafts}


def build_conversation_draft_prompt(
    question: Question, thread: ChatThread, instruction: str
) -> str:
    """相談の会話を文脈にして「別カードを作る」ための要望文を組み立てる。"""
    transcript = '\n\n'.join(
        f'【{"学習者" if m.role == ChatMessage.ROLE_USER else "AI"}】{m.content}'
        for m in thread.messages.order_by('created_at')[:HISTORY_LIMIT]
    )
    return (
        'いま学習者は次のカードについて AI と相談していました。\n\n'
        f'## 相談元のカード（#{question.number}）\n'
        f'問題: {question.question_text}\n'
        f'答え: {question.answer_text}\n\n'
        '## 相談の記録\n'
        f'{transcript or "（会話なし）"}\n\n'
        '## 学習者からの依頼\n'
        f'{instruction}\n\n'
        'この会話で浮かび上がった論点のうち、相談元のカードや既存カードと重複しないものを '
        '新しいカードの下書きにしてください。'
    )


def ask_librarian(
    user, prompt: str, *, force_intent: str | None = None, feature: str = 'library_ask'
) -> dict:
    """問題ライブラリへの要望に答える（既存の検索 or 新規カードの下書き生成）。

    ``force_intent`` を渡すと intent を固定する（会話からのカード生成など、
    呼び出し側が用途を確定している場合に使う）。``feature`` は利用履歴に残す機能名。

    :return: ``{'intent', 'message', 'matches', 'drafts'}``。
        ``drafts`` の各 links は ``{'url', 'reachable'}`` に正規化される。
    """
    system = build_librarian_system_prompt(user)
    if force_intent:
        system = f'{system}\n\n## 今回の追加指示\n\nintent は必ず "{force_intent}" にすること。'

    client = _build_client()
    try:
        response = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=LIBRARIAN_MAX_TOKENS,
            system=system,
            messages=[{'role': 'user', 'content': prompt}],
            tools=[LIBRARIAN_TOOL],
            tool_choice={'type': 'tool', 'name': LIBRARIAN_TOOL_NAME},
        )
    except anthropic.AnthropicError as exc:
        raise LibrarianError(f'Anthropic API エラー: {exc}') from exc
    charge_anthropic_usage(user, feature=feature, message=response)

    block = next(
        (
            block
            for block in response.content
            if block.type == 'tool_use' and block.name == LIBRARIAN_TOOL_NAME
        ),
        None,
    )
    if block is None:
        raise LibrarianError('Anthropic API の応答に司書 tool use がありません')

    valid_numbers = set(
        Question.objects.filter(owner=user).values_list('number', flat=True)
    )
    result = parse_librarian_tool_input(block.input, valid_numbers)

    # 生成された参照 URL は実在しないことがあるため到達確認しておく
    for draft in result['drafts']:
        draft['links'] = [
            {'url': url, 'reachable': check_link_reachable(url)} for url in draft['links']
        ]
    return result


def stream_tutor_reply(question: Question, messages: list[dict]):
    """assistant の返信テキストを chunk 単位で yield するジェネレータ。

    呼び出し側（API 層）が chunk を SSE として配信し、完了後に全文を
    ChatMessage として保存する。ストリームを最後まで読み切ったら、最終メッセージの usage で
    カードの持ち主のクレジットを消費する。
    """
    client = _build_client()
    with client.messages.stream(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=MAX_TOKENS,
        system=build_tutor_system_prompt(question),
        messages=messages,
    ) as stream:
        yield from stream.text_stream
        final_message = stream.get_final_message()
    charge_anthropic_usage(question.owner, feature='chat', message=final_message)
