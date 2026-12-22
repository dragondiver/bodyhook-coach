# Sleep

[English](sleep.md)

Stand: Entwurf. Entschieden: Der Score hat eine Zahl von 0 bis 100, und die Schritte 1 bis 5 beschreiben ihre Berechnung. Die Regel für den Hauptschlaf (die Quelle wird für jeden Block gewählt) ist entschieden. Die Grund-Codes und der Hinweis `sleep_truncated` sind vorgeschlagen. Die [Übersicht](README.de.md) erklärt die Vermerke „Quelle“ und „Konvention“.

Sleep bewertet den Hauptschlaf einer Nacht an veröffentlichten Schwellen für Erwachsene. Der Score hat drei Teile: Dauer, Effizienz und Regelmäßigkeit. Die Schlafphasen stehen als Messwerte im Ergebnis, ändern die Zahl aber nicht.

## Eingaben

| Sample-Typ | Verwendung |
|---|---|
| `sleep` | Hauptschlaf, mit den Phasen `awake`, `asleep_unspecified`, `asleep_core`, `asleep_deep`, `asleep_rem` |

In der [Übersicht](README.de.md#hauptschlaf) steht, wie der Coach den Hauptschlaf findet. Der Coach benutzt `in_bed`-Samples nicht, weil nicht jede Quelle sie schreibt.

## Messwerte

| Messwert | Berechnung |
|---|---|
| Schlafdauer | Summe aller `asleep_*`-Samples im Hauptschlaf |
| Einschlafzeit | Beginn des ersten `asleep_*`-Samples im Hauptschlaf |
| Wachzeit nach dem Einschlafen | Summe aller `awake`-Samples im Hauptschlaf, die nach der Einschlafzeit beginnen |
| Schlafeffizienz | Schlafdauer / (Schlafdauer + Wachzeit nach dem Einschlafen). Eine Quelle, die Phasen und kein `awake`-Sample schreibt, hat eine Wachzeit von 0 und eine Effizienz von 100 % (Schritt 2). |
| Langes Aufwachen | Anzahl der `awake`-Samples nach der Einschlafzeit, die länger als 5 Minuten sind |
| Phasen | Minuten und Anteil von Kern-, Tief- und REM-Schlaf |

## Schritte

### 1. Dauer

Das Ziel ist 7 bis 9 Stunden für Erwachsene und 7 bis 8 Stunden für ältere Erwachsene (Hirshkowitz 2015). Ein späterer Bericht derselben Stiftung benutzt „Erwachsene“ für 26 bis 64 Jahre und „ältere Erwachsene“ für 65 Jahre oder mehr (Ohayon 2017). Eine zweite Konsens-Erklärung empfiehlt 7 oder mehr Stunden für Erwachsene von 18 bis 60 Jahren. Sie sagt, dass unsicher ist, ob mehr als 9 Stunden ein Risiko für die Gesundheit sind (Watson 2015). Der Nutzer kann im Profil ein anderes Ziel einstellen.

Teil für die Dauer = 100 × Schlafdauer / untere Grenze des Ziels, höchstens 100. Eine Schlafdauer über der oberen Grenze senkt den Teil nicht.

Vermerk: Quelle für das Ziel. Die Formel ist eine Konvention.

### 2. Effizienz

Eine Schlafeffizienz von 85 % oder mehr zeigt in jedem Alter gute Schlafqualität an. Bei Erwachsenen zeigen 74 % oder weniger keine gute Schlafqualität an (Ohayon 2017).

Teil für die Effizienz = 100 bei 85 % oder mehr, 0 bei 74 % oder weniger, dazwischen eine gerade Linie.

Vermerk: Quelle für die beiden Schwellen. Die gerade Linie ist eine Konvention.

Eine Nacht kann kein `awake`-Sample haben. Es gibt zwei Fälle:

- Die Quelle hat im Hauptschlaf mindestens ein `asleep_core`-, `asleep_deep`- oder `asleep_rem`-Sample geschrieben. Eine Quelle, die Phasen schreibt, kann auch die Wachzeit erkennen. Die Wachzeit nach dem Einschlafen ist 0 Minuten, die Effizienz ist 100 %, und die Nacht bekommt ihre Zahl wie jede andere Nacht.
- Die Quelle hat nur `asleep_unspecified`-Samples geschrieben. Diese Quelle kann die Wachzeit nicht erkennen. Die Effizienz ist nicht bekannt, und die Nacht hat keine Zahl (Grund-Code `no_awake_samples`). Der Coach gibt weiter die Dauer, die Regelmäßigkeit und die anderen Messwerte.

Vermerk: Konvention. Das Ergebnis sagt, ob eine Nacht ein `awake`-Sample hat (`has_awake_samples`) und ob die Quelle die Wachzeit erkennen kann (`can_measure_awake`). So unterscheidet ein Nutzer gemessene 100 % von angenommenen 100 %. Eine Uhr erkennt nur einen Teil der Wachzeit (29 bis 52 % in Schyvens 2025), deshalb kann eine Effizienz von 100 % zu hoch sein.

Dieselbe Studie nennt Schwellen für zwei weitere Messwerte. Das Ergebnis zeigt sie, sie ändern die Zahl aber nicht, weil sie fast dasselbe messen wie die Effizienz:

- Wachzeit nach dem Einschlafen: 20 Minuten oder weniger zeigen gute Schlafqualität an.
- Langes Aufwachen: 1-mal oder weniger zeigt gute Schlafqualität an, ab 65 Jahren 2-mal oder weniger.

### 3. Regelmäßigkeit

Die Regelmäßigkeit ist die Standardabweichung der Einschlafzeit in den letzten 7 Nächten. Sie braucht mindestens 5 Nächte. Der Coach benutzt die Uhrzeit der Einschlafzeit in der Zeitzone des Nutzers. Eine Einschlafzeit um 00:30 Uhr liegt 60 Minuten nach einer Einschlafzeit um 23:30 Uhr.

Eine Kohortenstudie verglich Personen mit einer Standardabweichung über 90 Minuten mit Personen mit höchstens 30 Minuten. Die erste Gruppe hatte ungefähr das doppelte Risiko für Herz-Kreislauf-Erkrankungen (Hazard Ratio 2,11, Huang 2020). Ein Expertengremium war sich einig, dass regelmäßige Schlafzeiten für die Gesundheit wichtig sind (Sletten 2023).

Teil für die Regelmäßigkeit = 100 bei 30 Minuten oder weniger, 0 bei 90 Minuten oder mehr, dazwischen eine gerade Linie.

Vermerk: Quelle für den Messwert und die beiden Schwellen. Die gerade Linie und das Minimum von 5 Nächten sind Konventionen. Mit 7 Nächten oder weniger ist die Standardabweichung zu niedrig, der Schlaf sieht deshalb regelmäßiger aus, als er ist (Fischer 2021). Der Coach benutzt 7 Nächte, wie die Kohortenstudie.

### 4. Zahl

Zahl = 0,5 × Teil für die Dauer + 0,3 × Teil für die Effizienz + 0,2 × Teil für die Regelmäßigkeit.

Fehlt die Regelmäßigkeit, ist die Zahl 0,625 × Teil für die Dauer + 0,375 × Teil für die Effizienz.

Vermerk: Konvention. Das Projekt hat keine veröffentlichte, validierte Formel gefunden, die Schlaf-Messwerte einer Uhr in eine Zahl fasst.

### 5. Schlafphasen

Das Ergebnis nennt die Minuten und den Anteil jeder Phase. Die Phasen ändern die Zahl nicht.

Es gibt veröffentlichte Schwellen. Bei Erwachsenen zeigen 21 bis 30 % REM-Schlaf und 16 bis 20 % Tiefschlaf gute Schlafqualität an. 5 % oder weniger Tiefschlaf zeigen sie nicht an (Ohayon 2017). Der Coach benutzt diese Schwellen nicht, weil eine Uhr die Phasen nicht genau misst:

- Eine Apple Watch Series 8 erkannte 95 % oder mehr der Schlafzeit richtig, maß aber 43 Minuten weniger Tiefschlaf als das Labor (Robbins 2024).
- Eine Studie benutzte eine Apple Watch Series 6 mit der App eines anderen Herstellers. Die App liefert drei Zustände: wach, leichter Schlaf, und Tiefschlaf zusammen mit REM-Schlaf. Die Übereinstimmung mit dem Labor war schwach (Kappa 0,20, Miller 2022). Diese Studie hat die Phasen, die Apple berechnet, nicht geprüft.
- In einer Studie mit sechs Uhren lag das Kappa für die Phasen zwischen 0,21 und 0,53 (Schyvens 2025).

## Fehlende Daten

| Bedingung | Ergebnis | Grund-Code (vorgeschlagen) |
|---|---|---|
| Keine Schlaf-Samples an dem Tag | Kein Ergebnis | `no_sleep` |
| Quelle ohne Phasen (nur `asleep_unspecified`) | Die Phasen fehlen, die Zahl bleibt | `no_stages` |
| Quelle mit Phasen (Kern, Tief oder REM) und ohne `awake`-Samples | Wachzeit 0, Effizienz 100 %, die Zahl bleibt | keiner |
| Quelle nur mit `asleep_unspecified` und ohne `awake`-Samples | Dauer, Regelmäßigkeit und die anderen Messwerte, keine Effizienz, keine Zahl | `no_awake_samples` |
| Weniger als 5 Nächte in den letzten 7 Nächten | Zahl ohne Regelmäßigkeit | `no_regularity` |
| Vorgeschlagen: Der Hauptschlaf kann vor den geladenen Samples beginnen (`truncated`) | Die Teile, keine Zahl | `sleep_truncated` |

Der Coach kann die Zahl ab der ersten Nacht berechnen.

## Grenzen

- Die veröffentlichte Definition der Schlafeffizienz teilt die Schlafdauer durch die Zeit im Bett. Nicht jede Quelle zeichnet die Zeit im Bett auf. Der Coach benutzt die Zeit von der Einschlafzeit bis zum Ende des Hauptschlafs. Diese Zeit enthält die Zeit vor dem Einschlafen nicht. Die Effizienz des Coachs ist deshalb höher als die Effizienz der Definition.
- Der Coach kann die Zeit vor dem Einschlafen nicht messen. Die Studie hat eine Schwelle dafür (Ohayon 2017), der Coach benutzt sie aber nicht.
- Uhren erkennen Schlaf besser als Wachzeit. In einer Studie erkannten sie 29 bis 52 % der Wachzeit richtig (Schyvens 2025). Die Wachzeit nach dem Einschlafen kann deshalb zu niedrig sein.
- Nickerchen ändern die Zahl nicht.
- Ein Block einer Uhr zählt gegen einen längeren Block einer anderen Quelle nur, wenn er mindestens halb so lang ist (Regel: [Übersicht der Scores](README.de.md#hauptschlaf)). Der Coach vergleicht jedes Paar von Blöcken und addiert keine Blöcke. Hat eine Uhr zwei Blöcke, die einzeln kürzer als die Hälfte eines Blocks des Telefons sind, zählt der Block des Telefons, auch wenn die beiden Blöcke der Uhr ihn zusammen abdecken.

## Literatur

- Fischer D, Klerman EB, Phillips AJK. Measuring sleep regularity: theoretical properties and practical usage of existing metrics. Sleep. 2021;44:zsab103. [doi:10.1093/sleep/zsab103](https://doi.org/10.1093/sleep/zsab103) (Volltext)
- Hirshkowitz M, Whiton K, Albert SM, et al. National Sleep Foundation's sleep time duration recommendations: methodology and results summary. Sleep Health. 2015;1:40-43. [doi:10.1016/j.sleh.2014.12.010](https://doi.org/10.1016/j.sleh.2014.12.010) (Volltext)
- Huang T, Mariani S, Redline S. Sleep irregularity and risk of cardiovascular events. J Am Coll Cardiol. 2020;75:991-999. [doi:10.1016/j.jacc.2019.12.054](https://doi.org/10.1016/j.jacc.2019.12.054) (Volltext)
- Miller DJ, Sargent C, Roach GD. A validation of six wearable devices for estimating sleep, heart rate and heart rate variability in healthy adults. Sensors. 2022;22:6317. [doi:10.3390/s22166317](https://doi.org/10.3390/s22166317) (Volltext)
- Ohayon M, Wickwire EM, Hirshkowitz M, et al. National Sleep Foundation's sleep quality recommendations: first report. Sleep Health. 2017;3:6-19. [doi:10.1016/j.sleh.2016.11.006](https://doi.org/10.1016/j.sleh.2016.11.006) (Volltext)
- Robbins R, Weaver MD, Sullivan JP, et al. Accuracy of three commercial wearable devices for sleep tracking in healthy adults. Sensors. 2024;24:6532. [doi:10.3390/s24206532](https://doi.org/10.3390/s24206532) (Volltext)
- Schyvens AM, Peters B, Van Oost NC, et al. A performance validation of six commercial wrist-worn wearable sleep-tracking devices for sleep stage scoring compared to polysomnography. Sleep Adv. 2025;6:zpaf021. [doi:10.1093/sleepadvances/zpaf021](https://doi.org/10.1093/sleepadvances/zpaf021) (Volltext)
- Sletten TL, Weaver MD, Foster RG, et al. The importance of sleep regularity: a consensus statement of the National Sleep Foundation sleep timing and variability panel. Sleep Health. 2023;9:801-820. [doi:10.1016/j.sleh.2023.07.016](https://doi.org/10.1016/j.sleh.2023.07.016) (Volltext)
- Watson NF, Badr MS, Belenky G, et al. Recommended amount of sleep for a healthy adult: a joint consensus statement of the American Academy of Sleep Medicine and Sleep Research Society. Sleep. 2015;38:843. [doi:10.5665/sleep.4716](https://doi.org/10.5665/sleep.4716) (Volltext)
