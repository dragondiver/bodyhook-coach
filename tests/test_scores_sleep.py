"""Day boundary, main sleep and sleep measurements. The data is invented."""

from datetime import UTC, date, datetime, timedelta

from bodyhook_coach.scores.day import day_bounds, workout_day
from bodyhook_coach.scores.sleep import (
    FORMULA_VERSION,
    SleepSample,
    Source,
    build_blocks,
    sleep_day,
)

BERLIN = "Europe/Berlin"
WATCH = Source("com.example.watch", "Watch0,0")
PHONE = Source("com.example.phone", "iPhone0,0")


def utc(day: int, hour: int, minute: int = 0, month: int = 1) -> datetime:
    return datetime(2030, month, day, hour, minute, tzinfo=UTC)


def s(
    start: datetime, minutes: int, stage: str = "asleep_core", source: Source = WATCH, tz: str | None = None
):
    return SleepSample(start, start + timedelta(minutes=minutes), stage, source, tz)


def night(start: datetime, source: Source = WATCH, tz: str | None = None) -> list[SleepSample]:
    """Eight hours: 30 min awake after onset in the middle."""
    return [
        s(start, 120, "asleep_core", source, tz),
        s(start + timedelta(minutes=120), 30, "awake", source, tz),
        s(start + timedelta(minutes=150), 90, "asleep_deep", source, tz),
        s(start + timedelta(minutes=240), 240, "asleep_rem", source, tz),
    ]


def test_plain_night():
    # 22:00 to 06:00 in Berlin (winter, UTC+1) = 21:00 to 05:00 UTC
    result = sleep_day(night(utc(14, 21)), date(2030, 1, 15), BERLIN)
    assert result.reason is None
    assert result.formula_version == FORMULA_VERSION
    main = result.main_sleep
    assert main.onset == utc(14, 21)
    assert main.duration_s == (120 + 90 + 240) * 60
    assert main.awake_after_onset_s == 30 * 60
    assert main.efficiency == 450 / 480
    assert main.long_awakenings == 1
    assert main.stages_s["asleep_core"] == 120 * 60
    assert main.stages_s["asleep_deep"] == 90 * 60
    assert main.stages_s["asleep_rem"] == 240 * 60
    assert main.stages_s["asleep_unspecified"] == 0
    assert result.naps == ()


def test_night_across_midnight_belongs_to_the_day_it_ends():
    samples = night(utc(14, 21))  # 22:00 on the 14th to 06:00 on the 15th, Berlin
    assert sleep_day(samples, date(2030, 1, 14), BERLIN).main_sleep is None
    assert sleep_day(samples, date(2030, 1, 14), BERLIN).reason == "no_sleep"
    assert sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep is not None


def test_watch_comes_before_other_sources():
    phone_longer = [s(utc(14, 20), 600, "asleep_unspecified", PHONE)]  # 10 hours
    watch = night(utc(14, 21))
    result = sleep_day(phone_longer + watch, date(2030, 1, 15), BERLIN)
    assert result.main_sleep.source == WATCH
    assert result.main_sleep.duration_s == 450 * 60
    # No watch samples on the day: the phone is used.
    assert sleep_day(phone_longer, date(2030, 1, 15), BERLIN).main_sleep.source == PHONE


def test_two_sources_are_not_added_up():
    result = sleep_day(night(utc(14, 21)) + night(utc(14, 21), PHONE), date(2030, 1, 15), BERLIN)
    assert result.main_sleep.duration_s == 450 * 60


def test_gap_of_59_minutes_joins_and_61_does_not():
    first = s(utc(14, 21), 120)
    joined = [first, s(utc(14, 21) + timedelta(minutes=120 + 59), 120)]
    assert len(build_blocks(joined)) == 1
    split = [first, s(utc(14, 21) + timedelta(minutes=120 + 61), 120)]
    assert len(build_blocks(split)) == 2
    # Exactly 60 minutes is not "less than 60 minutes".
    edge = [first, s(utc(14, 21) + timedelta(minutes=120 + 60), 120)]
    assert len(build_blocks(edge)) == 2


