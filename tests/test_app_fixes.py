from claimaudit import launcher

NAMES = {"j01-hard": {"j01-hard"}, "j10-normal": {"j10-normal"}, "j05-hard": {"j05-hard"}, "j05-hard-b": {"j05-hard-b"}, "normal": {"normal"}}


def test_a_named_claim_beats_the_selected_one():
    assert launcher.resolve_case("j01-hard", "Audit claim j10-normal", NAMES) == ("j10-normal", "")
    assert launcher.resolve_case("j01-hard", "Audit claim J05-HARD-B.", NAMES) == ("j05-hard-b", "")


def test_the_selected_claim_stays_when_nothing_else_is_named():
    for text in ("Tell me about this", "check the normal ward charges", "compare j10-normal and j05-hard"):
        assert launcher.resolve_case("j01-hard", text, NAMES) == ("j01-hard", "")


def test_an_unknown_claim_is_refused_instead_of_auditing_the_selected_one():
    assert "unknown case 'judge-hard'" in launcher.resolve_case("j01-hard", "Audit claim judge-hard", NAMES)[1]


def test_bill_preview_shows_the_parsed_rows():
    from claimaudit import server, webapi
    code, body = webapi.route_get("/api/bill-preview/sample-pdf-bill", "")
    d = server._case_dir("sample-pdf-bill")
    assert code == 200 and body["rows"] and body["review_id"] == server._review_id(d, server._parsed_pdf(d))
    assert webapi.route_get("/api/bill-preview/sample-normal", "")[0] == 404
