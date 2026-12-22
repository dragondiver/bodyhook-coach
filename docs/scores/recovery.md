# Recovery

[Deutsch](recovery.de.md)

Status: draft. Decided: the score has a number from 0 to 100, 50 is the normal value of the user, and one standard deviation of the baseline is 50 points (step 7). The baseline is the 28 nights before the last 7 nights, with a minimum of 14 nights (step 5). Steps 1 to 8 are decided, with their small rules (convention, decided 21.12.2026). The reason codes are decided (22.12.2026). The [overview](README.md) explains the marks "Source" and "Convention".

Recovery compares two measurements from the main sleep with the baseline of the user: heart rate variability and sleeping heart rate. It does not compare the user with other persons.

## Why the coach compares with the baseline

Heart rate variability is very different between healthy persons, and it decreases with age. A study measured RMSSD in 84,772 adults with an electrocardiogram of 10 seconds at rest. For men from 25 to 29 years, RMSSD was between 10 ms and 173 ms (2nd to 98th percentile). The median for men was 42 ms at 25 to 29 years and 21 ms at 55 to 59 years (Tegegne 2020). Normal values from recordings of different length are not interchangeable (Shaffer 2017). The project found no normal values for 60-second recordings of a watch during sleep.

The training studies that this document uses compare each athlete with the baseline of that athlete (Vesterinen 2016, Javaloyes 2019).

## Inputs

| Sample type | Use |
|---|---|
| `heartbeat_series` | RMSSD |
| `heart_rate` | Sleeping heart rate |
| `sleep` | Main sleep |
| `respiratory_rate` | Hint only |
| `sleeping_wrist_temperature` | Hint only |

The coach does not use `resting_heart_rate`. The data format does not say how a source calculates this value, and two sources can calculate it differently. The coach calculates the sleeping heart rate from the raw samples, with the same method for each source.

## Steps

### 1. RMSSD of one heartbeat series

RMSSD is the root mean square of the differences between successive intervals of heartbeats (Shaffer 2017).

- The coach calculates no interval across a gap in the recording. This is a rule of the [data format](../format.md).
- It removes an interval that is less than 300 ms or more than 2000 ms. Mark: Convention.
- It removes an interval that is more than 20 % different from the interval before it. Mark: Convention. One study used the same threshold (Ribeiro 2018). A published method with a threshold that changes with time is available (Lipponen 2019). The project does not use it in this version.
- The coach compares each interval with the interval that the watch recorded before it. It does this also if the filter removed that interval. The difference of two intervals counts only if both intervals stay and are adjacent. Mark: Convention.

A watch records a series of approximately 60 seconds. For recordings at rest, RMSSD from 60 seconds agreed with RMSSD from 5 minutes in 23 athletes (Esco 2014). The project found no study for 60-second recordings at random times during sleep. Heart rate variability changes with the sleep stage (Bonnet 1997), so one series is not accurate.

### 2. Night value of RMSSD

The night value is the mean of the natural logarithm of RMSSD of all series in the main sleep. A night needs a minimum of 2 series.

Mark: the logarithm has a source (Plews 2012). The minimum of 2 series is a convention.

The coach uses only the heartbeat series of the source of the main sleep of that night. The source is the pair `bundle_id` and `product_type`, as for the main sleep. A night whose source has no series has no value, and the coach does not use the series of another source.

Mark: Convention. A night has one source for its main sleep. With two devices, values of different levels would go into one mean, and a value that two apps both write would count two times.

