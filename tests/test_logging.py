import logging

from core.logging_config import SecretRedactingFilter


def make_record(msg, args=None):
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, None)


def test_redacts_secret_in_message():
    f = SecretRedactingFilter(["sk-abcdefgh12345"])
    record = make_record("key is sk-abcdefgh12345")
    assert f.filter(record)
    assert "sk-abcdefgh12345" not in record.getMessage()
    assert "REDACTED" in record.getMessage()


def test_redacts_secret_in_args():
    f = SecretRedactingFilter(["sk-abcdefgh12345"])
    record = make_record("config: %s", ("sk-abcdefgh12345",))
    f.filter(record)
    assert "sk-abcdefgh12345" not in record.getMessage()


def test_leaves_normal_messages_untouched():
    f = SecretRedactingFilter(["sk-abcdefgh12345"])
    record = make_record("hello %s", ("world",))
    f.filter(record)
    assert record.getMessage() == "hello world"


def test_ignores_short_or_empty_secrets():
    f = SecretRedactingFilter(["", "abc"])
    record = make_record("abc def")
    f.filter(record)
    assert record.getMessage() == "abc def"
