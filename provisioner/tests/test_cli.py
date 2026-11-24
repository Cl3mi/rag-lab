import pytest

from lab.__main__ import build_parser


@pytest.mark.parametrize("argv, command", [
    (["setup"], "setup"),
    (["reset", "student01", "student02"], "reset"),
    (["reset", "--all"], "reset"),
    (["check", "--load"], "check"),
    (["access", "--url", "http://x/", "--png", "/state/access.png"], "access"),
    (["handouts"], "handouts"),
    (["revoke-keys"], "revoke-keys"),
])
def test_parser_accepts_commands(argv, command):
    assert build_parser().parse_args(argv).command == command


def test_reset_requires_names_or_all():
    args = build_parser().parse_args(["reset"])
    assert args.names == [] and args.all is False
