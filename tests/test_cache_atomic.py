import threading

from teardown_kit.contracts import Moment
from teardown_kit.providers.decide_moments import _save


def test_two_writers_on_one_cache_file_do_not_steal_the_temp_name(tmp_path):
    """The frame pass raced: two runs on one cache dir shared `<file>.tmp` and one renamed the other's file away
    (FileNotFoundError). The temp name is per writer now."""
    path = tmp_path / "m" / "c.json"
    m = Moment(id="x", file="f", url="u", kind="web_page", sha256="s", bank_sha="b")
    errors: list[Exception] = []

    def write():
        try:
            for _ in range(40):
                _save(path, m)
        except Exception as e:  # noqa: BLE001 - the test records what a second run would hit
            errors.append(e)

    threads = [threading.Thread(target=write) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert Moment.model_validate_json(path.read_text()).id == "x"
    assert not list(path.parent.glob("*.tmp"))  # no half file left behind
