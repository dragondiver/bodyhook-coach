# Recovery

[English](recovery.md)

Stand: Entwurf. Entschieden: Der Score hat eine Zahl von 0 bis 100, 50 ist der Normalwert des Nutzers, und eine Standardabweichung der Baseline sind 50 Punkte (Schritt 7). Die Baseline sind die 28 Nächte vor den letzten 7 Nächten, mit mindestens 14 Nächten (Schritt 5). Die Schritte 1 bis 8 sind entschieden, mit ihren kleinen Regeln (Konvention, entschieden am 21.12.2026). Die Grund-Codes sind entschieden (22.12.2026). Die [Übersicht](README.de.md) erklärt die Vermerke „Quelle“ und „Konvention“.

Recovery vergleicht zwei Messwerte aus dem Hauptschlaf mit der Baseline des Nutzers: die Herzfrequenzvariabilität und den Schlafpuls. Recovery vergleicht den Nutzer nicht mit anderen Personen.

## Warum der Coach mit der Baseline vergleicht

Die Herzfrequenzvariabilität ist zwischen gesunden Personen sehr verschieden, und sie sinkt mit dem Alter. Eine Studie maß RMSSD bei 84.772 Erwachsenen mit einem EKG von 10 Sekunden in Ruhe. Bei Männern von 25 bis 29 Jahren lag RMSSD zwischen 10 ms und 173 ms (2. bis 98. Perzentil). Der Median der Männer war 42 ms mit 25 bis 29 Jahren und 21 ms mit 55 bis 59 Jahren (Tegegne 2020). Normwerte aus Aufzeichnungen verschiedener Länge sind nicht austauschbar (Shaffer 2017). Das Projekt hat keine Normwerte für 60-Sekunden-Aufzeichnungen einer Uhr im Schlaf gefunden.

Die Trainingsstudien, die dieses Dokument benutzt, vergleichen jeden Sportler mit seiner eigenen Baseline (Vesterinen 2016, Javaloyes 2019).

## Eingaben

| Sample-Typ | Verwendung |
|---|---|
| `heartbeat_series` | RMSSD |
| `heart_rate` | Schlafpuls |
| `sleep` | Hauptschlaf |
| `respiratory_rate` | nur Hinweis |
| `sleeping_wrist_temperature` | nur Hinweis |

Der Coach benutzt `resting_heart_rate` nicht. Das Datenformat sagt nicht, wie eine Quelle diesen Wert berechnet, und zwei Quellen können ihn verschieden berechnen. Der Coach berechnet den Schlafpuls aus den Rohwerten, für jede Quelle mit derselben Methode.

## Schritte

### 1. RMSSD einer Herzschlagserie

RMSSD ist die Wurzel aus dem Mittel der quadrierten Unterschiede zwischen aufeinanderfolgenden Abständen der Herzschläge (Shaffer 2017).

- Der Coach berechnet keinen Abstand über eine Lücke in der Aufzeichnung. Das ist eine Regel des [Datenformats](../format.de.md).
- Er entfernt einen Abstand, der kleiner als 300 ms oder größer als 2000 ms ist. Vermerk: Konvention.
- Er entfernt einen Abstand, der sich um mehr als 20 % vom Abstand davor unterscheidet. Vermerk: Konvention. Eine Studie benutzte dieselbe Schwelle (Ribeiro 2018). Es gibt ein veröffentlichtes Verfahren mit einer Schwelle, die sich mit der Zeit ändert (Lipponen 2019). Das Projekt benutzt es in dieser Version nicht.
- Der Coach vergleicht jeden Abstand mit dem Abstand, den die Uhr davor aufgezeichnet hat. Das gilt auch, wenn der Filter diesen Abstand entfernt hat. Der Unterschied zweier Abstände zählt nur, wenn beide Abstände bleiben und direkt aufeinander folgen. Vermerk: Konvention.

Eine Uhr zeichnet eine Serie von ungefähr 60 Sekunden auf. Bei Aufzeichnungen in Ruhe stimmte RMSSD aus 60 Sekunden bei 23 Sportlern mit RMSSD aus 5 Minuten überein (Esco 2014). Für 60-Sekunden-Aufzeichnungen zu zufälligen Zeiten im Schlaf hat das Projekt keine Studie gefunden. Die Herzfrequenzvariabilität ändert sich mit der Schlafphase (Bonnet 1997), deshalb ist eine einzelne Serie nicht genau.

