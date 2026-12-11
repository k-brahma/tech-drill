"""外部の markdown カード集（Obsidian vault）から一問一答カードを取り込む。

再実行可能な upsert として動く。frontmatter の ``number`` をキーに
update_or_create するため、再 import しても Question の ID は変わらず、
ScoreRecord / ChatThread は生き残る。

前提とするカード形式（1 問 1 ファイル）::

    ---
    type: rapid-drill-card
    category: <カテゴリ名>
    number: <通し番号>
    ---

    # Q. <質問文>

    ## ヒント
    ...
    ## A.
    ...
    ## 解説
    ...
    ## 参照
    - https://example.com/... （補足）
    ## 関連
    - [[...]]（アプリでは取り込まない）

親ディレクトリ名がそのままタグになる。``## 補足解説`` 系の追記セクションは
解説へ連結する。ファイル名に「インデックス」を含むものは無視する。

カード・タグは ``--owner`` で指定したユーザーの所有としてスコープされる。

``number`` は ``Question.APP_NUMBER_START`` 未満に限る（それ以降はアプリ内作成カードの番号帯）。
アプリ内で作成したカード（``source='app'``）は、番号に関係なく上書きしない。
"""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from drill.models import Question, QuestionLink, Tag

FRONTMATTER_RE = re.compile(r'^---\n(.*?)\n---\n', re.DOTALL)
HEADING_RE = re.compile(r'^(#{1,2}) (.+)$', re.MULTILINE)
LINK_LINE_RE = re.compile(r'^- (https?://\S+)\s*(?:[（(](.+?)[）)])?\s*$')
TITLE_PREFIX_RE = re.compile(r'^.*?Q\d+\s*')


class CardParseError(Exception):
    pass


