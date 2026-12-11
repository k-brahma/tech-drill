"""出題ロジックと苦手度計算（drill/services.py）を検証する。"""

from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

from drill.models import Question, ScoreRecord, Tag
from drill.services import (
    WEAK_THRESHOLD,
    annotate_user_stats,
    is_weak,
    pick_adjacent_question,
    pick_next_question,
    question_weakness,
    weakness_rate,
)

User = get_user_model()


class TestServicesWeaknessRate:
    def test_weakness_rate_no_attempts_returns_none(self):
        assert weakness_rate(correct=0, partial=0, wrong=0) is None

    def test_weakness_rate_all_correct_is_zero(self):
        assert weakness_rate(correct=3, partial=0, wrong=0) == 0.0

    def test_weakness_rate_all_wrong_is_one(self):
        assert weakness_rate(correct=0, partial=0, wrong=3) == 1.0

    def test_weakness_rate_mixed_results(self):
        # (2*0.0 + 1*0.5 + 1*1.0) / 4 = 0.375
        assert weakness_rate(correct=2, partial=1, wrong=1) == pytest.approx(0.375)


class TestServicesIsWeak:
    def test_is_weak_none_is_not_weak(self):
        assert is_weak(None) is False

    def test_is_weak_exactly_at_threshold_is_not_weak(self):
        assert is_weak(WEAK_THRESHOLD) is False

    def test_is_weak_above_threshold_is_weak(self):
        assert is_weak(WEAK_THRESHOLD + 0.01) is True

    def test_is_weak_zero_is_not_weak(self):
        assert is_weak(0.0) is False


@pytest.mark.django_db
class TestServicesAnnotateUserStats:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='user@example.com', password='password123')

    @pytest.fixture
    def other_user(self):
        return User.objects.create_user(email='other@example.com', password='password123')

    @pytest.fixture
    def question(self, user):
        return Question.objects.create(
            owner=user, number=1, question_text='Q', answer_text='A'
        )

    def test_annotate_user_stats_excludes_other_users_score_records(
        self, user, other_user, question
    ):
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_CORRECT)
        ScoreRecord.objects.create(
            user=other_user, question=question, result=ScoreRecord.RESULT_WRONG
        )

        annotated = annotate_user_stats(user).get(id=question.id)

        assert annotated.correct_count == 1
        assert annotated.wrong_count == 0

    def test_annotate_user_stats_sets_last_answered_at(self, user, question):
        record = ScoreRecord.objects.create(
            user=user, question=question, result=ScoreRecord.RESULT_PARTIAL
        )

        annotated = annotate_user_stats(user).get(id=question.id)

        assert annotated.last_answered_at == record.answered_at

    def test_annotate_user_stats_no_records_has_zero_counts_and_no_last_answered(
        self, user, question
    ):
        annotated = annotate_user_stats(user).get(id=question.id)

        assert annotated.correct_count == 0
        assert annotated.partial_count == 0
        assert annotated.wrong_count == 0
        assert annotated.last_answered_at is None


@pytest.mark.django_db
class TestServicesQuestionWeakness:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='user@example.com', password='password123')

    @pytest.fixture
    def question(self, user):
        return Question.objects.create(
            owner=user, number=1, question_text='Q', answer_text='A'
        )

    def test_question_weakness_computes_from_annotated_counts(self, user, question):
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_WRONG)
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_CORRECT)

        annotated = annotate_user_stats(user).get(id=question.id)

        assert question_weakness(annotated) == pytest.approx(0.5)

    def test_question_weakness_unanswered_returns_none(self, user, question):
        annotated = annotate_user_stats(user).get(id=question.id)

        assert question_weakness(annotated) is None


