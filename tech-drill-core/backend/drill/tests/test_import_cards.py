"""import_cards コマンド（純粋関数 + コマンド本体）を検証する。"""

from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from drill.management.commands.import_cards import (
    CardParseError,
    parse_card,
    parse_frontmatter,
    split_sections,
    title_from_filename,
)
from drill.models import Question, QuestionLink, Tag

User = get_user_model()


def _card_text(
    *,
    number='1',
    question='サンプル問題とは何か',
    hint='ヒント本文',
    answer='答え本文',
    explanation='解説本文',
    supplement=None,
    links='- https://docs.example.com/page （公式ドキュメント）',
):
    supplement_section = ''
    if supplement is not None:
        supplement_section = f'\n## 補足解説（追加）\n{supplement}\n'
    return (
        '---\n'
        'type: rapid-drill-card\n'
        'category: サンプル\n'
        f'number: {number}\n'
        '---\n'
        '\n'
        f'# Q. {question}\n'
        '\n'
        '## ヒント\n'
        f'{hint}\n'
        '## A.\n'
        f'{answer}\n'
        '## 解説\n'
        f'{explanation}\n'
        f'{supplement_section}'
        '## 参照\n'
        f'{links}\n'
        '## 関連\n'
        '- [[サンプル関連ノート]]\n'
    )


class TestImportCardsParseFrontmatter:
    def test_parse_frontmatter_with_frontmatter(self):
        text = '---\nnumber: 3\ncategory: サンプル\n---\n本文'
        meta, body = parse_frontmatter(text)

        assert meta == {'number': '3', 'category': 'サンプル'}
        assert body == '本文'

    def test_parse_frontmatter_without_frontmatter(self):
        text = '# Q. 見出しのみで frontmatter なし'
        meta, body = parse_frontmatter(text)

        assert meta == {}
        assert body == text

    def test_parse_frontmatter_missing_number_key(self):
        text = '---\ncategory: サンプル\n---\n本文'
        meta, body = parse_frontmatter(text)

        assert 'number' not in meta
        assert body == '本文'


class TestImportCardsSplitSections:
    def test_split_sections_splits_by_heading(self):
        body = '# Q. 質問文\n\n## ヒント\nヒント本文\n## A.\n答え本文\n'
        sections = split_sections(body)

        assert sections == [
            ('Q. 質問文', ''),
            ('ヒント', 'ヒント本文'),
            ('A.', '答え本文'),
        ]

    def test_split_sections_supplement_and_reference_headings(self):
        body = (
            '## 解説\n解説本文\n'
            '## 補足解説（追加）\n補足本文\n'
            '## 参照\n- https://docs.example.com/page\n'
            '## 関連\n- [[関連ノート]]\n'
        )
        sections = split_sections(body)

        assert sections == [
            ('解説', '解説本文'),
            ('補足解説（追加）', '補足本文'),
            ('参照', '- https://docs.example.com/page'),
            ('関連', '- [[関連ノート]]'),
        ]

    def test_split_sections_empty_body_returns_empty_list(self):
        assert split_sections('') == []


