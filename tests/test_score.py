from pathlib import Path

from claimaudit.score import score


def test_test_set_scores_full():
    assert score(Path(__file__).parent / "cases") == 0