@pytest.mark.django_db
class TestServicesPickNextQuestion:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='user@example.com', password='password123')

    @pytest.fixture
    def other_user(self):
        return User.objects.create_user(email='other@example.com', password='password123')

    def test_pick_next_question_no_candidates_returns_none(self, user):
        assert pick_next_question(user) is None

    def test_pick_next_question_excludes_other_users_cards(self, user, other_user):
        Question.objects.create(
            owner=other_user, number=1, question_text='Q', answer_text='A'
        )

        assert pick_next_question(user) is None

    def test_pick_next_question_filters_by_tag(self, user):
        tag_a = Tag.objects.create(owner=user, name='タグA')
        tag_b = Tag.objects.create(owner=user, name='タグB')
        question_a = Question.objects.create(
            owner=user, number=1, question_text='Q1', answer_text='A1'
        )
        question_a.tags.set([tag_a])
        question_b = Question.objects.create(
            owner=user, number=2, question_text='Q2', answer_text='A2'
        )
        question_b.tags.set([tag_b])

        with patch('drill.services.random.choice', side_effect=lambda ids: ids[0]):
            picked = pick_next_question(user, tag=tag_a)

        assert picked == question_a

    def test_pick_next_question_excludes_ids(self, user):
        question_a = Question.objects.create(
            owner=user, number=1, question_text='Q1', answer_text='A1'
        )
        question_b = Question.objects.create(
            owner=user, number=2, question_text='Q2', answer_text='A2'
        )

        with patch('drill.services.random.choice', side_effect=lambda ids: ids[0]):
            picked = pick_next_question(user, exclude_ids=[question_a.id])

        assert picked == question_b

    def test_pick_next_question_weak_only_excludes_unanswered(self, user):
        Question.objects.create(owner=user, number=1, question_text='Q1', answer_text='A1')

        assert pick_next_question(user, weak_only=True) is None

    def test_pick_next_question_weak_only_returns_only_weak_cards(self, user):
        weak_question = Question.objects.create(
            owner=user, number=1, question_text='Q1', answer_text='A1'
        )
        ScoreRecord.objects.create(
            user=user, question=weak_question, result=ScoreRecord.RESULT_WRONG
        )
        strong_question = Question.objects.create(
            owner=user, number=2, question_text='Q2', answer_text='A2'
        )
        ScoreRecord.objects.create(
            user=user, question=strong_question, result=ScoreRecord.RESULT_CORRECT
        )

        with patch(
            'drill.services.random.choices',
            side_effect=lambda candidates, weights, k: [candidates[0]],
        ):
            picked = pick_next_question(user, weak_only=True)

        assert picked == weak_question

    def test_pick_next_question_weak_only_none_when_no_weak_cards(self, user):
        question = Question.objects.create(
            owner=user, number=1, question_text='Q1', answer_text='A1'
        )
        ScoreRecord.objects.create(user=user, question=question, result=ScoreRecord.RESULT_CORRECT)

        assert pick_next_question(user, weak_only=True) is None

    def test_pick_next_question_weak_only_uses_weakness_as_weight(self, user):
        low_weak = Question.objects.create(
            owner=user, number=1, question_text='Q1', answer_text='A1'
        )
        ScoreRecord.objects.create(user=user, question=low_weak, result=ScoreRecord.RESULT_PARTIAL)
        ScoreRecord.objects.create(user=user, question=low_weak, result=ScoreRecord.RESULT_PARTIAL)
        ScoreRecord.objects.create(user=user, question=low_weak, result=ScoreRecord.RESULT_CORRECT)
        # low_weak weakness = (0+0.5+0.5)/3 = 0.333...

        high_weak = Question.objects.create(
            owner=user, number=2, question_text='Q2', answer_text='A2'
        )
        ScoreRecord.objects.create(user=user, question=high_weak, result=ScoreRecord.RESULT_WRONG)
        # high_weak weakness = 1.0

        with patch('drill.services.random.choices') as mock_choices:
            mock_choices.return_value = [high_weak]
            pick_next_question(user, weak_only=True)

        args, kwargs = mock_choices.call_args
        candidates = args[0]
        weights = kwargs['weights']

        weight_by_question = dict(zip(candidates, weights))
        assert weight_by_question[low_weak] == pytest.approx(1 / 3)
        assert weight_by_question[high_weak] == pytest.approx(1.0)


@pytest.mark.django_db
class TestServicesPickAdjacentQuestion:
    @pytest.fixture
    def user(self):
        return User.objects.create_user(email='adjacent@example.com', password='password123')

    def test_returns_nearest_question_in_each_direction(self, user):
        """番号に欠番があっても、前後で最も近いカードを返す。"""
        previous = Question.objects.create(
            owner=user, number=2, question_text='Q2', answer_text='A2'
        )
        Question.objects.create(owner=user, number=5, question_text='Q5', answer_text='A5')
        following = Question.objects.create(
            owner=user, number=9, question_text='Q9', answer_text='A9'
        )

        assert pick_adjacent_question(user, 5, direction='previous') == previous
        assert pick_adjacent_question(user, 5, direction='next') == following

    def test_respects_tag_and_weak_only_filters(self, user):
        """セッションのカテゴリと苦手条件から外れるカードは選ばない。"""
        tag = Tag.objects.create(owner=user, name='対象')
        strong = Question.objects.create(
            owner=user, number=2, question_text='Q2', answer_text='A2'
        )
        strong.tags.add(tag)
        ScoreRecord.objects.create(user=user, question=strong, result=ScoreRecord.RESULT_CORRECT)
        weak = Question.objects.create(
            owner=user, number=3, question_text='Q3', answer_text='A3'
        )
        weak.tags.add(tag)
        ScoreRecord.objects.create(user=user, question=weak, result=ScoreRecord.RESULT_WRONG)

        assert (
            pick_adjacent_question(
                user, 1, direction='next', tag=tag, weak_only=True
            )
            == weak
        )

    def test_invalid_direction_raises_value_error(self, user):
        """未対応の方向を黙って解釈しない。"""
        with pytest.raises(ValueError):
            pick_adjacent_question(user, 1, direction='sideways')