def test_awake_samples_join_blocks_and_count_in_the_gap():
    # asleep, 70 min awake, asleep: the awake sample bridges both gaps of 0 minutes.
    samples = [
        s(utc(14, 21), 120),
        s(utc(14, 23), 70, "awake"),
        s(utc(15, 0, 10), 120),
    ]
    assert len(build_blocks(samples)) == 1


def test_more_than_60_minutes_without_any_sample_makes_two_blocks_and_a_nap():
    morning = utc(14, 21) + timedelta(minutes=240 + 90)
    samples = [s(utc(14, 21), 240), s(morning, 120)]  # 4 h, 90 min gap, 2 h
    result = sleep_day(samples, date(2030, 1, 15), BERLIN)
    assert result.main_sleep.duration_s == 240 * 60
    assert len(result.naps) == 1
    assert result.naps[0].start == morning
    assert result.naps[0].asleep_s == 120 * 60


def test_longest_block_is_measured_from_first_start_to_last_end():
    # Block A: 3 h asleep. Block B: 2 h asleep, then 90 min awake, then 30 min asleep = 4 h span.
    a = [s(utc(14, 20), 180)]
    b_start = utc(14, 20) + timedelta(minutes=180 + 90)
    b = [
        s(b_start, 120),
        s(b_start + timedelta(minutes=120), 59, "awake"),
        s(b_start + timedelta(minutes=179), 30),
    ]
    result = sleep_day(a + b, date(2030, 1, 15), BERLIN)
    assert result.main_sleep.start == b_start
    assert [n.start for n in result.naps] == [utc(14, 20)]


def test_daytime_nap_is_listed_and_changes_nothing_else():
    alone = sleep_day(night(utc(14, 21)), date(2030, 1, 15), BERLIN)
    nap = s(utc(15, 12), 40)  # 13:00 Berlin
    with_nap = sleep_day(night(utc(14, 21)) + [nap], date(2030, 1, 15), BERLIN)
    assert with_nap.main_sleep == alone.main_sleep
    assert len(with_nap.naps) == 1
    assert with_nap.naps[0].asleep_s == 40 * 60


def test_in_bed_samples_are_ignored():
    samples = night(utc(14, 20)) + [s(utc(14, 19), 700, "in_bed")]
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.start == utc(14, 20)
    assert main.duration_s == 450 * 60
    # Only in_bed samples: no sleep.
    assert sleep_day([s(utc(14, 19), 700, "in_bed")], date(2030, 1, 15), BERLIN).reason == "no_sleep"


def test_sample_time_zone_decides_the_day_and_the_default_fills_in():
    # Ends 23:30 UTC on the 14th. In Berlin that is 00:30 on the 15th. In New York it is 18:30 on the 14th.
    samples = [s(utc(14, 21), 150, tz=None)]
    assert sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep is not None
    assert sleep_day(samples, date(2030, 1, 14), "America/New_York").main_sleep is not None
    with_zone = [s(utc(14, 21), 150, tz="America/New_York")]
    assert sleep_day(with_zone, date(2030, 1, 14), BERLIN).main_sleep is not None
    assert sleep_day(with_zone, date(2030, 1, 15), BERLIN).main_sleep is None
    # An unknown name falls back to the default.
    unknown = [s(utc(14, 21), 150, tz="Mars/Olympus")]
    assert sleep_day(unknown, date(2030, 1, 15), BERLIN).main_sleep is not None