class TestImportCardsParseCard:
    def test_parse_card_full_card_fills_all_fields(self):
        text = _card_text()
        parsed = parse_card(text)

        assert parsed['number'] == 1
        assert parsed['question_text'] == 'サンプル問題とは何か'
        assert parsed['hint_text'] == 'ヒント本文'
        assert parsed['answer_text'] == '答え本文'
        assert parsed['explanation_text'] == '解説本文'
        assert parsed['links'] == [
            {'url': 'https://docs.example.com/page', 'note': '公式ドキュメント'}
        ]

    def test_parse_card_merges_supplement_into_explanation(self):
        text = _card_text(explanation='本編解説', supplement='補足の内容')
        parsed = parse_card(text)

        assert parsed['explanation_text'] == '本編解説\n\n補足の内容'

    def test_parse_card_reference_link_without_note_half_width_parens(self):
        text = _card_text(links='- https://docs.example.com/plain')
        parsed = parse_card(text)

        assert parsed['links'] == [{'url': 'https://docs.example.com/plain', 'note': ''}]

    def test_parse_card_reference_link_with_note_full_width_parens(self):
        text = _card_text(links='- https://docs.example.com/page （補足つき注釈）')
        parsed = parse_card(text)

        assert parsed['links'] == [
            {'url': 'https://docs.example.com/page', 'note': '補足つき注釈'}
        ]

    def test_parse_card_reference_link_with_note_half_width_parens(self):
        text = _card_text(links='- https://docs.example.com/page (half width note)')
        parsed = parse_card(text)

        assert parsed['links'] == [
            {'url': 'https://docs.example.com/page', 'note': 'half width note'}
        ]

    def test_parse_card_question_heading_followed_by_body_paragraph(self):
        text = (
            '---\n'
            'number: 5\n'
            '---\n'
            '\n'
            '# Q. 見出し行\n'
            '本文の続き段落\n'
            '## A.\n'
            '答え本文\n'
        )
        parsed = parse_card(text)

        assert parsed['question_text'] == '見出し行\n\n本文の続き段落'

    def test_parse_card_missing_number_raises_card_parse_error(self):
        text = '---\ncategory: サンプル\n---\n# Q. 質問\n## A.\n答え\n'
        with pytest.raises(CardParseError):
            parse_card(text)

    def test_parse_card_non_integer_number_raises_card_parse_error(self):
        text = _card_text(number='not-a-number')
        with pytest.raises(CardParseError):
            parse_card(text)

    def test_parse_card_missing_question_heading_raises_card_parse_error(self):
        text = '---\nnumber: 1\n---\n\n## A.\n答え本文\n'
        with pytest.raises(CardParseError):
            parse_card(text)

    def test_parse_card_missing_answer_section_raises_card_parse_error(self):
        text = (
            '---\n'
            'number: 1\n'
            '---\n'
            '\n'
            '# Q. 質問文\n'
            '## ヒント\n'
            'ヒント\n'
        )
        with pytest.raises(CardParseError):
            parse_card(text)


class TestImportCardsTitleFromFilename:
    def test_title_from_filename_strips_prefix_and_number(self):
        path = Path('サンプルQ01 タイトル部分.md')
        assert title_from_filename(path) == 'タイトル部分'

    def test_title_from_filename_without_prefix_returns_stem(self):
        path = Path('タイトルのみ.md')
        assert title_from_filename(path) == 'タイトルのみ'