The source is selected for each block of sleep ([overview](README.md#main-sleep)). The main sleep can come from a source that writes no heartbeat series, for example an iPhone. Such a night has no HRV value. It counts for sleep and is missing in the mean of 7 nights for HRV.

### 3. Sleeping heart rate

The sleeping heart rate is the mean of all `heart_rate` samples in the main sleep. A night needs a minimum of 30 samples.

Mark: Convention.

The coach uses only the `heart_rate` samples of the source of the main sleep of that night. A night whose source has no heart rate samples has no value, and the coach does not use the samples of another source. The 30 samples are 30 samples of this one source.

### 4. Mean of 7 nights

The coach uses the mean of the night values of the last 7 nights. It needs a minimum of 5 nights with a value.

Mark: Source. The mean of a week was related to running performance (r = −0.76), the value of one day was not (r = −0.17), in 10 runners who had improved (Plews 2013). Three values for each week were sufficient in trained triathletes. For recreational runners, the same paper estimates approximately 5 values, because their values change more from day to day (Plews 2014). The coach uses the higher value, because most users are not trained athletes.

### 5. Normal range

The normal range is the mean of the baseline plus and minus 0.5 standard deviations of the night values in the baseline. The baseline is the 28 nights before the last 7 nights.

Mark: Source for the 4 weeks, the mean of 7 days and the 0.5 standard deviations (Vesterinen 2016; Javaloyes 2019, as reported in Manresa-Rocamora 2021). These studies used a fixed period of 4 weeks and calculated it again one time during the study. The coach moves the period each day. Vesterinen 2016 used RMSSD without the logarithm, from a recording of 4 minutes in the morning. It is not known which of the two is better (Manresa-Rocamora 2021). The minimum of 14 nights is a convention.

The standard deviation is the sample standard deviation (n − 1). Mark: Convention.

### 6. Rating

The coach gives one rating for RMSSD and one for the sleeping heart rate: below, in or above the normal range.

### 7. Number

1. For each of the two measurements: z = (mean of 7 nights − mean of the baseline) / standard deviation of the baseline.
2. For the sleeping heart rate, the coach changes the sign of z. A lower sleeping heart rate gives a higher number.
3. The coach calculates the mean of the two z values. If one measurement is missing, it uses the other measurement and adds a reason code.
4. Number = 50 + 50 × z, with a minimum of 0 and a maximum of 100.

If the standard deviation of the baseline is 0, the measurement has no z value and is not part of the number. Mark: Convention.

Mark: Convention. 50 is the normal value of the user. One standard deviation of the baseline is 50 points, so the normal range of one measurement is from 25 to 75. The mean of 7 nights changes less than the value of one night. With fewer points for each standard deviation, the number stays near 50 in almost every week. The number can be different from the two ratings, because it uses the mean of the two z values. The two measurements have equal weight because no study gives a weight.

### 8. Hints

The coach gives a hint if the respiratory rate or the wrist temperature of a night is more than 2 standard deviations away from the mean of the baseline. These values do not change the number. Each of them comes only from the source of the main sleep of that night, as in steps 2 and 3.

Mark: studies support a change from the personal baseline as a sign of illness (Miller 2020 for respiratory rate, Smarr 2020 for temperature). The threshold of 2 standard deviations is a convention. The project found no published formula that puts these values into a recovery score.

## Missing data

| Condition | Result | Reason code |
|---|---|---|
| Less than 14 nights in the baseline | Measurements only, no rating, no number | `no_baseline` |
| Less than 5 nights with a value in the last 7 nights | No rating, no number | `too_few_nights` |
| No night in 35 nights has 2 usable heartbeat series, sleeping heart rate is available | Number from the sleeping heart rate only | `no_heartbeat_series` |
| No main sleep on the day | No result for the day | `no_sleep` |
| No sleeping heart rate in 35 nights, heartbeat series are available | Number from the RMSSD only | `no_sleeping_heart_rate` |
| The standard deviation of the baseline is 0 | The measurement has no z value and is not part of the number. If no other measurement gives a z value: no number. | `no_baseline_variation` |

With `no_baseline`, the coach says how many nights are available and how many it needs.

## Limits

- Training that follows heart rate variability gave only a small advantage over a fixed plan in a meta-analysis, and the difference was not statistically significant (Manresa-Rocamora 2021).
- Overload of 2 weeks or less increased the resting heart rate by approximately 4.5 beats per minute in a meta-analysis. Longer overload did not change it. The changes can be smaller than the normal change from day to day. The studies measured the heart rate of persons who were awake and lay on their back, not during sleep (Bosquet 2008).
- An Apple Watch measured a different SDNN than a chest strap, with a mean absolute percentage error of 29 %. The measurements were recordings of 5 minutes in the morning with the user awake, not samples during sleep (O'Grady 2024).
- A different watch can give a different level. After a change of the watch, the baseline starts again.

## References

- Bonnet MH, Arand DL. Heart rate variability: sleep stage, time of night, and arousal influences. Electroencephalogr Clin Neurophysiol. 1997. [doi:10.1016/S0921-884X(96)96070-1](https://doi.org/10.1016/S0921-884X(96)96070-1) (abstract)
- Bosquet L, Merkari S, Arvisais D, Aubert AE. Is heart rate a convenient tool to monitor over-reaching? A systematic review of the literature. Br J Sports Med. 2008. [doi:10.1136/bjsm.2007.042200](https://doi.org/10.1136/bjsm.2007.042200) (full text)
- Esco MR, Flatt AA. Ultra-short-term heart rate variability indexes at rest and post-exercise in athletes. J Sports Sci Med. 2014;13:535-541. [PMID 25177179](https://pubmed.ncbi.nlm.nih.gov/25177179/) (full text)
- Javaloyes A, Sarabia JM, Lamberts RP, Moya-Ramon M. Training prescription guided by heart-rate variability in cycling. Int J Sports Physiol Perform. 2019. [doi:10.1123/ijspp.2018-0122](https://doi.org/10.1123/ijspp.2018-0122) (abstract, details as reported in Manresa-Rocamora 2021)
- Lipponen JA, Tarvainen MP. A robust algorithm for heart rate variability time series artefact correction using novel beat classification. J Med Eng Technol. 2019. [doi:10.1080/03091902.2019.1640306](https://doi.org/10.1080/03091902.2019.1640306) (abstract)
- Manresa-Rocamora A, Sarabia JM, Javaloyes A, Flatt AA, Moya-Ramón M. Heart rate variability-guided training for enhancing cardiac-vagal modulation, aerobic fitness, and endurance performance. Int J Environ Res Public Health. 2021. [doi:10.3390/ijerph181910299](https://doi.org/10.3390/ijerph181910299) (full text)
- Miller DJ, Capodilupo JV, Lastella M, et al. Analyzing changes in respiratory rate to predict the risk of COVID-19 infection. PLoS One. 2020. [doi:10.1371/journal.pone.0243693](https://doi.org/10.1371/journal.pone.0243693) (full text)
- O'Grady B, Lambe R, Baldwin M, Acheson T, Doherty C. The validity of Apple Watch Series 9 and Ultra 2 for serial measurements of heart rate variability and resting heart rate. Sensors. 2024. [doi:10.3390/s24196220](https://doi.org/10.3390/s24196220) (full text)
- Plews DJ, Laursen PB, Kilding AE, Buchheit M. Heart rate variability in elite triathletes, is variation in variability the key to effective training? A case comparison. Eur J Appl Physiol. 2012. [doi:10.1007/s00421-012-2354-4](https://doi.org/10.1007/s00421-012-2354-4) (full text, author copy)
- Plews DJ, Laursen PB, Kilding AE, Buchheit M. Evaluating training adaptation with heart-rate measures: a methodological comparison. Int J Sports Physiol Perform. 2013. [doi:10.1123/ijspp.8.6.688](https://doi.org/10.1123/ijspp.8.6.688) (full text, author copy)
- Plews DJ, Laursen PB, Le Meur Y, Hausswirth C, Kilding AE, Buchheit M. Monitoring training with heart rate-variability: how much compliance is needed for valid assessment? Int J Sports Physiol Perform. 2014. [doi:10.1123/ijspp.2013-0455](https://doi.org/10.1123/ijspp.2013-0455) (full text, author copy)
- Ribeiro GS, Neves VR, Deresz LF, et al. Can RR intervals editing and selection techniques interfere with the analysis of heart rate variability? Braz J Phys Ther. 2018. [doi:10.1016/j.bjpt.2018.03.008](https://doi.org/10.1016/j.bjpt.2018.03.008) (full text)
- Shaffer F, Ginsberg JP. An overview of heart rate variability metrics and norms. Front Public Health. 2017;5:258. [doi:10.3389/fpubh.2017.00258](https://doi.org/10.3389/fpubh.2017.00258) (full text)
- Smarr BL, Aschbacher K, Fisher SM, et al. Feasibility of continuous fever monitoring using wearable devices. Sci Rep. 2020. [doi:10.1038/s41598-020-78355-6](https://doi.org/10.1038/s41598-020-78355-6) (full text)
- Tegegne BS, Man T, van Roon AM, Snieder H, Riese H. Reference values of heart rate variability from 10-second resting electrocardiograms: the Lifelines Cohort Study. Eur J Prev Cardiol. 2020. [doi:10.1177/2047487319872567](https://doi.org/10.1177/2047487319872567) (full text)
- Vesterinen V, Nummela A, Heikura I, et al. Individual endurance training prescription with heart rate variability. Med Sci Sports Exerc. 2016. [doi:10.1249/MSS.0000000000000910](https://doi.org/10.1249/MSS.0000000000000910) (full text, author copy)
