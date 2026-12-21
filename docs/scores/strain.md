# Strain

[Deutsch](strain.de.md)

Status: draft. Decided: the score has a number from 0 to 100. Steps 1, 2, 4 and 6 are decided. The maximum heart rate comes from the profile or from the age, the resting heart rate is the sleeping heart rate of the baseline, only workouts count, and the number uses a fixed curve. Also decided (convention, 21.12.2026): the age, the profile without sex, the time of a heart rate value, the day without a workout, the day without heart rate, the last 28 days, and workouts that overlap. Everything else in this document is proposed and not decided. The [overview](README.md) explains the marks "Source" and "Convention".

Strain is the training load of a day. The coach calculates it from the heart rate during each workout, with the training impulse (TRIMP) of Banister.

## Inputs

| Sample type | Use |
|---|---|
| `workout` | Start, end and activity of each workout |
| `heart_rate` | Heart rate during the workout |
| Profile | Maximum heart rate or year of birth, sex |

## Steps

### 1. Maximum heart rate

1. If the profile contains a maximum heart rate, the coach uses it.
2. If not, the coach calculates 208 − 0.7 × age (Tanaka 2001). The result says that the value is an estimate.
3. The coach does not increase the value from the heart rate in workouts.
4. The age is the year of the day minus the year of birth. The data has no date of birth. If the year of birth is later than the year of the day, there is no estimate. Mark: Convention.

Mark: Source for the formula. A formula with age gives a value for the mean person. In a study with 3,320 persons, the standard error of a formula of this type was 10.8 beats per minute (Nes 2013). A measured value in the profile is better.

A wrong sample can show a heart rate that the user did not have. The project found no study with a rule that finds such samples safely. Thus the value stays the same until the user changes the profile. Mark: Convention.

### 2. Resting heart rate

The coach uses the mean sleeping heart rate of the baseline (see [recovery](recovery.md)). If there is no baseline, it uses a value from the profile.

Mark: Convention. The formula of Banister uses the resting heart rate. The papers that print the formula do not say how to measure it during daily life. The coach calculates the sleeping heart rate from the heart rate samples, so the value does not change when the user changes the device. The sleeping heart rate is not the same as the resting heart rate of a person who is awake. The difference is the same on each day, so the comparison of days stays correct.

Proposed: The baseline is the baseline of the day for which the coach calculates the strain. A night needs 30 sleeping heart rate samples, as in the recovery.

The sleeping heart rate of a night comes only from the source of the main sleep of that night, as in the recovery.

Proposed: The `heart_rate` samples inside a workout are not filtered by source. Step 3 gives the rule for them.

### 3. Training impulse of one workout

For each `heart_rate` sample in the workout:

- Fraction = (heart rate − resting heart rate) / (maximum heart rate − resting heart rate), with a minimum of 0 and a maximum of 1
- Minutes = time to the next sample, with a maximum of 5 minutes

TRIMP of the workout = sum of minutes × fraction × 0.64 × e^(1.92 × fraction)

Mark: Source. Three papers print this formula for men and give Banister as its origin (Ulmer 2019, Desgorces 2020, Crawford 2018). The factor with e increases with the heart rate in the same way as the lactate in the blood (Akubat 2011). The maximum of 5 minutes is a convention.

The coach uses the sex from the profile to select the formula.

If the profile has no sex, there is no result and the reason code is `no_sex`. The coach does not assume a sex. Mark: Convention. The two formulas are different. With the formula for men, the strain of a woman is too low: approximately 73 and not 84 for one hour at 60 % of the heart rate reserve.

For women, the coach uses 0.86 × e^(1.67 × fraction) as the last two factors. One paper prints the formula for men and for women and gives a book chapter of Banister from 1991 as its origin (Legall 2024). The project did not read the book chapter.

A heart rate value counts until the next value, for a maximum of 5 minutes. The last value counts until the end of the workout, also for a maximum of 5 minutes. Mark: Convention.

Proposed: A heart rate value counts if it is from the start (included) to the end (excluded) of the workout. A sample with `points` gives one value for each point, at the start of the sample plus the offset. A sample without `points` gives its average at its start. The coach uses the samples of all sources and sorts the values by time. If the resting heart rate is not lower than the maximum heart rate, the fraction is not defined. Then there is no result and the reason code is `heart_rate_range_invalid`.

