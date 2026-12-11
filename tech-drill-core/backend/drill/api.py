"""drill API。

エンドポイントはすべて JWT 認証（AuthBearer）。AI 相談のみ SSE ストリーミングで、
django-ninja の operation から StreamingHttpResponse をそのまま返す。
"""

import json
import logging

from django.db import models, transaction
from django.db.models import Count
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Status

from accounts.auth import AuthBearer
from billing.services import InsufficientCreditsError, require_credits

from . import services
from .ai_service import (
    GradingError,
    LibrarianError,
    ask_librarian,
    build_conversation_draft_prompt,
    build_history_messages,
    grade_answer,
    stream_tutor_reply,
)
from .models import (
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
from .schemas import (
    AnswerIn,
    AnswerOut,
    AnswerReviewSchema,
    ChatSendIn,
    ChatThreadSchema,
    DraftFromChatIn,
    EncounterItemSchema,
    ErrorSchema,
    GradeIn,
    GradeOut,
    LibraryAskIn,
    LibraryAskOut,
    NextQuestionResponse,
    QuestionCreateIn,
    QuestionListItemSchema,
    QuestionSchema,
    QuestionUpdateIn,
    ScoreHistoryItemSchema,
    SessionSchema,
    SessionStartIn,
    SummarySchema,
    TagSchema,
)

logger = logging.getLogger(__name__)

router = Router(auth=AuthBearer(), tags=['drill'])

RESULT_VALUES = {choice for choice, _ in ScoreRecord.RESULT_CHOICES}

AI_ERROR_MESSAGE = 'AI応答の生成に失敗しました。時間をおいて再試行してください。'

#: AI を呼ぶ endpoint が残高不足のときに返す payload（``InsufficientCreditsError.to_payload``）
CREDIT_ERROR_RESPONSE = {402: dict}


def _insufficient_credits(user, reason: str) -> dict | None:
    """AI 呼び出し前の残高確認。足りなければ 402 用の payload、足りていれば None を返す。"""
    try:
        require_credits(user, reason=reason)
    except InsufficientCreditsError as exc:
        return exc.to_payload()
    return None


def _serialize_question(question: Question) -> dict:
    return {
        'id': question.id,
        'number': question.number,
        'title': question.title,
        'question_text': question.question_text,
        'hint_text': question.hint_text,
        'answer_text': question.answer_text,
        'explanation_text': question.explanation_text,
        'tags': [tag.name for tag in question.tags.all()],
        'links': [
            {'url': link.url, 'label': link.label, 'note': link.note}
            for link in question.links.all()
        ],
        'locally_edited_at': question.locally_edited_at,
    }


def _serialize_session(session: DrillSession) -> dict:
    counts = {
        row['result']: row['n']
        for row in session.scores.values('result').annotate(n=Count('id'))
    }
    return {
        'id': session.id,
        'mode': session.mode,
        'tag_id': session.tag_id,
        'tag_name': session.tag.name if session.tag else None,
        'weak_only': session.weak_only,
        'set_size': session.set_size,
        'answered': sum(counts.values()),
        'correct': counts.get(ScoreRecord.RESULT_CORRECT, 0),
        'partial': counts.get(ScoreRecord.RESULT_PARTIAL, 0),
        'wrong': counts.get(ScoreRecord.RESULT_WRONG, 0),
        'started_at': session.started_at,
        'completed_at': session.completed_at,
    }


def _user_tags(user):
    """ユーザーのタグと問数。Tag も Question も owner スコープ。"""
    return (
        Tag.objects.filter(owner=user)
        .annotate(question_count=Count('questions'))
        .order_by('name')
    )


@router.get('/tags/', response=list[TagSchema])
def list_tags(request):
    return [
        {'id': tag.id, 'name': tag.name, 'question_count': tag.question_count}
        for tag in _user_tags(request.auth)
    ]


@router.get('/questions/', response=list[QuestionListItemSchema])
def list_questions(request, tag_id: int | None = None, q: str = '', sort: str = 'number'):
    """カード一覧。sort=weakness で苦手度の高い順（未回答は末尾）。"""
    queryset = Question.objects.filter(owner=request.auth).prefetch_related('tags')
    if tag_id is not None:
        queryset = queryset.filter(tags__id=tag_id)
    if q:
        queryset = queryset.filter(title__icontains=q)
    # 集計 annotate を付けると Django は Meta.ordering を捨てる（GROUP BY 対策）ため、
    # 番号順は明示的に指定する
    queryset = services.annotate_user_stats(request.auth, queryset).order_by('number')

    items = [
        {
            'id': question.id,
            'number': question.number,
            'title': question.title,
            'tags': [tag.name for tag in question.tags.all()],
            'stats': {
                'correct': question.correct_count,
                'partial': question.partial_count,
                'wrong': question.wrong_count,
                'weakness': services.question_weakness(question),
                'last_answered_at': question.last_answered_at,
            },
        }
        for question in queryset
    ]
    if sort == 'weakness':
        items.sort(
            key=lambda item: (
                item['stats']['weakness'] is None,
                -(item['stats']['weakness'] or 0),
                item['number'],
            )
        )
    return items


@router.get('/questions/next/', response=NextQuestionResponse)
def next_question(request, tag_id: int | None = None, weak_only: bool = False):
    """次の 1 問をランダムに返す。苦手モードで該当なしなら message を返す。"""
    tag = (
        get_object_or_404(Tag, id=tag_id, owner=request.auth) if tag_id is not None else None
    )
    question = services.pick_next_question(request.auth, tag=tag, weak_only=weak_only)
    if question is None:
        message = (
            '苦手な問題はありません。まずは通常モードで回答履歴を作ってください。'
            if weak_only
            else '出題できる問題がありません。import コマンドでカードを取り込んでください。'
        )
        return {'question': None, 'message': message}
    QuestionEncounter.objects.create(user=request.auth, question=question)
    return {'question': _serialize_question(question), 'message': ''}


@router.post(
    '/library/ask/',
    response={200: LibraryAskOut, 400: ErrorSchema, 502: ErrorSchema, **CREDIT_ERROR_RESPONSE},
)
def library_ask(request, payload: LibraryAskIn):
    """問題ライブラリへの要望に AI が答える。

    - 「〜の問題ある？」→ 既存カードを選んで返す（intent=search）
    - 「〜を N 問追加して」→ 既存と重複しない下書きを返す（intent=generate、**未保存**）

    下書きの採用は ``POST /questions/`` で行う。
    """
    prompt = payload.prompt.strip()
    if not prompt:
        return Status(400, {'message': 'prompt is required'})

    if credit_error := _insufficient_credits(request.auth, 'library_ask'):
        return Status(402, credit_error)

    try:
        result = ask_librarian(request.auth, prompt)
    except LibrarianError:
        logger.exception('AI librarian failed')
        return Status(502, {'message': AI_ERROR_MESSAGE})

    titles = dict(
        Question.objects.filter(
            owner=request.auth, number__in=[m['number'] for m in result['matches']]
        ).values_list('number', 'title')
    )
    return {
        'intent': result['intent'],
        'message': result['message'],
        'matches': [
            {
                'number': match['number'],
                'title': titles.get(match['number'], ''),
                'reason': match['reason'],
            }
            for match in result['matches']
        ],
        'drafts': result['drafts'],
    }


@router.post(
    '/questions/{question_id}/draft-from-chat/',
    response={200: LibraryAskOut, 502: ErrorSchema, **CREDIT_ERROR_RESPONSE},
)
def draft_from_chat(request, question_id, payload: DraftFromChatIn):
    """相談の会話を文脈に、新しいカードの下書きを作る（**保存はしない**）。

    「送信」（読むだけの相談）とは別のボタンから呼ぶ想定。採用は
    ``POST /questions/`` で行う。
    """
    question = get_object_or_404(Question, id=question_id, owner=request.auth)
    thread, _ = ChatThread.objects.get_or_create(user=request.auth, question=question)
    prompt = build_conversation_draft_prompt(question, thread, payload.instruction.strip())

    if credit_error := _insufficient_credits(request.auth, 'draft_from_chat'):
        return Status(402, credit_error)

    try:
        result = ask_librarian(
            request.auth, prompt, force_intent='generate', feature='draft_from_chat'
        )
    except LibrarianError:
        logger.exception('AI librarian (draft from chat) failed (question=%s)', question.number)
        return Status(502, {'message': AI_ERROR_MESSAGE})

    return {
        'intent': 'generate',
        'message': result['message'],
        'matches': [],
        'drafts': result['drafts'],
    }


@router.post('/questions/', response={201: QuestionSchema, 400: ErrorSchema})
def create_question(request, payload: QuestionCreateIn):
    """新規カードを作成する（AI 下書きの採用を含む）。

    番号は vault 由来カードと衝突しないよう ``Question.APP_NUMBER_START`` 以降を採番し、
    ``source='app'`` を立てる。再 import で消えることはない。
    """
    question_text = payload.question_text.strip()
    answer_text = payload.answer_text.strip()
    if not question_text:
        return Status(400, {'message': 'question_text is required'})
    if not answer_text:
        return Status(400, {'message': 'answer_text is required'})

    with transaction.atomic():
        last_number = (
            Question.objects.filter(
                owner=request.auth, number__gte=Question.APP_NUMBER_START
            ).aggregate(models.Max('number'))['number__max']
            or Question.APP_NUMBER_START - 1
        )
        question = Question.objects.create(
            owner=request.auth,
            number=last_number + 1,
            source=Question.SOURCE_APP,
            title=payload.title.strip(),
            question_text=question_text,
            hint_text=payload.hint_text.strip(),
            answer_text=answer_text,
            explanation_text=payload.explanation_text.strip(),
        )
        # カテゴリタグに加えて「司書作成」タグを付け、一覧・絞り込みで
        # vault 由来のカードと見分けられるようにする
        tags = [Tag.objects.get_or_create(owner=request.auth, name=Question.APP_TAG_NAME)[0]]
        tag_name = payload.tag_name.strip()
        if tag_name and tag_name != Question.APP_TAG_NAME:
            tags.append(Tag.objects.get_or_create(owner=request.auth, name=tag_name)[0])
        question.tags.set(tags)
        QuestionLink.objects.bulk_create(
            QuestionLink(
                question=question,
                url=link.url,
                label=link.label,
                note=link.note,
                order=index,
            )
            for index, link in enumerate(payload.links)
        )

    question = Question.objects.prefetch_related('tags', 'links').get(id=question.id)
    return Status(201, _serialize_question(question))


@router.get(
    '/questions/adjacent/',
    response={200: NextQuestionResponse, 400: ErrorSchema},
)
def adjacent_question(request, current_number: int, direction: str):
    """セッション外の出題画面向けに、番号順の前または次のカードを返す。"""
    if direction not in {'previous', 'next'}:
        return Status(400, {'message': 'direction must be "previous" or "next"'})

    question = services.pick_adjacent_question(
        request.auth,
        current_number,
        direction=direction,
    )
    if question is None:
        return {'question': None, 'message': 'この方向には問題がありません。'}
    return {'question': _serialize_question(question), 'message': ''}


@router.get('/questions/by-number/{number}/', response=QuestionSchema)
def get_question_by_number(request, number: int, mark_seen: bool = False):
    """問題番号でカードを取得する。permalink（/questions/{number}）用。

    ``mark_seen=true`` は出題画面（/drill/{number}）から呼ぶときに使い、
    「見た」記録（:class:`QuestionEncounter`）を残す。解説を読むだけの
    詳細ページからは付けない。
    """
    question = get_object_or_404(
        Question.objects.prefetch_related('tags', 'links'),
        number=number,
        owner=request.auth,
    )
    if mark_seen:
        QuestionEncounter.objects.create(user=request.auth, question=question)
    return _serialize_question(question)


@router.get('/questions/{question_id}/', response=QuestionSchema)
def get_question(request, question_id):
    question = get_object_or_404(
        Question.objects.prefetch_related('tags', 'links'),
        id=question_id,
        owner=request.auth,
    )
    return _serialize_question(question)


@router.put('/questions/{question_id}/', response={200: QuestionSchema, 400: ErrorSchema})
def update_question(request, question_id, payload: QuestionUpdateIn):
    """カードのアプリ内編集。

    編集すると ``locally_edited_at`` が付き、以後の再 import で上書きされなくなる
    （vault へ戻したい場合は import_cards --overwrite-edited）。
    """
    question = get_object_or_404(
        Question.objects.prefetch_related('tags', 'links'),
        id=question_id,
        owner=request.auth,
    )

    text_fields = ('title', 'question_text', 'hint_text', 'answer_text', 'explanation_text')
    changed = False
    for field in text_fields:
        value = getattr(payload, field)
        if value is not None:
            setattr(question, field, value.strip())
            changed = True

    if payload.question_text is not None and not question.question_text:
        return Status(400, {'message': 'question_text must not be empty'})
    if payload.answer_text is not None and not question.answer_text:
        return Status(400, {'message': 'answer_text must not be empty'})

    if payload.links is not None:
        question.links.all().delete()
        QuestionLink.objects.bulk_create(
            QuestionLink(
                question=question,
                url=link.url,
                label=link.label,
                note=link.note,
                order=index,
            )
            for index, link in enumerate(payload.links)
        )
        changed = True

    if changed:
        question.locally_edited_at = timezone.now()
        question.save()

    question = Question.objects.prefetch_related('tags', 'links').get(id=question.id)
    return _serialize_question(question)


@router.post('/answers/', response={201: AnswerOut, 400: ErrorSchema})
def record_answer(request, payload: AnswerIn):
    """○△× の自己評価を 1 件追記する。"""
    if payload.result not in RESULT_VALUES:
        return Status(400, {'message': f'result must be one of {sorted(RESULT_VALUES)}'})
    question = get_object_or_404(Question, id=payload.question_id, owner=request.auth)

    session = None
    if payload.session_id is not None:
        session = get_object_or_404(DrillSession, id=payload.session_id, user=request.auth)

    record = ScoreRecord.objects.create(
        user=request.auth, question=question, session=session, result=payload.result
    )
    return Status(
        201,
        {
            'id': record.id,
            'question_id': question.id,
            'result': record.result,
            'answered_at': record.answered_at,
        },
    )


@router.get('/answers/', response=list[ScoreHistoryItemSchema])
def score_history(request, question_id=None, limit: int = 100, offset: int = 0):
    """回答履歴（新しい順）。question_id で 1 問に絞れる。"""
    limit = max(1, min(limit, 500))
    queryset = ScoreRecord.objects.filter(user=request.auth).select_related('question')
    if question_id is not None:
        queryset = queryset.filter(question_id=question_id)
    return [
        {
            'id': record.id,
            'question_id': record.question.id,
            'question_number': record.question.number,
            'question_title': record.question.title,
            'result': record.result,
            'answered_at': record.answered_at,
        }
        for record in queryset[offset : offset + limit]
    ]


@router.get('/encounters/', response=list[EncounterItemSchema])
def recent_encounters(request, limit: int = 30):
    """最近出題されたカードを問題ごとに 1 行で返す（新しい順）。

    ○△× を押していないカードも含む点が ``GET /answers/`` との違い。
    """
    limit = max(1, min(limit, 200))
    seen_question_ids = []
    items = []
    encounters = (
        QuestionEncounter.objects.filter(user=request.auth)
        .select_related('question')
        .order_by('-seen_at')[: limit * 5]
    )
    for encounter in encounters:
        if encounter.question_id in seen_question_ids:
            continue
        seen_question_ids.append(encounter.question_id)
        last_score = (
            ScoreRecord.objects.filter(user=request.auth, question_id=encounter.question_id)
            .order_by('-answered_at')
            .first()
        )
        items.append(
            {
                'question_id': encounter.question_id,
                'question_number': encounter.question.number,
                'question_title': encounter.question.title,
                'seen_at': encounter.seen_at,
                'last_result': last_score.result if last_score else None,
            }
        )
        if len(items) >= limit:
            break
    return items


@router.get('/questions/{question_id}/reviews/', response=list[AnswerReviewSchema])
def list_answer_reviews(request, question_id, limit: int = 20):
    """その問題に対する過去の AI 採点履歴（新しい順）。"""
    limit = max(1, min(limit, 100))
    question = get_object_or_404(Question, id=question_id, owner=request.auth)
    return [
        {
            'id': review.id,
            'answer_text': review.answer_text,
            'verdict': review.verdict,
            'score': review.score,
            'feedback': review.feedback,
            'created_at': review.created_at,
        }
        for review in AnswerReview.objects.filter(user=request.auth, question=question)[:limit]
    ]


@router.post('/sessions/', response={201: SessionSchema, 400: ErrorSchema})
def start_session(request, payload: SessionStartIn):
    if payload.mode not in (DrillSession.MODE_ENDLESS, DrillSession.MODE_SET):
        return Status(400, {'message': 'mode must be "endless" or "set"'})
    if payload.mode == DrillSession.MODE_SET and not payload.set_size:
        return Status(400, {'message': 'set_size is required for set mode'})

    tag = (
        get_object_or_404(Tag, id=payload.tag_id, owner=request.auth)
        if payload.tag_id is not None
        else None
    )
    session = DrillSession.objects.create(
        user=request.auth,
        mode=payload.mode,
        tag=tag,
        weak_only=payload.weak_only,
        set_size=payload.set_size if payload.mode == DrillSession.MODE_SET else None,
    )
    return Status(201, _serialize_session(session))


@router.get('/sessions/{session_id}/', response=SessionSchema)
def get_session(request, session_id):
    session = get_object_or_404(DrillSession, id=session_id, user=request.auth)
    return _serialize_session(session)


@router.get('/sessions/{session_id}/next/', response=NextQuestionResponse)
def session_next_question(request, session_id):
    """セッション内の次の 1 問。セットモードでは既出カードを除外し、出し切ったら None。"""
    session = get_object_or_404(DrillSession, id=session_id, user=request.auth)

    exclude_ids = None
    if session.mode == DrillSession.MODE_SET:
        answered = session.scores.count()
        if session.set_size is not None and answered >= session.set_size:
            return {'question': None, 'message': 'セットの全問に回答しました。'}
        exclude_ids = list(session.scores.values_list('question_id', flat=True))

    question = services.pick_next_question(
        request.auth, tag=session.tag, weak_only=session.weak_only, exclude_ids=exclude_ids
    )
    if question is None:
        message = (
            '苦手な問題はありません。まずは通常モードで回答履歴を作ってください。'
            if session.weak_only
            else '出題できる問題が残っていません。'
        )
        return {'question': None, 'message': message}
    QuestionEncounter.objects.create(user=request.auth, question=question, session=session)
    return {'question': _serialize_question(question), 'message': ''}


@router.get(
    '/sessions/{session_id}/adjacent/',
    response={200: NextQuestionResponse, 400: ErrorSchema},
)
def session_adjacent_question(request, session_id, current_number: int, direction: str):
    """セッション条件内で問題番号順の前または次のカードを返す。"""
    if direction not in {'previous', 'next'}:
        return Status(400, {'message': 'direction must be "previous" or "next"'})

    session = get_object_or_404(DrillSession, id=session_id, user=request.auth)
    question = services.pick_adjacent_question(
        request.auth,
        current_number,
        direction=direction,
        tag=session.tag,
        weak_only=session.weak_only,
    )
    if question is None:
        return {'question': None, 'message': 'この方向には問題がありません。'}
    return {'question': _serialize_question(question), 'message': ''}


@router.post('/sessions/{session_id}/complete/', response=SessionSchema)
def complete_session(request, session_id):
    session = get_object_or_404(DrillSession, id=session_id, user=request.auth)
    if session.completed_at is None:
        session.completed_at = timezone.now()
        session.save(update_fields=['completed_at'])
    return _serialize_session(session)


@router.get('/summary/', response=SummarySchema)
def summary(request):
    user = request.auth
    annotated = services.annotate_user_stats(user)

    answered_questions = 0
    weak_questions = 0
    for question in annotated:
        rate = services.question_weakness(question)
        if rate is None:
            continue
        answered_questions += 1
        if services.is_weak(rate):
            weak_questions += 1

    return {
        'total_questions': Question.objects.filter(owner=user).count(),
        'answered_questions': answered_questions,
        'total_answers': ScoreRecord.objects.filter(user=user).count(),
        'weak_questions': weak_questions,
        'tags': [
            {'id': tag.id, 'name': tag.name, 'question_count': tag.question_count}
            for tag in _user_tags(user)
        ],
    }


@router.post(
    '/questions/{question_id}/grade/',
    response={200: GradeOut, 400: ErrorSchema, 502: ErrorSchema, **CREDIT_ERROR_RESPONSE},
)
def grade_user_answer(request, question_id, payload: GradeIn):
    """学習者が書いた回答を AI が採点する。

    返す verdict は **AI の推奨**であり、成績への記録は従来どおり
    学習者自身が選ぶ ○△×（POST /answers/）で行う。
    """
    answer_text = payload.answer_text.strip()
    if not answer_text:
        return Status(400, {'message': 'answer_text is required'})

    question = get_object_or_404(Question, id=question_id, owner=request.auth)

    if credit_error := _insufficient_credits(request.auth, 'grade'):
        return Status(402, credit_error)

    try:
        result = grade_answer(question, answer_text)
    except GradingError:
        logger.exception('AI grading failed (question=%s)', question.number)
        return Status(502, {'message': AI_ERROR_MESSAGE})

    review = AnswerReview.objects.create(
        user=request.auth,
        question=question,
        answer_text=answer_text,
        verdict=result['verdict'],
        score=result['score'],
        feedback=result['feedback'],
    )
    return {
        'review_id': review.id,
        'verdict': review.verdict,
        'score': review.score,
        'feedback': review.feedback,
    }


@router.get('/questions/{question_id}/thread/', response=ChatThreadSchema)
def get_thread(request, question_id):
    """問題の相談スレッド（無ければ作成）と履歴を返す。"""
    question = get_object_or_404(Question, id=question_id, owner=request.auth)
    thread, _ = ChatThread.objects.get_or_create(user=request.auth, question=question)
    return {
        'id': thread.id,
        'question_id': question.id,
        'messages': [
            {
                'id': message.id,
                'role': message.role,
                'content': message.content,
                'created_at': message.created_at,
            }
            for message in thread.messages.all()
        ],
    }


@router.post('/questions/{question_id}/chat/')
def send_chat_message(request, question_id, payload: ChatSendIn):
    """相談メッセージを送り、AI の返信を SSE でストリーミングする。

    イベント形式:
    - ``data: {"delta": "..."}`` … 返信テキストの断片
    - ``data: {"done": true, "message_id": N}`` … 完了（保存済み assistant メッセージの id）
    - ``data: {"error": "..."}`` … 失敗

    使えるクレジットが無いときはストリームを開かず、JSON の 402（``insufficient_credits``）を返す。
    """
    question = get_object_or_404(
        Question.objects.prefetch_related('links'), id=question_id, owner=request.auth
    )
    thread, _ = ChatThread.objects.get_or_create(user=request.auth, question=question)

    # 残高不足はストリームを開く前に JSON の 402 で返す（未送信扱いでメッセージも保存しない）
    if credit_error := _insufficient_credits(request.auth, 'chat'):
        return JsonResponse(credit_error, status=402)

    ChatMessage.objects.create(thread=thread, role=ChatMessage.ROLE_USER, content=payload.message)
    history = build_history_messages(thread)

    def event_stream():
        chunks: list[str] = []
        try:
            for chunk in stream_tutor_reply(question, history):
                chunks.append(chunk)
                yield f'data: {json.dumps({"delta": chunk}, ensure_ascii=False)}\n\n'
        except Exception:
            logger.exception('AI chat streaming failed (question=%s)', question.number)
            payload = json.dumps({'error': AI_ERROR_MESSAGE}, ensure_ascii=False)
            yield f'data: {payload}\n\n'
            return

        reply = ''.join(chunks)
        message = ChatMessage.objects.create(
            thread=thread, role=ChatMessage.ROLE_ASSISTANT, content=reply
        )
        thread.save(update_fields=['updated_at'])
        yield f'data: {json.dumps({"done": True, "message_id": message.id})}\n\n'

    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'  # nginx でのバッファリングを無効化
    return response
