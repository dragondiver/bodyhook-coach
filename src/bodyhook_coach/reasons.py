"""The text of each reason code of the scores and of a day, in the gettext catalog.

A score gives a reason code (docs/scores/). `reason_text` gives the text for that code in a
language. The texts say what is missing and what the user can do. They make no health claim.
"""

from .i18n import N_, translate
from .scores import day, recovery, sleep_score, strain

# Translators: Text for the reason code no_sleep in a score result of the coach. There is no main
# sleep for the day, so there is no sleep score and no recovery for that day.
MSG_NO_SLEEP = N_("There is no main sleep for this day.")

# Translators: Text for the reason code no_stages in a sleep score result of the coach. The device
# or app that recorded the sleep does not give the sleep stages (for example deep sleep).
MSG_NO_STAGES = N_("The source of the sleep data gives no sleep stages.")

# Translators: Text for the reason code no_awake_samples in a sleep score result of the coach. The
# device or app that recorded the sleep cannot record the time awake, so there is no number.
MSG_NO_AWAKE_SAMPLES = N_(
    "The source of the sleep data cannot record the time awake, so there is no efficiency and no number."
)

# Translators: Text for the reason code no_regularity in a sleep score result of the coach. Too few
# of the last nights have a time at which the sleep began.
MSG_NO_REGULARITY = N_(
    "The regularity is missing, because too few of the last nights have a time at which the sleep began."
)

# Translators: Text for the reason code sleep_truncated in a sleep score result of the coach. The
# main sleep may be cut off at the start, because it may begin before the data that the coach read.
MSG_SLEEP_TRUNCATED = N_(
    "The main sleep can begin before the data that the coach read, so there is no number."
)

# Translators: Text for the reason code no_baseline in a recovery result of the coach. The baseline
# is the user's own earlier nights, and it does not have enough of them. %(available)d is the
# number of nights with a value in the baseline. %(required)d is the number of nights necessary.
MSG_NO_BASELINE = N_(
    "The baseline does not have enough nights. Nights available: %(available)d. "
    "Nights necessary: %(required)d."
)

# Translators: Text for the reason code too_few_nights in a recovery result of the coach. Too few of
# the last 7 nights have a value. %(available)d is the number of those nights with a value.
# %(required)d is the number of nights necessary.
MSG_TOO_FEW_NIGHTS = N_(
    "Too few of the last 7 nights have a value. Nights available: %(available)d. "
    "Nights necessary: %(required)d."
)

# Translators: Text for the reason code no_heartbeat_series in a recovery result of the coach. A
# heartbeat series is a short recording of the time of each heartbeat. A night needs at least two usable
# series for its heart rate variability. No night has enough, so the recovery number uses the
# sleeping heart rate only.
MSG_NO_HEARTBEAT_SERIES = N_(
    "No night has enough heartbeat series, so the number uses the sleeping heart rate only."
)

# Translators: Text for the reason code no_sleeping_heart_rate in a recovery result of the coach. No
# night has a mean heart rate during sleep, so the recovery number uses the heart rate variability
# only.
MSG_NO_SLEEPING_HEART_RATE = N_(
    "No night has a sleeping heart rate, so the number uses the heart rate variability only."
)

# Translators: Text for the reason code no_baseline_variation in a recovery result of the coach. All
# nights of the baseline (the user's own earlier nights) have the same value, so the coach cannot
# say how far the last nights are from the normal range.
MSG_NO_BASELINE_VARIATION = N_(
    "All nights in the baseline have the same value, so the coach cannot calculate the distance to the "
    "normal range."
)

# Translators: Text for the reason code workout_without_heart_rate in a strain result of the coach.
# A workout of the day has no heart rate data, so this workout adds nothing to the strain.
MSG_WORKOUT_WITHOUT_HEART_RATE = N_("A workout has no heart rate, so its part of the strain is missing.")

