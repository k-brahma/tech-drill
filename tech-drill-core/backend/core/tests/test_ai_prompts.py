from unittest.mock import patch

from core.ai_prompts import load_prompt_template


def test_load_prompt_template_reads_and_strips_file_contents():
    with patch('pathlib.Path.read_text', return_value=' template body \n'):
        load_prompt_template.cache_clear()
        template = load_prompt_template('drill/example.txt')

    assert template == 'template body'


def test_load_prompt_template_uses_cache_for_same_relative_path():
    with patch('pathlib.Path.read_text', return_value='template body') as mock_read_text:
        load_prompt_template.cache_clear()
        first = load_prompt_template('drill/example.txt')
        second = load_prompt_template('drill/example.txt')

    assert first == second == 'template body'
    assert mock_read_text.call_count == 1