@pytest.mark.django_db
class TestImportCardsCommand:
    @pytest.fixture
    def owner(self):
        return User.objects.create_user(email='owner@example.com', password='password123')

    @pytest.fixture
    def other_user(self):
        return User.objects.create_user(email='other@example.com', password='password123')

    def _write_card(self, directory: Path, filename: str, **kwargs):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_text(_card_text(**kwargs), encoding='utf-8')

    def test_command_requires_existing_owner(self, tmp_path):
        with pytest.raises(CommandError):
            call_command('import_cards', '--owner', 'nobody@example.com', '--dir', str(tmp_path))

    def test_command_missing_dir_and_setting_raises_command_error(self, owner, settings):
        settings.DRILL_IMPORT_DIR = ''
        with pytest.raises(CommandError):
            call_command('import_cards', '--owner', owner.email)

    def test_command_nonexistent_directory_raises_command_error(self, owner, tmp_path):
        missing_dir = tmp_path / 'does-not-exist'
        with pytest.raises(CommandError):
            call_command('import_cards', '--owner', owner.email, '--dir', str(missing_dir))

    def test_command_directory_name_becomes_tag(self, owner, tmp_path):
        self._write_card(tmp_path / 'サンプルカテゴリ', 'サンプルQ01 タイトル.md', number='1')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        tag = Tag.objects.get(owner=owner)
        assert tag.name == 'サンプルカテゴリ'
        question = Question.objects.get(owner=owner, number=1)
        assert list(question.tags.all()) == [tag]

    def test_command_upsert_by_owner_and_number(self, owner, tmp_path):
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1', answer='最初の答え')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))
        first_id = Question.objects.get(owner=owner, number=1).id

        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1', answer='更新後の答え')
        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        question = Question.objects.get(owner=owner, number=1)
        assert question.id == first_id
        assert question.answer_text == '更新後の答え'
        assert Question.objects.filter(owner=owner).count() == 1

    def test_command_output_reports_created_and_updated_counts(self, owner, tmp_path, capsys):
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))
        out_first = capsys.readouterr().out
        assert 'created=1 updated=0' in out_first

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))
        out_second = capsys.readouterr().out
        assert 'created=0 updated=1' in out_second

    def test_command_reimport_replaces_question_links(self, owner, tmp_path):
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(
            category_dir,
            'サンプルQ01 タイトル.md',
            number='1',
            links='- https://docs.example.com/old',
        )
        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))
        question = Question.objects.get(owner=owner, number=1)
        assert list(question.links.values_list('url', flat=True)) == [
            'https://docs.example.com/old'
        ]

        self._write_card(
            category_dir,
            'サンプルQ01 タイトル.md',
            number='1',
            links=(
                '- https://docs.example.com/new-a\n'
                '- https://docs.example.com/new-b'
            ),
        )
        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        question.refresh_from_db()
        urls = list(question.links.order_by('order').values_list('url', flat=True))
        assert urls == ['https://docs.example.com/new-a', 'https://docs.example.com/new-b']
        assert QuestionLink.objects.filter(question=question).count() == 2

    def test_command_skips_files_with_index_in_name(self, owner, tmp_path):
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルインデックス.md', number='99')
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        assert Question.objects.filter(owner=owner).count() == 1
        assert not Question.objects.filter(owner=owner, number=99).exists()

    def test_command_dry_run_does_not_write_to_db(self, owner, tmp_path):
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path), '--dry-run')

        assert not Question.objects.filter(owner=owner).exists()
        assert not Tag.objects.filter(owner=owner).exists()

    def test_command_unparseable_file_is_skipped_others_continue(self, owner, tmp_path):
        category_dir = tmp_path / 'サンプルカテゴリ'
        (category_dir).mkdir(parents=True, exist_ok=True)
        (category_dir / 'サンプルQ00 壊れたカード.md').write_text(
            '---\nnumber: 0\n---\n\n# Q. 答えセクションが無い\n', encoding='utf-8'
        )
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        assert Question.objects.filter(owner=owner).count() == 1
        assert Question.objects.filter(owner=owner, number=1).exists()

    def test_command_cards_are_scoped_to_owner(self, owner, other_user, tmp_path):
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1')

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        assert Question.objects.filter(owner=owner).count() == 1
        assert Question.objects.filter(owner=other_user).count() == 0


@pytest.mark.django_db
class TestImportCardsCommandLocallyEditedGuard:
    """アプリ内編集済みカードを再 import から守る挙動を検証する。"""

    @pytest.fixture
    def owner(self):
        return User.objects.create_user(email='owner@example.com', password='password123')

    def _write_card(self, directory: Path, filename: str, **kwargs):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_text(_card_text(**kwargs), encoding='utf-8')

    def _import(self, owner, tmp_path, *extra_args):
        call_command(
            'import_cards', '--owner', owner.email, '--dir', str(tmp_path), *extra_args
        )

    def test_locally_edited_card_is_skipped_and_keeps_its_content(self, owner, tmp_path):
        """編集済みカードは上書きされず内容が保たれる。"""
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1', hint='元ヒント')
        self._import(owner, tmp_path)

        question = Question.objects.get(owner=owner, number=1)
        question.hint_text = 'アプリ内で書き換えたヒント'
        question.locally_edited_at = timezone.now()
        question.save()

        self._import(owner, tmp_path)

        question.refresh_from_db()
        assert question.hint_text == 'アプリ内で書き換えたヒント'
        assert question.locally_edited_at is not None

    def test_overwrite_edited_flag_restores_card_from_markdown(self, owner, tmp_path):
        """--overwrite-edited なら vault の内容で上書きし編集フラグも解除する。"""
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1', hint='元ヒント')
        self._import(owner, tmp_path)

        question = Question.objects.get(owner=owner, number=1)
        question.hint_text = 'アプリ内で書き換えたヒント'
        question.locally_edited_at = timezone.now()
        question.save()

        self._import(owner, tmp_path, '--overwrite-edited')

        question.refresh_from_db()
        assert question.hint_text == '元ヒント'
        assert question.locally_edited_at is None

    def test_unedited_cards_are_updated_normally(self, owner, tmp_path):
        """未編集カードは通常どおり更新される。"""
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1', hint='初回ヒント')
        self._import(owner, tmp_path)

        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1', hint='更新後ヒント')
        self._import(owner, tmp_path)

        question = Question.objects.get(owner=owner, number=1)
        assert question.hint_text == '更新後ヒント'
        assert question.locally_edited_at is None

    def test_skipped_edited_card_is_reported_with_overwrite_hint(self, owner, tmp_path, capsys):
        """スキップ時は --overwrite-edited の案内を出す。"""
        category_dir = tmp_path / 'サンプルカテゴリ'
        self._write_card(category_dir, 'サンプルQ01 タイトル.md', number='1')
        self._import(owner, tmp_path)
        Question.objects.filter(owner=owner, number=1).update(locally_edited_at=timezone.now())

        capsys.readouterr()
        self._import(owner, tmp_path)

        captured = capsys.readouterr()
        assert '--overwrite-edited' in captured.err
        assert 'skipped=1' in captured.out


