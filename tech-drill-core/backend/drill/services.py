"""出題ロジックと「苦手度」の数値化。

苦手度（weakness rate）の定義はこのモジュールに隔離する。将来
pieria-anki のレガシー忘却曲線（F_Boukyaku）解読後に式を差し替える場合も、
このモジュールの関数だけを変更し、呼び出し側（API 層）に式を漏らさないこと。
"""

import random

from django.db.models import Count, Max, Q

from .models import Question, ScoreRecord

#: 1 回の回答に付ける点。○=0（できた）〜 ×=1（できなかった）
RESULT_POINTS = {
    ScoreRecord.RESULT_CORRECT: 0.0,
    ScoreRecord.RESULT_PARTIAL: 0.5,
    ScoreRecord.RESULT_WRONG: 1.0,
}

#: 苦手度がこの値を超えたら「苦手カード」とみなす（暫定。チューニング可）
WEAK_THRESHOLD = 0.25


def weakness_rate(*, correct: int, partial: int, wrong: int) -> float | None:
    """苦手度 = 合計点 ÷ 練習回数（0.0〜1.0）。未回答なら None。

    練習回数で割った正規化値なので、練習回数の異なるカード同士でも
    比較・sort できる。全部○なら 0.0、全部×なら 1.0。
    """
    attempts = correct + partial + wrong
    if attempts == 0:
        return None
    points = (
        correct * RESULT_POINTS[ScoreRecord.RESULT_CORRECT]
        + partial * RESULT_POINTS[ScoreRecord.RESULT_PARTIAL]
        + wrong * RESULT_POINTS[ScoreRecord.RESULT_WRONG]
    )
    return points / attempts


def is_weak(rate: float | None) -> bool:
    """苦手カード判定。未回答（None）は苦手扱いしない。"""
    return rate is not None and rate > WEAK_THRESHOLD


def annotate_user_stats(user, queryset=None):
    """Question queryset にユーザーの ○△× 集計と最終回答日時を注釈して返す。"""
    queryset = queryset if queryset is not None else Question.objects.filter(owner=user)
    return queryset.annotate(
        correct_count=Count(
            'scores',
            filter=Q(scores__user=user, scores__result=ScoreRecord.RESULT_CORRECT),
        ),
        partial_count=Count(
            'scores',
            filter=Q(scores__user=user, scores__result=ScoreRecord.RESULT_PARTIAL),
        ),
        wrong_count=Count(
            'scores',
            filter=Q(scores__user=user, scores__result=ScoreRecord.RESULT_WRONG),
        ),
        last_answered_at=Max('scores__answered_at', filter=Q(scores__user=user)),
    )


def question_weakness(question) -> float | None:
    """annotate_user_stats 済みの Question から苦手度を計算する。"""
    return weakness_rate(
        correct=question.correct_count,
        partial=question.partial_count,
        wrong=question.wrong_count,
    )


def pick_next_question(
    user, *, tag=None, weak_only=False, exclude_ids=None
) -> Question | None:
    """次の 1 問を選ぶ。

    - 通常: 対象カード（tag で絞り込み）から一様ランダム。
    - 苦手モード: 回答済みカードのうち苦手度が閾値を超えるものから、
      苦手度を重みにしたランダム抽選。該当が無ければ None（呼び出し側でメッセージ表示）。
    - ``exclude_ids`` はセット出題中の既出カード除外に使う。
    """
    queryset = Question.objects.filter(owner=user)
    if tag is not None:
        queryset = queryset.filter(tags=tag)
    if exclude_ids:
        queryset = queryset.exclude(id__in=exclude_ids)

    if not weak_only:
        ids = list(queryset.values_list('id', flat=True))
        if not ids:
            return None
        return Question.objects.get(id=random.choice(ids))

    candidates = []
    weights = []
    for question in annotate_user_stats(user, queryset):
        rate = question_weakness(question)
        if is_weak(rate):
            candidates.append(question)
            weights.append(rate)

    if not candidates:
        return None
    return random.choices(candidates, weights=weights, k=1)[0]


def pick_adjacent_question(user, current_number, *, direction, tag=None, weak_only=False):
    """セッション条件内で問題番号が前後に最も近いカードを返す。

    :param user: 出題対象のユーザー。
    :param current_number: 現在表示している問題番号。
    :param direction: ``previous`` または ``next``。
    :param tag: 任意のカテゴリ絞り込み。
    :param weak_only: 苦手カードだけを対象にするか。
    :return: 隣接する Question。端まで来ている場合は None。
    """
    if direction not in {'previous', 'next'}:
        raise ValueError(f'unsupported direction: {direction}')

    queryset = Question.objects.filter(owner=user)
    if tag is not None:
        queryset = queryset.filter(tags=tag)

    if weak_only:
        candidate_ids = [
            question.id
            for question in annotate_user_stats(user, queryset)
            if is_weak(question_weakness(question))
        ]
        queryset = queryset.filter(id__in=candidate_ids)

    if direction == 'previous':
        return queryset.filter(number__lt=current_number).order_by('-number').first()
    return queryset.filter(number__gt=current_number).order_by('number').first()
