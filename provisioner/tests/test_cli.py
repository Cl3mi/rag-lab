import pytest

from lab.__main__ import build_parser


@pytest.mark.parametrize("argv, command", [
    (["setup"], "setup"),
    (["reset", "student01", "student02"], "reset"),
    (["reset", "--all"], "reset"),
    (["check", "--load"], "check"),
    (["check", "--rag"], "check"),
    (["access", "--url", "http://x/", "--png", "/state/access.png"], "access"),
    (["handouts"], "handouts"),
    (["revoke-keys"], "revoke-keys"),
])
def test_parser_accepts_commands(argv, command):
    assert build_parser().parse_args(argv).command == command


def test_reset_requires_names_or_all():
    args = build_parser().parse_args(["reset"])
    assert args.names == [] and args.all is False


def test_reset_without_names_returns_2(capsys):
    from lab.__main__ import main
    assert main(["reset"]) == 2


def test_reset_all_with_names_returns_2():
    from lab.__main__ import main
    assert main(["reset", "--all", "student01"]) == 2


def test_reset_unknown_name_lists_known_names(capsys):
    from lab.__main__ import main
    assert main(["reset", "nobody"]) == 2
    assert "student01" in capsys.readouterr().err


def test_reset_accepts_the_check_account_name(monkeypatch):
    from lab import __main__ as cli

    class Stop(Exception):
        pass

    def stop(*args, **kwargs):
        raise Stop  # validation passed and main moved on to settings

    monkeypatch.setattr(cli.Settings, "from_env", stop)
    with pytest.raises(Stop):
        cli.main(["reset", "ragcheck"])


def test_parser_accepts_rag_run():
    args = build_parser().parse_args(["rag-run", "ragcheck", "01 Index documents"])
    assert (args.account, args.workflow, args.trigger) == ("ragcheck", "01 Index documents", "Start")