# Translators: Text for the reason code no_max_heart_rate in a strain result of the coach. The
# coach does not know the maximum heart rate. Keep max_heart_rate and year_of_birth, they are the
# names of fields in the profile file.
MSG_NO_MAX_HEART_RATE = N_(
    "The maximum heart rate is not known. Set max_heart_rate or year_of_birth in the profile."
)

# Translators: Text for the reason code no_resting_heart_rate in a strain result of the coach. The
# coach does not know the resting heart rate. Keep resting_heart_rate, it is the name of a field in
# the profile file.
MSG_NO_RESTING_HEART_RATE = N_(
    "The resting heart rate is not known, because there is no baseline of the sleeping heart rate. "
    "You can set resting_heart_rate in the profile."
)

# Translators: Text for the reason code no_sex in a strain result of the coach. The profile file
# has no sex, and the formula of the strain needs it. Keep sex, it is the name of a field in the
# profile file.
MSG_NO_SEX = N_("There is no strain without the sex. Set sex in the profile.")

# Translators: Text for the reason code heart_rate_range_invalid in a strain result of the coach.
# The resting heart rate is equal to or higher than the maximum heart rate, so there is no strain.
# The resting heart rate comes from the baseline (the user's own earlier nights) or from the profile
# file. Keep max_heart_rate, resting_heart_rate and year_of_birth, they are names of fields in the
# profile file.
MSG_HEART_RATE_RANGE_INVALID = N_(
    "The resting heart rate is not lower than the maximum heart rate, so there is no strain. The "
    "resting heart rate comes from the baseline of the sleeping heart rate or, without a baseline, "
    "from resting_heart_rate in the profile. Check these values and max_heart_rate and year_of_birth "
    "in the profile."
)

# Translators: Text for the reason code day_not_complete in a result of the coach. Either the
# iPhone app did not send data after the end of this day, or data that it sent still waits for
# processing in the coach. The scores of the day can change.
MSG_DAY_NOT_COMPLETE = N_(
    "The coach does not have all data for this day yet, or some data still waits for processing. "
    "The numbers are an interim state."
)

# The recovery and the sleep score share the code `no_sleep`.
REASON_TEXTS = {
    sleep_score.NO_SLEEP: MSG_NO_SLEEP,
    sleep_score.NO_STAGES: MSG_NO_STAGES,
    sleep_score.NO_AWAKE_SAMPLES: MSG_NO_AWAKE_SAMPLES,
    sleep_score.NO_REGULARITY: MSG_NO_REGULARITY,
    sleep_score.SLEEP_TRUNCATED: MSG_SLEEP_TRUNCATED,
    recovery.NO_BASELINE: MSG_NO_BASELINE,
    recovery.TOO_FEW_NIGHTS: MSG_TOO_FEW_NIGHTS,
    recovery.NO_HEARTBEAT_SERIES: MSG_NO_HEARTBEAT_SERIES,
    recovery.NO_SLEEPING_HEART_RATE: MSG_NO_SLEEPING_HEART_RATE,
    recovery.NO_BASELINE_VARIATION: MSG_NO_BASELINE_VARIATION,
    strain.WORKOUT_WITHOUT_HEART_RATE: MSG_WORKOUT_WITHOUT_HEART_RATE,
    strain.NO_MAX_HEART_RATE: MSG_NO_MAX_HEART_RATE,
    strain.NO_RESTING_HEART_RATE: MSG_NO_RESTING_HEART_RATE,
    strain.NO_SEX: MSG_NO_SEX,
    strain.HEART_RATE_RANGE_INVALID: MSG_HEART_RATE_RANGE_INVALID,
    day.DAY_NOT_COMPLETE: MSG_DAY_NOT_COMPLETE,
}


def reason_text(code: str, language: str, **values: int) -> str:
    """The text of a reason code in `language`.

    `no_baseline` and `too_few_nights` need `available` and `required`. A missing value is a
    KeyError, so that no text with an open placeholder reaches a user. Other codes ignore values.
    """
    return translate(language, REASON_TEXTS[code]) % values