def test_dst_change_night():
    # Berlin changes to summer time on 2030-03-31 at 02:00 (01:00 UTC). The night 30th to 31st
    # shows 9 hours on the clock for 8 hours of sleep: 22:30 CET to 07:30 CEST.
    start = datetime(2030, 3, 30, 21, 30, tzinfo=UTC)
    samples = [s(start, 480, tz=BERLIN)]
    assert sleep_day(samples, date(2030, 3, 31), BERLIN).main_sleep.duration_s == 480 * 60
    assert sleep_day(samples, date(2030, 3, 30), BERLIN).main_sleep is None
    first, end = day_bounds(date(2030, 3, 31), BERLIN)
    assert end - first == timedelta(hours=23)
    first, end = day_bounds(date(2030, 10, 27), BERLIN)
    assert end - first == timedelta(hours=25)


def test_no_sleep_samples_is_a_result_not_an_error():
    result = sleep_day([], date(2030, 1, 15), BERLIN)
    assert result.main_sleep is None
    assert result.naps == ()
    assert result.reason == "no_sleep"
    assert result.formula_version == FORMULA_VERSION


def test_awake_before_the_first_asleep_sample_does_not_count():
    samples = [s(utc(14, 21), 20, "awake")] + [
        s(utc(14, 21, 20), 120),
        s(utc(14, 23, 20), 10, "awake"),  # 10 minutes: counts, and it is a long awakening
        s(utc(14, 23, 30), 60),
        s(utc(15, 0, 30), 4, "awake"),  # 4 minutes: counts, but is not a long awakening
        s(utc(15, 0, 34), 60),
    ]
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.onset == utc(14, 21, 20)
    assert main.start == utc(14, 21)
    assert main.awake_after_onset_s == 14 * 60
    assert main.long_awakenings == 1
    assert main.efficiency == 240 / 254


def test_a_block_with_awake_samples_only_is_not_sleep():
    assert sleep_day([s(utc(14, 21), 90, "awake")], date(2030, 1, 15), BERLIN).reason == "no_sleep"


def test_workout_day_just_before_and_after_midnight():
    # Berlin in winter: 23:59 on the 14th is 22:59 UTC, 00:01 on the 15th is 23:01 UTC.
    assert workout_day(utc(14, 22, 59), None, BERLIN) == date(2030, 1, 14)
    assert workout_day(utc(14, 23, 1), None, BERLIN) == date(2030, 1, 15)
    # The zone of the sample wins over the default.
    assert workout_day(utc(14, 23, 1), "Asia/Tokyo", BERLIN) == date(2030, 1, 15)
    assert workout_day(utc(14, 14, 59), "Asia/Tokyo", BERLIN) == date(2030, 1, 14)
    assert workout_day(utc(14, 15, 1), "Asia/Tokyo", BERLIN) == date(2030, 1, 15)


def test_zero_length_samples_are_ignored_and_one_bad_block_does_not_abort_a_range():
    from bodyhook_coach.scores.sleep import sleep_days

    zero = [s(utc(14, 21), 0, "asleep_core")]
    assert build_blocks(zero) == []
    assert sleep_day(zero, date(2030, 1, 15), BERLIN).reason == "no_sleep"
    # A zero-length sample next to a real night changes nothing.
    mixed = night(utc(14, 21)) + [s(utc(14, 21), 0, "asleep_core"), s(utc(15, 3), 0, "awake")]
    assert sleep_day(mixed, date(2030, 1, 15), BERLIN).main_sleep.duration_s == 450 * 60
    days = sleep_days(zero + night(utc(15, 21)), date(2030, 1, 15), date(2030, 1, 16), BERLIN)
    assert [d.reason for d in days] == ["no_sleep", None]


def test_stages_without_awake_samples_give_zero_time_awake_and_efficiency_one():
    samples = [s(utc(14, 21), 480)]  # asleep_core only, no awake sample
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.has_awake_samples is False
    assert main.can_measure_awake is True
    assert main.awake_after_onset_s == 0
    assert main.efficiency == 1.0
    assert main.duration_s == 480 * 60


