# Scores

[Deutsch](README.de.md)

Status: draft. The coach does not calculate scores yet. These documents describe the planned calculation and give the source for each step. Each document says at the top which steps are decided and which are proposed.

The coach calculates three scores for each day:

- [Recovery](recovery.md)
- [Sleep](sleep.md)
- [Strain](strain.md)

Bodyhook Coach is not a medical device. A score describes measurements. It is not a diagnosis and it is not medical advice.

## What a score contains

| Part | Meaning |
|---|---|
| Measurements | The values that the calculation uses, with their units |
| Rating | The measurement compared with the normal range of the user or with a published threshold |
| Number | A number from 0 to 100 |
| Reason code | The cause, if the coach cannot calculate a part |
| Formula version | The version of the calculation that made the result |

## Sources and conventions

Each step in these documents has one of two marks.

| Mark | Meaning |
|---|---|
| Source | A scientific study supports the step. The document names the study. |
| Convention | No study decides this step. The project made a decision, and the document says so. |

Each reference list says how the project read the study: the full text, the abstract, or a second paper that reports it.

The number from 0 to 100 is a convention for all three scores. A review of 14 scores from 10 manufacturers found that no manufacturer disclosed its formula and that few gave a validation (Doherty 2025). The project found no published, validated formula that gives such a number.

A new step needs a source before it goes into the code. If there is no source, the step gets the mark "Convention".

## Rules for all scores

Each rule says if it is decided or proposed.

### Day

This rule is decided. A day is a calendar day in the time zone of the user. A night belongs to the day on which it ends. A workout belongs to the day on which it starts. The time zone comes from the sample. If the sample has no time zone, the coach uses the time zone from the profile of the user. The coach does the same if the time zone of the sample is not valid.

Mark: Convention. Many samples have no time zone, because the field `time_zone` is optional in the data format. During a journey to a different time zone, the start of the day can be incorrect by some hours.

### Main sleep

This rule is decided.

1. The coach makes blocks for each source. It joins sleep samples of one source that are less than 60 minutes apart into a block. Samples of different sources are never joined into one block.
2. A watch comes before other sources only where blocks of two sources overlap in time. Then the block of the watch counts, and the overlapping block of the other source is ignored, but only if the block of the watch is at least half as long as the other block. If it is shorter, the longer block counts, and the block of the watch is ignored. A block that overlaps no other block stays.
3. The main sleep is the longest block that ends on the day, from any source. Each other block is a nap. The result lists the naps with their source, but they do not change a number.

The length of a block is the time from its first sample to its last sample. The time awake is part of this time. A block without sleep samples is not a main sleep and not a nap. The coach ignores samples of length 0. These details are decided.

These details are proposed and not decided:

- Two blocks overlap if they share time. Blocks that only touch (one ends where the other starts) do not overlap.
- An ignored block is ignored as a whole. The coach does not cut it.
- If two blocks of two watches overlap, or two blocks of two sources that are not watches, the longer block counts. If the length is equal, the order of `bundle_id` and `product_type` decides.
- The coach tries the blocks in this order: the longer block first, but the length of a block of a watch counts twice. At equal weighted length, the watch comes first. Then the order of the names decides. A block stays if it overlaps no block that stays and has a different source. A block that is ignored does not ignore another block. The coach applies this rule to all loaded blocks, not only to the blocks of the day.

Mark: Convention. The value one half is a convention. It stops a short block of a watch (for example a nap) from replacing a night that another source recorded. A user who wears the watch for the whole night has two blocks of almost the same length, and the block of the watch counts. The comparison is for each pair of blocks. The coach does not add up the blocks of a watch. Two blocks of a watch that together cover a long block of another source, but are each shorter than half of it, lose against it. The rule is only for a watch against another source. It does not change the rules for two watches or for two sources that are not watches.

Mark: Convention. A source that writes no heartbeat series (for example an iPhone) gives a night without an HRV value. The night counts for sleep and is missing in the mean of 7 nights for HRV. The 60 minutes keep a night together when the user gets up for a short time. If the user is awake for more than 60 minutes during the night, the night becomes two blocks, and only the longer block counts.

### Baseline

This rule is decided. The baseline is the 28 nights before the last 7 nights. It needs a minimum of 14 nights with a value. The two periods do not overlap, so the coach needs 21 nights before it gives the first recovery number. It has the full baseline of 28 nights after 35 nights. Before the first number, it shows the measurements and says how many nights are available. The [recovery document](recovery.md) gives the sources.

### Profile

This rule is proposed. The profile is a local file of the user. The code reads and checks it ([description](../profile.md)). No endpoint uses it yet. It contains the values that the samples do not give: time zone, year of birth, sex, maximum heart rate, resting heart rate and the target for the sleep duration.

Mark: Convention.

### Storage

This rule is decided. The coach does not store results. It calculates each score from the samples when a caller asks for it. Each result contains the formula version.

Mark: Convention. Samples can arrive late, and the app can delete a sample. A stored result does not show such a change. A result that the coach calculates from the samples is always current.

## References

- Doherty C, Baldwin M, Lambe R, Burke D, Altini M. Readiness, recovery, and strain: an evaluation of composite health scores in consumer wearables. Transl Exerc Biomed. 2025. [doi:10.1515/teb-2025-0001](https://doi.org/10.1515/teb-2025-0001) (full text)
