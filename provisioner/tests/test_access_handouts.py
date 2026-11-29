import random

from lab.access import terminal_qr, write_png
from lab.accounts import AccountStore
from lab.handouts import render_handouts


def test_terminal_qr_is_multiline_block():
    text = terminal_qr("http://10.0.0.5/")
    assert text.count("\n") > 10


def test_write_png_creates_file(tmp_path):
    path = tmp_path / "access.png"
    write_png("http://10.0.0.5/", path)
    assert path.read_bytes()[:4] == b"\x89PNG"


def test_handouts_contain_every_account_with_password_and_url():
    store = AccountStore({}, "lab.local", random.Random(1))
    html = render_handouts("http://10.0.0.5/", store.accounts())
    for acc in store.accounts():
        assert acc.email in html and acc.password in html
    assert html.count("http://10.0.0.5/") >= 10
    assert html.count("<svg") == 10
    # Every card tells students the order that avoids the "02 Chat on an un-indexed account" trap.
    assert html.count('run "01 Index" once, then open "02 Chat"') == len(store.accounts())


def test_handouts_escape_html_in_passwords():
    from lab.accounts import Account
    acc = Account("student01", "s@lab.local", '<b>&"')
    html = render_handouts("http://x/", [acc])
    assert "<b>" not in html and "&lt;b&gt;&amp;&quot;" in html


def test_handouts_list_page_urls_per_account():
    store = AccountStore({}, "lab.local", random.Random(1))
    html = render_handouts("http://10.0.0.5/", store.accounts())
    assert "http://10.0.0.5/webhook/student03/chunks" in html
    assert "http://10.0.0.5/webhook/tutor02/results" in html
    # Chunks/Results are webhook pages: executing the workflow in the n8n editor shows no page,
    # so each card tells students to open the URL in a browser (both pages, every account).
    assert html.count("Open in browser") == 2 * len(store.accounts())