def test_unspecified_without_awake_samples_has_no_efficiency_but_the_other_measurements():
    samples = [s(utc(14, 21), 480, "asleep_unspecified")]
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.has_awake_samples is False
    assert main.can_measure_awake is False
    assert main.efficiency is None
    assert main.duration_s == 480 * 60
    assert main.onset == utc(14, 21)
    assert main.stages_s["asleep_unspecified"] == 480 * 60


def test_unspecified_plus_one_stage_sample_without_awake_samples_has_efficiency_one():
    samples = [s(utc(14, 21), 420, "asleep_unspecified"), s(utc(15, 4), 60, "asleep_rem")]
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.can_measure_awake is True
    assert main.efficiency == 1.0
    assert main.duration_s == 480 * 60


def test_unspecified_with_awake_samples_has_a_measured_efficiency():
    samples = [
        s(utc(14, 21), 220, "asleep_unspecified"),
        s(utc(15, 0, 40), 20, "awake"),
        s(utc(15, 1), 260, "asleep_unspecified"),
    ]
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.has_awake_samples is True and main.can_measure_awake is True
    assert main.efficiency == 480 / 500


def test_awake_sample_before_onset_sets_has_awake_but_efficiency_is_one():
    samples = [s(utc(14, 21), 10, "awake"), s(utc(14, 21, 10), 400)]
    main = sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep
    assert main.has_awake_samples is True
    assert main.awake_after_onset_s == 0
    assert main.efficiency == 1.0


def test_main_sleep_names_the_zone_that_decided_the_day():
    assert sleep_day(night(utc(14, 21)), date(2030, 1, 15), BERLIN).main_sleep.time_zone == BERLIN
    tokyo = night(utc(14, 14), tz="Asia/Tokyo")  # ends 22:00 UTC = 07:00 on the 15th in Tokyo
    assert sleep_day(tokyo, date(2030, 1, 15), BERLIN).main_sleep.time_zone == "Asia/Tokyo"
    unknown = night(utc(14, 21), tz="Mars/Olympus")
    assert sleep_day(unknown, date(2030, 1, 15), BERLIN).main_sleep.time_zone == BERLIN


def test_tie_between_blocks_of_equal_span_goes_to_the_later_block():
    early = [s(utc(14, 20), 180)]
    late = [s(utc(15, 0), 180)]  # 2 h gap, same span
    result = sleep_day(early + late, date(2030, 1, 15), BERLIN)
    assert result.main_sleep.start == utc(15, 0)
    assert [n.start for n in result.naps] == [utc(14, 20)]


def test_sleep_that_ends_exactly_at_local_midnight_belongs_to_the_new_day():
    # Berlin midnight on the 15th is 23:00 UTC on the 14th.
    samples = [s(utc(14, 17), 360)]  # 17:00 to 23:00 UTC
    assert sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep is not None
    assert sleep_day(samples, date(2030, 1, 14), BERLIN).main_sleep is None


def test_block_near_the_start_of_the_loaded_samples_is_marked_truncated():
    samples = night(utc(14, 21))
    near = utc(14, 20, 30)  # the block starts 30 minutes after the window
    assert sleep_day(samples, date(2030, 1, 15), BERLIN, near).main_sleep.truncated is True
    far = utc(14, 12)
    assert sleep_day(samples, date(2030, 1, 15), BERLIN, far).main_sleep.truncated is False
    assert sleep_day(samples, date(2030, 1, 15), BERLIN).main_sleep.truncated is False


# --- The source is selected for each block (docs/scores/README.md, "Main sleep") -----------------

OTHER_PHONE = Source("com.example.other", "iPhone1,1")
OTHER_WATCH = Source("com.example.watch2", "Watch1,1")
DAY15 = date(2030, 1, 15)


def test_a_watch_nap_does_not_replace_a_phone_night_that_the_watch_did_not_record():
    phone_night = night(utc(14, 21), PHONE)  # 22:00 to 06:00 Berlin
    watch_nap = [s(utc(15, 12), 40, "asleep_core", WATCH)]  # 13:00 Berlin, no overlap
    result = sleep_day(phone_night + watch_nap, DAY15, BERLIN)
    assert result.main_sleep.source == PHONE
    assert result.main_sleep.duration_s == 450 * 60
    assert [(n.start, n.asleep_s, n.source) for n in result.naps] == [(utc(15, 12), 40 * 60, WATCH)]


