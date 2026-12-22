# Sleep

[Deutsch](sleep.de.md)

Status: draft. Decided: the score has a number from 0 to 100, and steps 1 to 5 give its calculation. The rule for the main sleep (the source is selected for each block) is decided. The reason codes and the hint `sleep_truncated` are proposed. The [overview](README.md) explains the marks "Source" and "Convention".

Sleep rates the main sleep of a night against published thresholds for adults. It uses three parts: duration, efficiency and regularity. The sleep stages are in the result as measurements, but they do not change the number.

## Inputs

| Sample type | Use |
|---|---|
| `sleep` | Main sleep, with the stages `awake`, `asleep_unspecified`, `asleep_core`, `asleep_deep`, `asleep_rem` |

The [overview](README.md#main-sleep) says how the coach finds the main sleep. The coach does not use `in_bed` samples, because not each source writes them.

## Measurements

| Measurement | Calculation |
|---|---|
| Sleep duration | Sum of all `asleep_*` samples in the main sleep |
| Sleep onset | Start of the first `asleep_*` sample of the main sleep |
| Time awake after sleep onset | Sum of all `awake` samples in the main sleep that start after the sleep onset |
| Sleep efficiency | Sleep duration / (sleep duration + time awake after sleep onset). A source that writes stages and no `awake` sample has a time awake of 0 and an efficiency of 100 % (step 2). |
| Long awakenings | Number of `awake` samples after the sleep onset that are longer than 5 minutes |
| Stages | Minutes and share of core, deep and REM sleep |

## Steps

### 1. Duration

The target is 7 to 9 hours for adults and 7 to 8 hours for older adults (Hirshkowitz 2015). A later report of the same foundation uses "adults" for 26 to 64 years and "older adults" for 65 years or more (Ohayon 2017). A second consensus statement recommends 7 or more hours for adults from 18 to 60 years. It says that it is uncertain if more than 9 hours are a risk to health (Watson 2015). The user can set a different target in the profile.

Part for duration = 100 × sleep duration / lower limit of the target, with a maximum of 100. A sleep duration above the upper limit does not decrease the part.

Mark: Source for the target. The formula is a convention.

### 2. Efficiency

A sleep efficiency of 85 % or more shows good sleep quality at each age. For adults, 74 % or less does not show good sleep quality (Ohayon 2017).

Part for efficiency = 100 at 85 % or more, 0 at 74 % or less, and a straight line between the two values.

Mark: Source for the two thresholds. The straight line is a convention.

A night can have no `awake` sample. Two cases are possible:

- The source wrote at least one `asleep_core`, `asleep_deep` or `asleep_rem` sample in the main sleep. A source that writes stages can also find the time awake. The time awake after sleep onset is 0 minutes, the efficiency is 100 %, and the night gets its number like each other night.
- The source wrote only `asleep_unspecified` samples. This source cannot find the time awake. The efficiency is not known, and the night has no number (reason code `no_awake_samples`). The coach still gives the duration, the regularity and the other measurements.

Mark: Convention. The result says if a night has an `awake` sample (`has_awake_samples`) and if the source can find the time awake (`can_measure_awake`), so a user can tell a measured 100 % from an assumed 100 %. A watch finds only a part of the time awake (29 to 52 % in Schyvens 2025), so an efficiency of 100 % can be too high.

The same study gives thresholds for two more measurements. The result shows them, but they do not change the number, because they measure nearly the same as the efficiency:

- Time awake after sleep onset: 20 minutes or less shows good sleep quality.
- Long awakenings: 1 or less shows good sleep quality, 2 or less for adults of 65 years or more.

### 3. Regularity

Regularity is the standard deviation of the sleep onset in the last 7 nights. It needs a minimum of 5 nights. The coach uses the clock time of the sleep onset in the time zone of the user. A sleep onset at 00:30 is 60 minutes later than a sleep onset at 23:30.

A cohort study compared persons with a standard deviation of more than 90 minutes with persons with 30 minutes or less. The first group had approximately two times the risk of cardiovascular disease (hazard ratio 2.11, Huang 2020). An expert panel agreed that regular sleep times are important for health (Sletten 2023).

Part for regularity = 100 at 30 minutes or less, 0 at 90 minutes or more, and a straight line between the two values.

Mark: Source for the measurement and the two thresholds. The straight line and the minimum of 5 nights are conventions. With 7 nights or less, the standard deviation is too low, so the sleep looks more regular than it is (Fischer 2021). The coach uses 7 nights, as the cohort study did.

### 4. Number

Number = 0.5 × part for duration + 0.3 × part for efficiency + 0.2 × part for regularity.

If the regularity is missing, the number is 0.625 × part for duration + 0.375 × part for efficiency.

Mark: Convention. The project found no published, validated formula that puts sleep measurements of a watch into one number.

### 5. Sleep stages

The result gives the minutes and the share of each stage. The stages do not change the number.

Published thresholds are available. For adults, 21 to 30 % REM sleep and 16 to 20 % deep sleep show good sleep quality. 5 % or less deep sleep does not (Ohayon 2017). The coach does not use these thresholds, because a watch does not measure the stages accurately:

- An Apple Watch Series 8 correctly found 95 % or more of the time asleep, but it measured 43 minutes less deep sleep than the laboratory (Robbins 2024).
- One study used an Apple Watch Series 6 with an app of a different manufacturer. The app gives three states: awake, light sleep, and deep sleep together with REM sleep. The agreement with the laboratory was low (kappa 0.20, Miller 2022). This study did not test the stages that Apple calculates.
- In a study with six watches, the kappa for the stages was between 0.21 and 0.53 (Schyvens 2025).

## Missing data

| Condition | Result | Reason code (proposed) |
|---|---|---|
| No sleep samples on the day | No result | `no_sleep` |
| Source without stages (`asleep_unspecified` only) | Stages are missing, the number stays | `no_stages` |
| Source with stages (core, deep or REM) and without `awake` samples | Time awake 0, efficiency 100 %, the number stays | none |
| Source with `asleep_unspecified` only and without `awake` samples | Duration, regularity and the other measurements, no efficiency, no number | `no_awake_samples` |
| Less than 5 nights in the last 7 nights | Number without regularity | `no_regularity` |
| Proposed: the main sleep can start before the loaded samples (`truncated`) | The parts, no number | `sleep_truncated` |

The coach can calculate the number from the first night.

## Limits

- The published definition of sleep efficiency divides the sleep duration by the time in bed. Not each source records the time in bed. The coach uses the time from the sleep onset to the end of the main sleep. This time does not contain the time before the sleep onset. Thus the efficiency of the coach is higher than the efficiency of the definition.
- The coach cannot measure the time before sleep onset. The study has a threshold for it (Ohayon 2017), but the coach does not use it.
- Watches find sleep better than they find time awake. In one study, they correctly found 29 to 52 % of the time awake (Schyvens 2025). Thus the time awake after sleep onset can be too low.
- Naps do not change the number.
- A block of a watch counts against a longer block of another source only if it is at least half as long (rule: [scores overview](README.md#main-sleep)). The coach compares each pair of blocks and does not add up blocks. If a watch has two blocks that are each shorter than half of a phone block, the phone block counts, also when the two blocks of the watch together cover it.

## References

- Fischer D, Klerman EB, Phillips AJK. Measuring sleep regularity: theoretical properties and practical usage of existing metrics. Sleep. 2021;44:zsab103. [doi:10.1093/sleep/zsab103](https://doi.org/10.1093/sleep/zsab103) (full text)
- Hirshkowitz M, Whiton K, Albert SM, et al. National Sleep Foundation's sleep time duration recommendations: methodology and results summary. Sleep Health. 2015;1:40-43. [doi:10.1016/j.sleh.2014.12.010](https://doi.org/10.1016/j.sleh.2014.12.010) (full text)
- Huang T, Mariani S, Redline S. Sleep irregularity and risk of cardiovascular events. J Am Coll Cardiol. 2020;75:991-999. [doi:10.1016/j.jacc.2019.12.054](https://doi.org/10.1016/j.jacc.2019.12.054) (full text)
- Miller DJ, Sargent C, Roach GD. A validation of six wearable devices for estimating sleep, heart rate and heart rate variability in healthy adults. Sensors. 2022;22:6317. [doi:10.3390/s22166317](https://doi.org/10.3390/s22166317) (full text)
- Ohayon M, Wickwire EM, Hirshkowitz M, et al. National Sleep Foundation's sleep quality recommendations: first report. Sleep Health. 2017;3:6-19. [doi:10.1016/j.sleh.2016.11.006](https://doi.org/10.1016/j.sleh.2016.11.006) (full text)
- Robbins R, Weaver MD, Sullivan JP, et al. Accuracy of three commercial wearable devices for sleep tracking in healthy adults. Sensors. 2024;24:6532. [doi:10.3390/s24206532](https://doi.org/10.3390/s24206532) (full text)
- Schyvens AM, Peters B, Van Oost NC, et al. A performance validation of six commercial wrist-worn wearable sleep-tracking devices for sleep stage scoring compared to polysomnography. Sleep Adv. 2025;6:zpaf021. [doi:10.1093/sleepadvances/zpaf021](https://doi.org/10.1093/sleepadvances/zpaf021) (full text)
- Sletten TL, Weaver MD, Foster RG, et al. The importance of sleep regularity: a consensus statement of the National Sleep Foundation sleep timing and variability panel. Sleep Health. 2023;9:801-820. [doi:10.1016/j.sleh.2023.07.016](https://doi.org/10.1016/j.sleh.2023.07.016) (full text)
- Watson NF, Badr MS, Belenky G, et al. Recommended amount of sleep for a healthy adult: a joint consensus statement of the American Academy of Sleep Medicine and Sleep Research Society. Sleep. 2015;38:843. [doi:10.5665/sleep.4716](https://doi.org/10.5665/sleep.4716) (full text)