### 4. Strain of the day

Strain of the day = sum of the TRIMP of all workouts that start on the day.

Mark: Convention. The coach does not count activity that is not in a workout. The papers that print the formula of Banister use it for single training sessions (Ulmer 2019, Desgorces 2020, Crawford 2018). The project found no study that uses it for a full day. A user who wants a walk in the strain must record the walk as a workout.

A day without a workout has strain 0 and number 0, and the coach needs no value from the profile for it. A day with workouts but without any heart rate has no strain value, because 0 would say that the user did not train. Mark: Convention.

Workouts that overlap: two apps can record the same workout. Without a rule, the strain of such a day is two times too high. If two workouts of different sources overlap in time, only one of them counts for the strain of the day:

1. The workout that has heart rate values that step 3 can use counts.
2. If both have such values, the longer workout counts.
3. Two workouts of the same source both count, also if they overlap.

The day of the workout that counts is still the day of its start. The result says how many workouts that start on the day were ignored as duplicates (`duplicates_ignored`). The 28 days of step 5 use the same rule. Mark: Convention. The heart rate comes from all sources (see step 3, proposed), so two overlapping workouts usually both have heart rate values. Then the longer workout counts.

These details are proposed and not decided:

- Two workouts overlap if they share time. Workouts that only touch do not overlap.
- If both workouts are equal, the earlier start decides, then the order of `bundle_id` and `product_type`.
- The coach tries the workouts in this order: with heart rate values first, then the longer workout, then the earlier start, then the order of the names. A workout is ignored if it overlaps a workout that counts and has a different source. An ignored workout does not ignore another workout. In a chain A–B–C, where A overlaps B and B overlaps C, B is ignored if A comes first. C then counts, because B does not count.

### 5. Rating

The coach compares the strain of the day with the days of the last 28 days. It also compares the sum of the last 7 days with the mean week of the last 28 days. These two comparisons only describe the load.

The last 28 days are the day and the 27 days before it. Mark: Convention.

Proposed: The last 7 days are the day and the 6 days before it. The mean week is the sum of the 28 days divided by 4. A day without a workout counts as 0. A day without a result is not in the numbers, and the result says how many days are missing. The coach gives these values and no label. Each of the 28 days uses its own baseline for the resting heart rate.

The coach does not use the ratio of the two values to predict an injury. A critical paper found no evidence that supports this use (Impellizzeri 2020).

Mark: Convention.

### 6. Number

Number = 100 × (1 − e^(−strain of the day / 100))

| Strain of the day (TRIMP) | Number |
|---|---|
| 17 | 16 |
| 73 | 52 |
| 167 | 81 |
| 300 | 95 |

Mark: Convention. The number is absolute: the same strain gives the same number for each day and each user. The curve becomes flatter for high values, so two hard workouts on one day stay on the scale. The divisor 100 puts one hour of training at 60 % of the heart rate reserve near the middle of the scale. The project found no peer-reviewed description of the strain scales that manufacturers use.

## Missing data

| Condition | Result | Reason code (proposed) |
|---|---|---|
| Workout without `heart_rate` samples | The workout has no TRIMP, the day is incomplete | `workout_without_heart_rate` |
| No maximum heart rate and no year of birth in the profile | No result | `no_max_heart_rate` |
| No baseline and no resting heart rate in the profile | No result | `no_resting_heart_rate` |
| Day without a workout | Strain is 0 | none |
| No sex in the profile | No result | `no_sex` |
| Proposed: Resting heart rate not lower than the maximum heart rate | No result | `heart_rate_range_invalid` |

Proposed: If more than one reason applies, the result lists all of them.

The coach can calculate strain from the first workout with heart rate, if a resting heart rate is available: from a baseline or from the profile.

## Limits