def test_overlapping_blocks_of_a_watch_and_a_phone_keep_the_watch_block():
    watch = night(utc(14, 21), WATCH)  # 21:00 to 05:00 UTC
    phone = [s(utc(14, 20), 600, "asleep_unspecified", PHONE)]  # 20:00 to 06:00 UTC, longer
    result = sleep_day(phone + watch, DAY15, BERLIN)
    assert result.main_sleep.source == WATCH
    assert result.main_sleep.duration_s == 450 * 60
    assert result.naps == ()  # the phone block is ignored, not a nap


def test_a_partly_overlapping_block_is_ignored_as_a_whole_and_not_cut():
    watch = [s(utc(14, 22), 180, "asleep_core", WATCH)]  # 22:00 to 01:00 UTC
    phone = [s(utc(14, 23), 300, "asleep_unspecified", PHONE)]  # 23:00 to 04:00 UTC, shares 120 min
    result = sleep_day(phone + watch, DAY15, BERLIN)
    assert result.main_sleep.source == WATCH and result.main_sleep.duration_s == 180 * 60
    assert result.naps == ()  # the 3 h after the watch block are not kept either


def test_blocks_that_only_touch_do_not_overlap():
    watch = [s(utc(14, 21), 120, "asleep_core", WATCH)]  # 21:00 to 23:00 UTC
    phone = [s(utc(14, 23), 240, "asleep_unspecified", PHONE)]  # 23:00 to 03:00 UTC
    # The gap of 0 minutes would join the two blocks if they had one source. They have two.
    result = sleep_day(watch + phone, DAY15, BERLIN)
    assert result.main_sleep.source == PHONE
    assert [(n.source, n.asleep_s) for n in result.naps] == [(WATCH, 120 * 60)]


def test_one_minute_of_shared_time_is_an_overlap():
    watch = [s(utc(14, 21), 121, "asleep_core", WATCH)]  # to 23:01
    phone = [s(utc(14, 23), 240, "asleep_unspecified", PHONE)]
    result = sleep_day(watch + phone, DAY15, BERLIN)
    assert result.main_sleep.source == WATCH and result.naps == ()


def test_samples_of_two_sources_10_minutes_apart_are_not_joined():
    watch = [s(utc(14, 21), 120, "asleep_core", WATCH)]  # to 23:00
    phone = [s(utc(14, 23) + timedelta(minutes=10), 120, "asleep_unspecified", PHONE)]
    result = sleep_day(watch + phone, DAY15, BERLIN)
    assert result.main_sleep.duration_s == 120 * 60  # not 240 minutes
    assert len(result.naps) == 1
    assert {result.main_sleep.source, result.naps[0].source} == {WATCH, PHONE}


def test_the_main_sleep_can_be_a_phone_block_when_it_is_longer_than_a_watch_block_without_overlap():
    watch = [s(utc(15, 12), 40, "asleep_core", WATCH)]
    phone = [s(utc(14, 21), 480, "asleep_unspecified", PHONE)]
    assert sleep_day(watch + phone, DAY15, BERLIN).main_sleep.source == PHONE
    # A watch block that is longer is the main sleep.
    longer_watch = [s(utc(15, 6), 600, "asleep_core", WATCH)]  # 06:00 to 16:00 UTC
    assert sleep_day(longer_watch + phone, DAY15, BERLIN).main_sleep.source == WATCH


