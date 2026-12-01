"""Local chat-template/tokenizer identities govern the complete request budget."""

import pytest
from tokenizers import Tokenizer, models, pre_tokenizers
from transformers import PreTrainedTokenizerFast

from sentiment_system.bootstrap.context import generation_budget


@pytest.mark.parametrize("supports_system", [True, False])
def test_local_tokenizer_chat_template_counts_exactly_what_is_sent(tmp_path, supports_system):
    raw = Tokenizer(models.WordLevel({"[UNK]": 0, "hello": 1, "world": 2}, unk_token="[UNK]"))
    raw.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer = PreTrainedTokenizerFast(tokenizer_object=raw, unk_token="[UNK]", model_max_length=4096)
    tokenizer.chat_template = (
        (
            "{% if messages[0]['role'] == 'system' %}{{ raise_exception('system role unsupported') }}{% endif %}"
            if not supports_system
            else ""
        )
        + "{% for message in messages %}<start>{{ message['role'] }}:{{ message['content'] }}<end>{% endfor %}"
        + "{% if add_generation_prompt %}<start>assistant:{% endif %}"
    )
    tokenizer.save_pretrained(tmp_path)
    budget = generation_budget("cyfronet", "immutable-model-id", "https://provider.example", str(tmp_path), 8192)
    messages = budget.messages("hello", "world")
    expected = len(tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True))
    assert budget.count_chat("hello", "world") == expected
    assert budget.count_text("hello world") == 2
    assert budget.context_window == 4096
    assert budget.combine_system is not supports_system
    assert budget.measure("hello", "world", completion=500)["input_tokens"] == expected


def test_hosted_context_rejects_missing_actual_tokenizer():
    with pytest.raises(ValueError, match="CONTEXT_LLM_TOKENIZER"):
        generation_budget("cyfronet", "immutable-model-id", "https://provider.example", "", 8192)