- A watch on the wrist measures the heart rate less accurately during strength training. In a meta-analysis, the difference between the watches and the reference was 7.3 beats per minute during resistance exercise, 4.6 during cycling and 0.5 on a treadmill. The difference on the treadmill was not statistically significant (Zhang 2020). The result for a strength workout has a hint. Proposed: The activities `traditional_strength_training` and `functional_strength_training` have the hint. The code of the hint is `strength_workout_heart_rate`.
- The rule for workouts that overlap also ignores a workout of another source that only overlaps by chance, for example a walk that a second app records during a ride. The coach does not compare the activities.
- If two overlapping workouts both have heart rate values, the longer workout counts. This also holds if its heart rate values cover only a small part of it. Then the strain is too low.
- A source that writes one heart rate sample every 2 minutes gives a less accurate TRIMP than a source that writes a sample every 5 seconds.
- A different method uses the effort that the athlete gives for a session, multiplied by the minutes (Foster 2001, as reported in Haddad 2017). A review of 36 studies found it valid and reliable (Haddad 2017). The coach does not use it in this version, because the user must enter the effort. Apple writes an estimated effort for some workouts. The project found no peer-reviewed study of this estimate.

## References

- Akubat I, Abt G. Intermittent exercise alters the heart rate-blood lactate relationship used for calculating the training impulse (TRIMP) in team sport players. J Sci Med Sport. 2011;14:249-253. [doi:10.1016/j.jsams.2010.12.003](https://doi.org/10.1016/j.jsams.2010.12.003) (abstract)
- Crawford DA, Drake NB, Carper MJ, DeBlauw J, Heinrich KM. Validity, reliability, and application of the session-RPE method for quantifying training loads during high intensity functional training. Sports. 2018;6:84. [doi:10.3390/sports6030084](https://doi.org/10.3390/sports6030084) (full text)
- Desgorces FD, Hourcade JC, Dubois R, Toussaint JF, Noirez P. Training load quantification of high intensity exercises: discrepancies between original and alternative methods. PLoS One. 2020;15:e0237027. [doi:10.1371/journal.pone.0237027](https://doi.org/10.1371/journal.pone.0237027) (full text)
- Foster C, Florhaug JA, Franklin J, et al. A new approach to monitoring exercise training. J Strength Cond Res. 2001;15:109-115. [PMID 11708692](https://pubmed.ncbi.nlm.nih.gov/11708692/) (abstract, formula as reported in Haddad 2017)
- Haddad M, Stylianides G, Djaoui L, Dellal A, Chamari K. Session-RPE method for training load monitoring: validity, ecological usefulness, and influencing factors. Front Neurosci. 2017;11:612. [doi:10.3389/fnins.2017.00612](https://doi.org/10.3389/fnins.2017.00612) (full text)
- Impellizzeri FM, Tenan MS, Kempton T, Novak A, Coutts AJ. Acute:chronic workload ratio: conceptual issues and fundamental pitfalls. Int J Sports Physiol Perform. 2020;15:907-913. [doi:10.1123/ijspp.2019-0864](https://doi.org/10.1123/ijspp.2019-0864) (abstract)
- Legall A, Gaston AF, Fruchart E. Validity of information integration based on subjective and physiological data from a real sports condition: application to the judgment of fatigue in sport. Front Sports Act Living. 2024. [doi:10.3389/fspor.2024.1338883](https://doi.org/10.3389/fspor.2024.1338883) (full text)
- Nes BM, Janszky I, Wisløff U, Støylen A, Karlsen T. Age-predicted maximal heart rate in healthy subjects: the HUNT Fitness Study. Scand J Med Sci Sports. 2013;23:697-704. [doi:10.1111/j.1600-0838.2012.01445.x](https://doi.org/10.1111/j.1600-0838.2012.01445.x) (abstract)
- Tanaka H, Monahan KD, Seals DR. Age-predicted maximal heart rate revisited. J Am Coll Cardiol. 2001;37:153-156. [doi:10.1016/S0735-1097(00)01054-8](https://doi.org/10.1016/S0735-1097(00)01054-8) (full text)
- Ulmer JG, Tomkinson GR, Short S, Short M, Fitzgerald JS. Test-retest reliability of TRIMP in collegiate ice hockey players. Biol Sport. 2019;36:191-194. [doi:10.5114/biolsport.2019.84670](https://doi.org/10.5114/biolsport.2019.84670) (full text)
- Zhang Y, Weaver RG, Armstrong B, Burkart S, Zhang S, Beets MW. Validity of wrist-worn photoplethysmography devices to measure heart rate: a systematic review and meta-analysis. J Sports Sci. 2020;38:2021-2034. [doi:10.1080/02640414.2020.1767348](https://doi.org/10.1080/02640414.2020.1767348) (abstract)