def test_two_phones_that_overlap_keep_the_longer_block_then_the_name_order():
    longer = [s(utc(14, 21), 480, "asleep_unspecified", PHONE)]
    shorter = [s(utc(14, 22), 300, "asleep_unspecified", OTHER_PHONE)]
    assert sleep_day(longer + shorter, DAY15, BERLIN).main_sleep.source == PHONE
    assert sleep_day(shorter + longer, DAY15, BERLIN).main_sleep.source == PHONE
    # Equal blocks: the lower `bundle_id` wins.
    a = [s(utc(14, 21), 300, "asleep_unspecified", PHONE)]  # com.example.phone
    b = [s(utc(14, 21), 300, "asleep_unspecified", OTHER_PHONE)]  # com.example.other
    result = sleep_day(a + b, DAY15, BERLIN)
    assert result.main_sleep.source == OTHER_PHONE and result.naps == ()


def test_two_watches_that_overlap_keep_the_longer_block():
    longer = [s(utc(14, 21), 480, "asleep_core", OTHER_WATCH)]
    shorter = [s(utc(14, 22), 300, "asleep_core", WATCH)]
    result = sleep_day(shorter + longer, DAY15, BERLIN)
    assert result.main_sleep.source == OTHER_WATCH and result.naps == ()


def test_an_ignored_block_does_not_ignore_a_third_block():
    # Chain: the watch block ignores the longer phone block. The other phone block overlaps only
    # the ignored one, so it stays.
    watch = [s(utc(14, 21), 180, "asleep_core", WATCH)]  # 21:00 to 24:00, half of the phone block
    phone = [s(utc(14, 22), 360, "asleep_unspecified", PHONE)]  # 22:00 to 04:00, ignored
    other = [s(utc(15, 3), 60, "asleep_unspecified", OTHER_PHONE)]  # 03:00 to 04:00, inside `phone`
    result = sleep_day(watch + phone + other, DAY15, BERLIN)
    assert result.main_sleep.source == WATCH
    assert [(n.source, n.start) for n in result.naps] == [(OTHER_PHONE, utc(15, 3))]


def test_the_overlap_is_found_across_days():
    # The watch block ends on the 14th (Berlin), the phone block on the 15th. They share time.
    watch = [s(utc(14, 11), 690, "asleep_core", WATCH)]  # 11:00 to 22:30 UTC = 23:30 Berlin
    phone = [s(utc(14, 22), 360, "asleep_unspecified", PHONE)]  # 22:00 to 04:00 UTC
    assert sleep_day(watch + phone, DAY15, BERLIN).main_sleep is None
    assert sleep_day(watch + phone, date(2030, 1, 14), BERLIN).main_sleep.source == WATCH


# Watch against another source: a watch block counts only if it is at least half as long.


def _pick(*groups: list[SleepSample]) -> tuple:
    """Main sleep source and the nap sources, for every order of the groups."""
    import itertools

    results = set()
    for order in itertools.permutations(groups):
        samples = [x for g in order for x in g]
        # A second order inside each group, to test that the input order does not matter.
        for ordered in (samples, samples[::-1]):
            r = sleep_day(ordered, DAY15, BERLIN)
            results.add((r.main_sleep.source if r.main_sleep else None, tuple(n.source for n in r.naps)))
    assert len(results) == 1
    return results.pop()


def test_a_short_watch_block_does_not_replace_a_long_phone_block():
    watch = [s(utc(14, 21), 30, "asleep_core", WATCH)]  # 22:00 to 22:30 Berlin
    phone = [s(utc(14, 21, 15), 495, "asleep_unspecified", PHONE)]  # 22:15 to 06:30 Berlin
    main, naps = _pick(watch, phone)
    assert main == PHONE and naps == ()  # the watch block is ignored, not a nap


def test_a_watch_block_of_7_hours_wins_against_a_phone_block_of_8_hours():
    watch = [s(utc(14, 22), 420, "asleep_core", WATCH)]  # 23:00 to 06:00 Berlin
    phone = [s(utc(14, 21, 30), 480, "asleep_unspecified", PHONE)]  # 22:30 to 06:30 Berlin
    main, naps = _pick(watch, phone)
    assert main == WATCH and naps == ()