def parse_frontmatter(text: str) -> tuple[dict, str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    meta = {}
    for line in match.group(1).splitlines():
        if ':' in line:
            key, _, value = line.partition(':')
            meta[key.strip()] = value.strip()
    return meta, text[match.end() :]


def split_sections(body: str) -> list[tuple[str, str]]:
    """本文を見出し単位で ``(見出しテキスト, 中身)`` のリストへ分割する。"""
    sections = []
    matches = list(HEADING_RE.finditer(body))
    for i, match in enumerate(matches):
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        sections.append((match.group(2).strip(), body[start:end].strip()))
    return sections


def parse_card(text: str) -> dict:
    """カード 1 枚の markdown を解析して import 用の dict を返す。"""
    meta, body = parse_frontmatter(text)
    if 'number' not in meta:
        raise CardParseError('frontmatter に number がありません')
    try:
        number = int(meta['number'])
    except ValueError as exc:
        raise CardParseError(f'number が整数ではありません: {meta["number"]}') from exc
    if number >= Question.APP_NUMBER_START:
        # APP_NUMBER_START 以降はアプリ内作成カードの番号帯。取り込むと上書きしうるため拒否する
        raise CardParseError(
            f'number {number} はアプリ内作成カードの番号帯'
            f'（{Question.APP_NUMBER_START} 以降）です。'
            f'vault のカードは {Question.APP_NUMBER_START - 1} 以下にしてください'
        )

    question_text = ''
    hint = ''
    answer = ''
    explanation_parts: list[str] = []
    links: list[dict] = []

    for heading, content in split_sections(body):
        if heading.startswith('Q.'):
            question_text = heading.removeprefix('Q.').strip()
            if content:
                question_text = f'{question_text}\n\n{content}'
        elif heading == 'ヒント':
            hint = content
        elif heading == 'A.':
            answer = content
        elif heading.startswith('解説') or heading.startswith('補足解説'):
            explanation_parts.append(content)
        elif heading.startswith('参照'):
            for line in content.splitlines():
                match = LINK_LINE_RE.match(line.strip())
                if match:
                    links.append({'url': match.group(1), 'note': match.group(2) or ''})
        # 「関連」（vault 内 wiki リンク）はアプリでは使わないため読み捨てる

    if not question_text:
        raise CardParseError('# Q. 見出しが見つかりません')
    if not answer:
        raise CardParseError('## A. セクションが見つかりません')

    return {
        'number': number,
        'question_text': question_text,
        'hint_text': hint,
        'answer_text': answer,
        'explanation_text': '\n\n'.join(part for part in explanation_parts if part),
        'links': links,
    }


def title_from_filename(path: Path) -> str:
    """ファイル名から答えをネタバレしない要約タイトルを取り出す。"""
    stem = path.stem
    stripped = TITLE_PREFIX_RE.sub('', stem, count=1)
    return stripped or stem


class Command(BaseCommand):
    help = 'markdown カード集から一問一答カードを取り込む（number キーの upsert）'

    def add_arguments(self, parser):
        parser.add_argument('--owner', required=True, help='カードの所有者（email）')
        parser.add_argument(
            '--dir',
            default=None,
            help='カード集のルートディレクトリ（省略時は settings.DRILL_IMPORT_DIR）',
        )
        parser.add_argument(
            '--dry-run', action='store_true', help='DB へ書き込まず解析結果だけ表示'
        )
        parser.add_argument(
            '--overwrite-edited',
            action='store_true',
            help='アプリ内で編集済みのカード（locally_edited_at あり）も vault の内容で上書きする',
        )

    def handle(self, *args, **options):
        User = get_user_model()
        try:
            owner = User.objects.get(email=options['owner'])
        except User.DoesNotExist as exc:
            raise CommandError(f'ユーザーが見つかりません: {options["owner"]}') from exc

        root = Path(options['dir'] or settings.DRILL_IMPORT_DIR or '')
        if not options['dir'] and not settings.DRILL_IMPORT_DIR:
            raise CommandError('--dir か環境変数 DRILL_IMPORT_DIR を指定してください')
        if not root.is_dir():
            raise CommandError(f'ディレクトリが見つかりません: {root}')

        created = updated = skipped = 0
        edited_skipped: list[str] = []
        app_skipped: list[str] = []
        errors: list[str] = []

        for category_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            tag_name = category_dir.name
            for card_path in sorted(category_dir.glob('*.md')):
                if 'インデックス' in card_path.name:
                    continue
                try:
                    parsed = parse_card(card_path.read_text(encoding='utf-8'))
                except CardParseError as exc:
                    errors.append(f'{card_path.name}: {exc}')
                    skipped += 1
                    continue

                if options['dry_run']:
                    self.stdout.write(
                        f'[dry-run] Q{parsed["number"]:02d} {title_from_filename(card_path)} '
                        f'({tag_name}, links={len(parsed["links"])})'
                    )
                    continue

                # アプリ内で作成したカードは、フラグに関係なく vault で上書きしない
                app_card = Question.objects.filter(
                    owner=owner, number=parsed['number'], source=Question.SOURCE_APP
                ).first()
                if app_card is not None:
                    app_skipped.append(f'Q{parsed["number"]:02d} {app_card.title}')
                    skipped += 1
                    continue

                # アプリ内で編集済みのカードは vault で上書きしない（明示フラグ時を除く）
                if not options['overwrite_edited']:
                    existing = Question.objects.filter(
                        owner=owner, number=parsed['number'], locally_edited_at__isnull=False
                    ).first()
                    if existing is not None:
                        edited_skipped.append(f'Q{parsed["number"]:02d} {existing.title}')
                        skipped += 1
                        continue

                with transaction.atomic():
                    tag, _ = Tag.objects.get_or_create(owner=owner, name=tag_name)
                    # source は vault 固定。アプリ内作成カードの番号帯と既存の app 行は上で除外済み
                    question, was_created = Question.objects.update_or_create(
                        owner=owner,
                        number=parsed['number'],
                        defaults={
                            'title': title_from_filename(card_path),
                            'question_text': parsed['question_text'],
                            'hint_text': parsed['hint_text'],
                            'answer_text': parsed['answer_text'],
                            'explanation_text': parsed['explanation_text'],
                            'source_file': str(card_path.relative_to(root)),
                            'source': Question.SOURCE_VAULT,
                            'locally_edited_at': None,
                        },
                    )
                    question.tags.set([tag])
                    question.links.all().delete()
                    QuestionLink.objects.bulk_create(
                        QuestionLink(
                            question=question,
                            url=link['url'],
                            note=link['note'],
                            order=index,
                        )
                        for index, link in enumerate(parsed['links'])
                    )

                if was_created:
                    created += 1
                else:
                    updated += 1

        for error in errors:
            self.stderr.write(self.style.WARNING(error))
        for name in edited_skipped:
            self.stderr.write(
                self.style.WARNING(
                    f'{name}: アプリ内編集済みのためスキップ（--overwrite-edited で上書き可）'
                )
            )
        for name in app_skipped:
            self.stderr.write(
                self.style.WARNING(f'{name}: アプリ内で作成したカードのため上書きせずスキップ')
            )
        self.stdout.write(
            self.style.SUCCESS(
                f'import_cards: created={created} updated={updated} skipped={skipped}'
            )
        )
