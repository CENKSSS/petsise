"""Yapay görüntülerle mantık testleri. Gerçek doğruluk Test ekranında, gerçek şişeyle ölçülür."""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kapak.analyzer import Analyzer, Measurement
from kapak.calibration import Calibration, Limits, fit_limits
from kapak.camera import LatestFrame
from kapak.decision import BottleCounter, Decision, State, Voter, classify
from kapak.scene import CAP_ROI, NECK_ROI, render
from kapak.storage import Storage


def rng(seed=0):
    return np.random.default_rng(seed)


@pytest.fixture
def cal():
    return Calibration(CAP_ROI, NECK_ROI, render("bos", rng=rng(1)), render("kapali", rng=rng(2)))


def still(analyzer, state, seed=3, **kw):
    """Aynı sahneyi iki kez ölçer; ikincisinde hareket yoktur."""
    r = rng(seed)
    analyzer.measure(render(state, rng=r, **kw))
    return analyzer.measure(render(state, rng=r, **kw))


@pytest.mark.parametrize("scene, expected", [
    ("kapali", State.KAPALI), ("yarim", State.YARIM), ("egik", State.YARIM),
    ("acik", State.ACIK), ("bos", State.SISE_YOK),
])
@pytest.mark.parametrize("shift", [(0, 0), (3, -2), (-6, 5)])
def test_states_with_shift(cal, scene, expected, shift):
    d = classify(still(Analyzer(cal), scene, shift=shift), cal.limits)
    assert d.state is expected, d


@pytest.mark.parametrize("light", [0.88, 1.08])
@pytest.mark.parametrize("scene, expected", [("kapali", State.KAPALI), ("yarim", State.YARIM),
                                             ("acik", State.ACIK)])
def test_small_light_change(cal, light, scene, expected):
    assert classify(still(Analyzer(cal), scene, light=light), cal.limits).state is expected


def test_white_cap_works():
    white = dict(cap_bgr=(250, 250, 250))
    dark = lambda img: np.where(img > 205, 40, img).astype(np.uint8)
    empty = dark(render("bos", rng=rng(1)))
    # beyaz kapak, koyu arka plan: kapak renksiz olsa da parlaklıkla ayrılmalı
    def scene(s):
        base = render(s, rng=rng(4), **white)
        back = render("bos", rng=rng(4))
        same = np.abs(base.astype(int) - back.astype(int)).max(axis=2, keepdims=True) < 6
        return np.where(same, 40, base).astype(np.uint8)
    c = Calibration(CAP_ROI, NECK_ROI, np.full_like(empty, 40), scene("kapali"))
    a = Analyzer(c)
    for s, expected in (("kapali", State.KAPALI), ("yarim", State.YARIM), ("acik", State.ACIK)):
        a.measure(scene(s))
        assert classify(a.measure(scene(s)), c.limits).state is expected


def test_lift_is_measured_in_pixels(cal):
    a = Analyzer(cal)
    for lift in (3, 7, 14):
        assert still(a, "yarim", lift=lift).lift == pytest.approx(lift, abs=1.0)


def test_motion_and_dark(cal):
    a = Analyzer(cal)
    a.measure(render("bos", rng=rng()))
    assert classify(a.measure(render("kapali", rng=rng())), cal.limits).state is State.BEKLENIYOR
    assert classify(still(a, "kapali", light=0.1), cal.limits).state is State.BELIRSIZ


def test_unsure_is_never_closed():
    base = dict(motion=0, brightness=120, presence=1, neck_score=0.9, cap_ratio=1)
    for lift in np.arange(4.55, 12, 0.05):
        assert classify(Measurement(**base, lift=float(lift)), Limits()).state is not State.KAPALI
    assert classify(Measurement(**{**base, "neck_score": 0.3}), Limits()).state is State.BELIRSIZ


def test_voter_needs_five_of_seven():
    v = Voter()
    for _ in range(7):
        v.add(Decision(State.KAPALI))
    for _ in range(4):
        assert v.add(Decision(State.YARIM)).state is State.KAPALI
    assert v.add(Decision(State.YARIM)).state is State.YARIM


def test_bottle_counted_once():
    c = BottleCounter()
    seq = [State.SISE_YOK, State.BEKLENIYOR] + [State.KAPALI] * 50 + [State.BEKLENIYOR, State.KAPALI] \
        + [State.BEKLENIYOR, State.ACIK, State.SISE_YOK, State.BEKLENIYOR, State.ACIK]
    events = [e[0] for i, s in enumerate(seq) if (e := c.update(s, i / 30))]
    assert events == ["yeni", "degisti", "yeni"]


def test_decision_time_starts_at_last_motion():
    c = BottleCounter()
    c.update(State.SISE_YOK, 1.0, moving=True)
    c.update(State.SISE_YOK, 1.1)
    assert c.update(State.KAPALI, 1.2) == ("yeni", pytest.approx(0.2))


def test_limits_from_samples(cal):
    a = Analyzer(cal)
    closed = [still(a, "kapali", seed=i, shift=(i % 3 - 1, 0)) for i in range(5)]
    half = [still(a, "yarim", seed=i, lift=7 + i) for i in range(3)] + [still(a, "egik", seed=9)]
    opened = [still(a, "acik", seed=i) for i in range(3)]
    report = fit_limits(closed, half, opened)
    assert report.ok
    assert 1 < report.limits.lift < 7
    # yarım ile kapalı aynı görünüyorsa program bunu söylemeli
    assert not fit_limits(closed, closed, opened).ok


def test_latest_frame_drops_old():
    box = LatestFrame()
    for i in range(5):
        box.put(np.full((2, 2), i))
    frame = box.wait_newer(0)
    assert frame.image[0, 0] == 4 and frame.seq == 5
    assert box.wait_newer(5, timeout=0.01) is None


def test_calibration_and_storage_in_turkish_path(tmp_path, cal):
    folder = tmp_path / "Arası Ödev ğüşıİ"
    Analyzer(cal)
    cal.save(folder / "ayar")
    again = Calibration.load(folder / "ayar")
    assert again.cap_roi == cal.cap_roi and np.array_equal(again.closed, cal.closed)

    st = Storage(folder)
    m = Measurement(0, 120, 1, 1, cap_ratio=1, lift=8.5)
    st.add_check("a", State.KAPALI, 0.9, m, 250, cal.closed[:50, :50])
    st.update_check(State.YARIM, 0.8, m, 260, cal.closed[:50, :50])
    st.add_check("a", State.ACIK, 0.9, m, 240, cal.closed[:50, :50])
    st.add_test("deneme", State.YARIM, State.KAPALI, m, cal.closed[:50, :50])
    st.flush()
    rows = st.checks()
    assert [r["sonuc"] for r in rows] == ["AÇIK", "YARIM"]
    assert (folder / "fotograflar" / rows[0]["foto"]).exists()
    st.export_csv("kontroller", tmp_path / "c.csv")
    with open(tmp_path / "c.csv", encoding="utf-8-sig") as f:
        assert len(list(csv.DictReader(f, delimiter=";"))) == 2
    assert st.tests("deneme")[0]["dogru"] == "YARIM"
    st.close()