### 2. Nachtwert von RMSSD

Der Nachtwert ist das Mittel des natürlichen Logarithmus von RMSSD aller Serien im Hauptschlaf. Eine Nacht braucht mindestens 2 Serien.

Vermerk: Der Logarithmus hat eine Quelle (Plews 2012). Das Minimum von 2 Serien ist eine Konvention.

Der Coach benutzt nur die Herzschlagserien der Quelle des Hauptschlafs dieser Nacht. Die Quelle ist das Paar `bundle_id` und `product_type`, wie beim Hauptschlaf. Eine Nacht, deren Quelle keine Serien hat, hat keinen Wert, und der Coach benutzt nicht die Serien einer anderen Quelle.

Vermerk: Konvention. Eine Nacht hat für ihren Hauptschlaf eine Quelle. Bei zwei Geräten kämen Werte verschiedener Höhe in ein Mittel, und ein Wert, den zwei Apps schreiben, zählte zweimal.

Die Quelle wird für jeden Schlafblock gewählt ([Übersicht](README.de.md#hauptschlaf)). Der Hauptschlaf kann aus einer Quelle kommen, die keine Herzschlagserien schreibt, zum Beispiel ein iPhone. Eine solche Nacht hat keinen HRV-Wert. Sie zählt für den Schlaf und fehlt im Mittel der 7 Nächte für HRV.

### 3. Schlafpuls

Der Schlafpuls ist das Mittel aller `heart_rate`-Samples im Hauptschlaf. Eine Nacht braucht mindestens 30 Samples.

Vermerk: Konvention.

Der Coach benutzt nur die `heart_rate`-Samples der Quelle des Hauptschlafs dieser Nacht. Eine Nacht, deren Quelle keine `heart_rate`-Samples hat, hat keinen Wert, und der Coach benutzt nicht die Samples einer anderen Quelle. Die 30 Samples sind 30 Samples dieser einen Quelle.

### 4. Mittel über 7 Nächte

Der Coach benutzt das Mittel der Nachtwerte der letzten 7 Nächte. Er braucht mindestens 5 Nächte mit einem Wert.

Vermerk: Quelle. Das Mittel einer Woche hing mit der Laufleistung zusammen (r = −0,76), der Wert eines Tages nicht (r = −0,17), bei 10 Läufern, die sich verbessert hatten (Plews 2013). Drei Werte pro Woche reichten bei trainierten Triathleten. Für Freizeitläufer schätzt dieselbe Arbeit etwa 5 Werte, weil ihre Werte von Tag zu Tag stärker schwanken (Plews 2014). Der Coach benutzt den höheren Wert, weil die meisten Nutzer keine trainierten Sportler sind.

### 5. Normalbereich

Der Normalbereich ist das Mittel der Baseline plus und minus 0,5 Standardabweichungen der Nachtwerte in der Baseline. Die Baseline sind die 28 Nächte vor den letzten 7 Nächten.

Vermerk: Quelle für die 4 Wochen, das Mittel über 7 Tage und die 0,5 Standardabweichungen (Vesterinen 2016; Javaloyes 2019, nach Manresa-Rocamora 2021). Diese Studien benutzten einen festen Zeitraum von 4 Wochen und berechneten ihn während der Studie einmal neu. Der Coach verschiebt den Zeitraum jeden Tag. Vesterinen 2016 benutzte RMSSD ohne Logarithmus, aus einer Aufzeichnung von 4 Minuten am Morgen. Welche der beiden Arten besser ist, ist nicht bekannt (Manresa-Rocamora 2021). Das Minimum von 14 Nächten ist eine Konvention.

Die Standardabweichung ist die Standardabweichung der Stichprobe (n − 1). Vermerk: Konvention.

### 6. Einordnung

Der Coach gibt eine Einordnung für RMSSD und eine für den Schlafpuls: unter, im oder über dem Normalbereich.

### 7. Zahl

1. Für jeden der beiden Messwerte: z = (Mittel über 7 Nächte − Mittel der Baseline) / Standardabweichung der Baseline.
2. Beim Schlafpuls dreht der Coach das Vorzeichen von z um. Ein niedrigerer Schlafpuls gibt eine höhere Zahl.
3. Der Coach berechnet das Mittel der beiden z-Werte. Fehlt ein Messwert, benutzt er den anderen und fügt einen Grund-Code hinzu.
4. Zahl = 50 + 50 × z, mindestens 0 und höchstens 100.

Ist die Standardabweichung der Baseline 0, hat der Messwert keinen z-Wert und gehört nicht zur Zahl. Vermerk: Konvention.

Vermerk: Konvention. 50 ist der Normalwert des Nutzers. Eine Standardabweichung der Baseline sind 50 Punkte, der Normalbereich eines Messwerts reicht also von 25 bis 75. Das Mittel über 7 Nächte schwankt weniger als der Wert einer Nacht. Mit weniger Punkten pro Standardabweichung bleibt die Zahl in fast jeder Woche nahe bei 50. Die Zahl kann von den beiden Einordnungen abweichen, weil sie das Mittel der beiden z-Werte benutzt. Die beiden Messwerte haben gleiches Gewicht, weil keine Studie ein Gewicht nennt.

### 8. Hinweise

Der Coach gibt einen Hinweis, wenn die Atemfrequenz oder die Handgelenkstemperatur einer Nacht mehr als 2 Standardabweichungen vom Mittel der Baseline entfernt ist. Diese Werte ändern die Zahl nicht. Jeder davon kommt nur von der Quelle des Hauptschlafs dieser Nacht, wie in Schritt 2 und 3.

Vermerk: Studien stützen eine Abweichung von der eigenen Baseline als Zeichen einer Erkrankung (Miller 2020 für die Atemfrequenz, Smarr 2020 für die Temperatur). Die Schwelle von 2 Standardabweichungen ist eine Konvention. Das Projekt hat keine veröffentlichte Formel gefunden, die diese Werte in einen Recovery-Score einrechnet.

## Fehlende Daten

| Bedingung | Ergebnis | Grund-Code |
|---|---|---|
| Weniger als 14 Nächte in der Baseline | Nur Messwerte, keine Einordnung, keine Zahl | `no_baseline` |
| Weniger als 5 Nächte mit einem Wert in den letzten 7 Nächten | Keine Einordnung, keine Zahl | `too_few_nights` |
| Keine Nacht in 35 Nächten hat 2 nutzbare Herzschlagserien, Schlafpuls ist da | Zahl nur aus dem Schlafpuls | `no_heartbeat_series` |
| Kein Hauptschlaf an dem Tag | Kein Ergebnis für den Tag | `no_sleep` |
| Kein Schlafpuls in 35 Nächten, Herzschlagserien sind da | Zahl nur aus RMSSD | `no_sleeping_heart_rate` |
| Die Standardabweichung der Baseline ist 0 | Der Messwert hat keinen z-Wert und gehört nicht zur Zahl. Gibt kein anderer Messwert einen z-Wert: keine Zahl. | `no_baseline_variation` |

Bei `no_baseline` sagt der Coach, wie viele Nächte da sind und wie viele er braucht.

## Grenzen

- Training, das sich nach der Herzfrequenzvariabilität richtet, brachte in einer Metaanalyse nur einen kleinen Vorteil gegenüber einem festen Plan, und der Unterschied war statistisch nicht signifikant (Manresa-Rocamora 2021).
- Überlastung von höchstens 2 Wochen erhöhte in einer Metaanalyse den Ruhepuls um etwa 4,5 Schläge pro Minute. Längere Überlastung änderte ihn nicht. Die Änderungen können kleiner sein als die normale Schwankung von Tag zu Tag. Die Studien maßen die Herzfrequenz wacher Personen im Liegen, nicht im Schlaf (Bosquet 2008).
- Eine Apple Watch maß einen anderen SDNN als ein Brustgurt, mit einem mittleren absoluten prozentualen Fehler von 29 %. Die Messungen waren Aufzeichnungen von 5 Minuten am Morgen im Wachen, keine Samples im Schlaf (O'Grady 2024).
- Eine andere Uhr kann ein anderes Niveau liefern. Nach einem Wechsel der Uhr beginnt die Baseline neu.

## Literatur

- Bonnet MH, Arand DL. Heart rate variability: sleep stage, time of night, and arousal influences. Electroencephalogr Clin Neurophysiol. 1997. [doi:10.1016/S0921-884X(96)96070-1](https://doi.org/10.1016/S0921-884X(96)96070-1) (Abstract)
- Bosquet L, Merkari S, Arvisais D, Aubert AE. Is heart rate a convenient tool to monitor over-reaching? A systematic review of the literature. Br J Sports Med. 2008. [doi:10.1136/bjsm.2007.042200](https://doi.org/10.1136/bjsm.2007.042200) (Volltext)
- Esco MR, Flatt AA. Ultra-short-term heart rate variability indexes at rest and post-exercise in athletes. J Sports Sci Med. 2014;13:535-541. [PMID 25177179](https://pubmed.ncbi.nlm.nih.gov/25177179/) (Volltext)
- Javaloyes A, Sarabia JM, Lamberts RP, Moya-Ramon M. Training prescription guided by heart-rate variability in cycling. Int J Sports Physiol Perform. 2019. [doi:10.1123/ijspp.2018-0122](https://doi.org/10.1123/ijspp.2018-0122) (Abstract, Einzelheiten nach Manresa-Rocamora 2021)
- Lipponen JA, Tarvainen MP. A robust algorithm for heart rate variability time series artefact correction using novel beat classification. J Med Eng Technol. 2019. [doi:10.1080/03091902.2019.1640306](https://doi.org/10.1080/03091902.2019.1640306) (Abstract)
- Manresa-Rocamora A, Sarabia JM, Javaloyes A, Flatt AA, Moya-Ramón M. Heart rate variability-guided training for enhancing cardiac-vagal modulation, aerobic fitness, and endurance performance. Int J Environ Res Public Health. 2021. [doi:10.3390/ijerph181910299](https://doi.org/10.3390/ijerph181910299) (Volltext)
- Miller DJ, Capodilupo JV, Lastella M, et al. Analyzing changes in respiratory rate to predict the risk of COVID-19 infection. PLoS One. 2020. [doi:10.1371/journal.pone.0243693](https://doi.org/10.1371/journal.pone.0243693) (Volltext)
- O'Grady B, Lambe R, Baldwin M, Acheson T, Doherty C. The validity of Apple Watch Series 9 and Ultra 2 for serial measurements of heart rate variability and resting heart rate. Sensors. 2024. [doi:10.3390/s24196220](https://doi.org/10.3390/s24196220) (Volltext)
- Plews DJ, Laursen PB, Kilding AE, Buchheit M. Heart rate variability in elite triathletes, is variation in variability the key to effective training? A case comparison. Eur J Appl Physiol. 2012. [doi:10.1007/s00421-012-2354-4](https://doi.org/10.1007/s00421-012-2354-4) (Volltext, Autorenfassung)
- Plews DJ, Laursen PB, Kilding AE, Buchheit M. Evaluating training adaptation with heart-rate measures: a methodological comparison. Int J Sports Physiol Perform. 2013. [doi:10.1123/ijspp.8.6.688](https://doi.org/10.1123/ijspp.8.6.688) (Volltext, Autorenfassung)
- Plews DJ, Laursen PB, Le Meur Y, Hausswirth C, Kilding AE, Buchheit M. Monitoring training with heart rate-variability: how much compliance is needed for valid assessment? Int J Sports Physiol Perform. 2014. [doi:10.1123/ijspp.2013-0455](https://doi.org/10.1123/ijspp.2013-0455) (Volltext, Autorenfassung)
- Ribeiro GS, Neves VR, Deresz LF, et al. Can RR intervals editing and selection techniques interfere with the analysis of heart rate variability? Braz J Phys Ther. 2018. [doi:10.1016/j.bjpt.2018.03.008](https://doi.org/10.1016/j.bjpt.2018.03.008) (Volltext)
- Shaffer F, Ginsberg JP. An overview of heart rate variability metrics and norms. Front Public Health. 2017;5:258. [doi:10.3389/fpubh.2017.00258](https://doi.org/10.3389/fpubh.2017.00258) (Volltext)
- Smarr BL, Aschbacher K, Fisher SM, et al. Feasibility of continuous fever monitoring using wearable devices. Sci Rep. 2020. [doi:10.1038/s41598-020-78355-6](https://doi.org/10.1038/s41598-020-78355-6) (Volltext)
- Tegegne BS, Man T, van Roon AM, Snieder H, Riese H. Reference values of heart rate variability from 10-second resting electrocardiograms: the Lifelines Cohort Study. Eur J Prev Cardiol. 2020. [doi:10.1177/2047487319872567](https://doi.org/10.1177/2047487319872567) (Volltext)
- Vesterinen V, Nummela A, Heikura I, et al. Individual endurance training prescription with heart rate variability. Med Sci Sports Exerc. 2016. [doi:10.1249/MSS.0000000000000910](https://doi.org/10.1249/MSS.0000000000000910) (Volltext, Autorenfassung)