class TestImportCardsParseCardAppNumberRange:
    def test_parse_card_number_in_app_range_raises_card_parse_error(self):
        """アプリ内作成カードの番号帯（APP_NUMBER_START 以降）は vault の番号として受け付けない。"""
        text = _card_text(number=str(Question.APP_NUMBER_START))
        with pytest.raises(CardParseError, match=str(Question.APP_NUMBER_START)):
            parse_card(text)

    def test_parse_card_number_just_below_app_range_is_accepted(self):
        """APP_NUMBER_START 未満の番号は通常どおり取り込める。"""
        text = _card_text(number=str(Question.APP_NUMBER_START - 1))
        assert parse_card(text)['number'] == Question.APP_NUMBER_START - 1


@pytest.mark.django_db
class TestImportCardsCommandAppCardGuard:
    """アプリ内で作成したカード（source='app'）を再 import から守る挙動を検証する。"""

    @pytest.fixture
    def owner(self):
        return User.objects.create_user(email='owner@example.com', password='password123')

    def _write_card(self, directory: Path, filename: str, **kwargs):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_text(_card_text(**kwargs), encoding='utf-8')

    def _app_card(self, owner, number):
        return Question.objects.create(
            owner=owner,
            number=number,
            title='アプリで作ったカード',
            question_text='アプリの問題',
            answer_text='アプリの答え',
            source=Question.SOURCE_APP,
        )

    def test_vault_card_in_app_number_range_does_not_overwrite_app_card(
        self, owner, tmp_path, capsys
    ):
        """vault 側の番号が APP_NUMBER_START 以降なら、同じ番号のアプリ内カードを上書きしない。"""
        number = Question.APP_NUMBER_START
        app_card = self._app_card(owner, number)
        self._write_card(tmp_path / 'サンプルカテゴリ', 'サンプルQ1000 衝突.md', number=str(number))

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        app_card.refresh_from_db()
        assert app_card.source == Question.SOURCE_APP
        assert app_card.answer_text == 'アプリの答え'
        captured = capsys.readouterr()
        assert str(number) in captured.err
        assert 'skipped=1' in captured.out

    def test_vault_card_in_app_number_range_is_not_created(self, owner, tmp_path):
        """APP_NUMBER_START 以降の番号を持つ vault カードは新規作成もしない。"""
        self._write_card(
            tmp_path / 'サンプルカテゴリ',
            'サンプルQ1001 範囲外.md',
            number=str(Question.APP_NUMBER_START + 1),
        )

        call_command('import_cards', '--owner', owner.email, '--dir', str(tmp_path))

        assert not Question.objects.filter(owner=owner).exists()

    def test_app_card_below_app_range_is_never_overwritten(self, owner, tmp_path, capsys):
        """番号帯に関係なく source='app' の行は --overwrite-edited 付きでも上書きしない。"""
        app_card = self._app_card(owner, 5)
        self._write_card(tmp_path / 'サンプルカテゴリ', 'サンプルQ05 衝突.md', number='5')

        call_command(
            'import_cards', '--owner', owner.email, '--dir', str(tmp_path), '--overwrite-edited'
        )

        app_card.refresh_from_db()
        assert app_card.source == Question.SOURCE_APP
        assert app_card.answer_text == 'アプリの答え'
        captured = capsys.readouterr()
        assert 'skipped=1' in captured.out
        assert 'Q05' in captured.err