def test_a_watch_block_of_exactly_half_the_length_wins():
    watch = [s(utc(14, 22), 240, "asleep_core", WATCH)]  # 4 h
    phone = [s(utc(14, 21), 480, "asleep_unspecified", PHONE)]  # 8 h
    assert _pick(watch, phone) == (WATCH, ())


def test_a_watch_block_one_minute_below_half_the_length_loses():
    watch = [s(utc(14, 22), 239, "asleep_core", WATCH)]
    phone = [s(utc(14, 21), 480, "asleep_unspecified", PHONE)]
    assert _pick(watch, phone) == (PHONE, ())


def test_two_short_watch_blocks_do_not_replace_one_long_phone_block():
    phone = [s(utc(14, 19), 720, "asleep_unspecified", PHONE)]  # 12 h
    watches = [s(utc(14, 21), 60, "asleep_core", WATCH), s(utc(15, 3), 60, "asleep_core", WATCH)]
    assert _pick(phone, watches) == (PHONE, ())


def test_two_watch_blocks_that_are_each_below_half_lose_even_if_they_cover_the_phone_block():
    # Each block is 5 h, the phone block is 12 h. The sum is 10 h. The comparison is per pair.
    phone = [s(utc(14, 19), 720, "asleep_unspecified", PHONE)]
    watches = [s(utc(14, 19), 300, "asleep_core", WATCH), s(utc(15, 2), 300, "asleep_core", WATCH)]
    assert _pick(phone, watches) == (PHONE, ())


def test_two_watch_blocks_of_6_hours_win_against_a_phone_block_of_12_hours():
    phone = [s(utc(14, 19), 720, "asleep_unspecified", PHONE)]
    watches = [s(utc(14, 19), 360, "asleep_core", WATCH), s(utc(15, 2), 360, "asleep_core", WATCH)]
    main, naps = _pick(phone, watches)
    assert main == WATCH and naps == (WATCH,)


def test_the_half_rule_is_not_used_between_two_sources_that_are_not_watches():
    long_phone = [s(utc(14, 21), 480, "asleep_unspecified", PHONE)]
    short_phone = [s(utc(14, 22), 30, "asleep_unspecified", OTHER_PHONE)]  # far below half
    assert _pick(long_phone, short_phone) == (PHONE, ())
    # The lower `bundle_id` wins at equal length. It does not need half the length.
    other_long = [s(utc(14, 21), 480, "asleep_unspecified", OTHER_PHONE)]
    assert _pick(long_phone, other_long) == (OTHER_PHONE, ())


def test_two_watches_are_compared_by_length_only():
    longer = [s(utc(14, 21), 480, "asleep_core", OTHER_WATCH)]
    shorter = [s(utc(14, 22), 240, "asleep_core", WATCH)]  # exactly half, still loses
    assert _pick(longer, shorter) == (OTHER_WATCH, ())


def test_chain_of_three_sources_is_the_same_for_every_input_order():
    # The short watch block loses against the long phone block. The other phone block overlaps
    # only the ignored watch block, so it stays and is a nap.
    watch = [s(utc(14, 23), 60, "asleep_core", WATCH)]  # 23:00 to 24:00 UTC
    phone = [s(utc(14, 23, 30), 480, "asleep_unspecified", PHONE)]  # 23:30 to 07:30
    other = [s(utc(14, 23), 20, "asleep_unspecified", OTHER_PHONE)]  # 23:00 to 23:20, overlaps only watch
    main, naps = _pick(watch, phone, other)
    assert main == PHONE and naps == (OTHER_PHONE,)
    # A watch block of half the length wins, and the phone block is ignored. The other phone
    # block overlaps the watch block now, so it is ignored too.
    watch2 = [s(utc(14, 23), 240, "asleep_core", WATCH)]  # 23:00 to 03:00
    assert _pick(watch2, phone, other) == (WATCH, ())
