# Strain

[English](strain.md)

Stand: Entwurf. Entschieden: Der Score hat eine Zahl von 0 bis 100. Die Schritte 1, 2, 4 und 6 sind entschieden. Der Maximalpuls kommt aus dem Profil oder aus dem Alter, der Ruhepuls ist der Schlafpuls der Baseline, nur Workouts zählen, und die Zahl benutzt eine feste Kurve. Ebenfalls entschieden (Konvention, 21.12.2026): das Alter, das Profil ohne Geschlecht, die Zeit eines Herzfrequenzwerts, der Tag ohne Workout, der Tag ohne Herzfrequenz, die letzten 28 Tage und Workouts, die sich überlappen. Alles andere in diesem Dokument ist vorgeschlagen und nicht entschieden. Die [Übersicht](README.de.md) erklärt die Vermerke „Quelle“ und „Konvention“.

Strain ist die Trainingslast eines Tages. Der Coach berechnet sie aus der Herzfrequenz in jedem Workout, mit dem Trainingsimpuls (TRIMP) nach Banister.

## Eingaben

| Sample-Typ | Verwendung |
|---|---|
| `workout` | Beginn, Ende und Aktivität jedes Workouts |
| `heart_rate` | Herzfrequenz im Workout |
| Profil | Maximalpuls oder Geburtsjahr, Geschlecht |

## Schritte

### 1. Maximalpuls

1. Steht im Profil ein Maximalpuls, benutzt der Coach ihn.
2. Sonst berechnet der Coach 208 − 0,7 × Alter (Tanaka 2001). Das Ergebnis sagt, dass der Wert geschätzt ist.
3. Der Coach erhöht den Wert nicht aus der Herzfrequenz in Workouts.
4. Das Alter ist das Jahr des Tages minus das Geburtsjahr. Die Daten enthalten kein Geburtsdatum. Liegt das Geburtsjahr nach dem Jahr des Tages, gibt es keine Schätzung. Vermerk: Konvention.

Vermerk: Quelle für die Formel. Eine Formel mit dem Alter liefert einen Wert für die mittlere Person. In einer Studie mit 3.320 Personen war der Standardfehler einer Formel dieser Art 10,8 Schläge pro Minute (Nes 2013). Ein gemessener Wert im Profil ist besser.

Ein falsches Sample kann eine Herzfrequenz zeigen, die der Nutzer nicht hatte. Das Projekt hat keine Studie mit einer Regel gefunden, die solche Samples sicher erkennt. Der Wert bleibt deshalb gleich, bis der Nutzer das Profil ändert. Vermerk: Konvention.

### 2. Ruhepuls

Der Coach benutzt den mittleren Schlafpuls der Baseline (siehe [Recovery](recovery.de.md)). Gibt es keine Baseline, benutzt er einen Wert aus dem Profil.

Vermerk: Konvention. Die Formel von Banister benutzt den Ruhepuls. Die Arbeiten, die die Formel drucken, sagen nicht, wie er im Alltag zu messen ist. Der Coach berechnet den Schlafpuls aus den Herzfrequenz-Samples, der Wert ändert sich deshalb nicht, wenn der Nutzer das Gerät wechselt. Der Schlafpuls ist nicht derselbe Wert wie der Ruhepuls einer wachen Person. Der Unterschied ist an jedem Tag gleich, der Vergleich von Tagen bleibt deshalb richtig.

Vorgeschlagen: Die Baseline ist die Baseline des Tages, für den der Coach den Strain berechnet. Eine Nacht braucht 30 Schlafpuls-Samples, wie bei Recovery.

Der Schlafpuls einer Nacht kommt nur von der Quelle des Hauptschlafs dieser Nacht, wie bei Recovery.

Vorgeschlagen: Die `heart_rate`-Samples im Workout werden nicht nach Quelle gefiltert. Schritt 3 gibt die Regel dafür.

### 3. Trainingsimpuls eines Workouts

Für jedes `heart_rate`-Sample im Workout:

- Anteil = (Herzfrequenz − Ruhepuls) / (Maximalpuls − Ruhepuls), mindestens 0 und höchstens 1
- Minuten = Zeit bis zum nächsten Sample, höchstens 5 Minuten

TRIMP des Workouts = Summe aus Minuten × Anteil × 0,64 × e^(1,92 × Anteil)

Vermerk: Quelle. Drei Arbeiten drucken diese Formel für Männer und nennen Banister als Ursprung (Ulmer 2019, Desgorces 2020, Crawford 2018). Der Faktor mit e steigt mit der Herzfrequenz so wie das Laktat im Blut (Akubat 2011). Das Maximum von 5 Minuten ist eine Konvention.

Der Coach wählt die Formel nach dem Geschlecht aus dem Profil.

Hat das Profil kein Geschlecht, gibt es kein Ergebnis, und der Grund-Code ist `no_sex`. Der Coach nimmt kein Geschlecht an. Vermerk: Konvention. Die beiden Formeln sind verschieden. Mit der Formel für Männer ist der Strain einer Frau zu niedrig: ungefähr 73 und nicht 84 für eine Stunde bei 60 % der Herzfrequenzreserve.

Für Frauen benutzt der Coach 0,86 × e^(1,67 × Anteil) als die letzten beiden Faktoren. Eine Arbeit druckt die Formel für Männer und für Frauen und nennt ein Buchkapitel von Banister aus dem Jahr 1991 als Ursprung (Legall 2024). Das Projekt hat das Buchkapitel nicht gelesen.

Ein Herzfrequenzwert zählt bis zum nächsten Wert, höchstens 5 Minuten. Der letzte Wert zählt bis zum Ende des Workouts, ebenfalls höchstens 5 Minuten. Vermerk: Konvention.

Vorgeschlagen: Ein Herzfrequenzwert zählt, wenn er ab dem Beginn (eingeschlossen) bis zum Ende (ausgeschlossen) des Workouts liegt. Ein Sample mit `points` liefert einen Wert für jeden Punkt, zum Beginn des Samples plus dem Offset. Ein Sample ohne `points` liefert seinen Mittelwert zu seinem Beginn. Der Coach benutzt die Samples aller Quellen und sortiert die Werte nach der Zeit. Ist der Ruhepuls nicht kleiner als der Maximalpuls, ist der Anteil nicht definiert. Dann gibt es kein Ergebnis, und der Grund-Code ist `heart_rate_range_invalid`.

### 4. Strain des Tages

Strain des Tages = Summe der TRIMP aller Workouts, die an dem Tag beginnen.

Vermerk: Konvention. Der Coach zählt keine Aktivität, die nicht in einem Workout liegt. Die Arbeiten, die die Formel von Banister drucken, wenden sie auf einzelne Trainingseinheiten an (Ulmer 2019, Desgorces 2020, Crawford 2018). Das Projekt hat keine Studie gefunden, die sie auf einen ganzen Tag anwendet. Ein Nutzer, der einen Spaziergang im Strain haben will, muss ihn als Workout aufzeichnen.

Ein Tag ohne Workout hat Strain 0 und Zahl 0, und der Coach braucht dafür keinen Wert aus dem Profil. Ein Tag mit Workouts, aber ganz ohne Herzfrequenz, hat keinen Strain-Wert, weil 0 sagen würde, dass der Nutzer nicht trainiert hat. Vermerk: Konvention.

Workouts, die sich überlappen: Zwei Apps können dasselbe Workout aufzeichnen. Ohne Regel ist der Strain eines solchen Tages doppelt so hoch. Überlappen sich zwei Workouts verschiedener Quellen zeitlich, zählt nur eines davon für den Strain des Tages:

1. Es zählt das Workout, das Herzfrequenzwerte hat, die Schritt 3 benutzen kann.
2. Haben beide solche Werte, zählt das längere Workout.
3. Zwei Workouts derselben Quelle zählen beide, auch wenn sie sich überlappen.

Der Tag des Workouts, das zählt, ist weiterhin der Tag seines Beginns. Das Ergebnis sagt, wie viele Workouts, die an dem Tag beginnen, als Duplikat ignoriert wurden (`duplicates_ignored`). Die 28 Tage aus Schritt 5 benutzen dieselbe Regel. Vermerk: Konvention. Die Herzfrequenz kommt aus allen Quellen (siehe Schritt 3, vorgeschlagen), deshalb haben zwei Workouts, die sich überlappen, meistens beide Herzfrequenzwerte. Dann zählt das längere Workout.

Diese Einzelheiten sind vorgeschlagen und nicht entschieden:

- Zwei Workouts überlappen sich, wenn sie Zeit teilen. Workouts, die sich nur berühren, überlappen sich nicht.
- Sind beide Workouts gleich, entscheidet der frühere Beginn, danach die Reihenfolge von `bundle_id` und `product_type`.
- Der Coach geht die Workouts in dieser Reihenfolge durch: zuerst die mit Herzfrequenzwerten, dann das längere Workout, dann der frühere Beginn, dann die Reihenfolge der Namen. Ein Workout wird ignoriert, wenn es ein Workout überlappt, das zählt und eine andere Quelle hat. Ein ignoriertes Workout ignoriert kein anderes Workout. In einer Kette A–B–C, in der A das B überlappt und B das C, wird B ignoriert, wenn A zuerst kommt. C zählt dann, weil B nicht zählt.

### 5. Einordnung

Der Coach vergleicht den Strain des Tages mit den Tagen der letzten 28 Tage. Er vergleicht auch die Summe der letzten 7 Tage mit der mittleren Woche der letzten 28 Tage. Diese beiden Vergleiche beschreiben die Last nur.

Die letzten 28 Tage sind der Tag und die 27 Tage davor. Vermerk: Konvention.

Vorgeschlagen: Die letzten 7 Tage sind der Tag und die 6 Tage davor. Die mittlere Woche ist die Summe der 28 Tage geteilt durch 4. Ein Tag ohne Workout zählt als 0. Ein Tag ohne Ergebnis ist nicht in den Zahlen, und das Ergebnis sagt, wie viele Tage fehlen. Der Coach gibt diese Werte und kein Etikett. Jeder der 28 Tage benutzt seine eigene Baseline für den Ruhepuls.

Der Coach benutzt das Verhältnis der beiden Werte nicht, um eine Verletzung vorherzusagen. Eine kritische Arbeit fand keinen Beleg, der diese Verwendung stützt (Impellizzeri 2020).

Vermerk: Konvention.

### 6. Zahl

Zahl = 100 × (1 − e^(−Strain des Tages / 100))

| Strain des Tages (TRIMP) | Zahl |
|---|---|
| 17 | 16 |
| 73 | 52 |
| 167 | 81 |
| 300 | 95 |

Vermerk: Konvention. Die Zahl ist absolut: Derselbe Strain gibt für jeden Tag und jeden Nutzer dieselbe Zahl. Die Kurve wird bei hohen Werten flacher, deshalb bleiben zwei harte Workouts an einem Tag auf der Skala. Der Divisor 100 legt eine Stunde Training bei 60 % der Herzfrequenzreserve nahe an die Mitte der Skala. Das Projekt hat keine begutachtete Beschreibung der Strain-Skalen gefunden, die Hersteller benutzen.

## Fehlende Daten

| Bedingung | Ergebnis | Grund-Code (vorgeschlagen) |
|---|---|---|
| Workout ohne `heart_rate`-Samples | Das Workout hat keinen TRIMP, der Tag ist unvollständig | `workout_without_heart_rate` |
| Kein Maximalpuls und kein Geburtsjahr im Profil | Kein Ergebnis | `no_max_heart_rate` |
| Keine Baseline und kein Ruhepuls im Profil | Kein Ergebnis | `no_resting_heart_rate` |
| Tag ohne Workout | Strain ist 0 | keiner |
| Kein Geschlecht im Profil | Kein Ergebnis | `no_sex` |
| Vorgeschlagen: Ruhepuls nicht kleiner als Maximalpuls | Kein Ergebnis | `heart_rate_range_invalid` |

Vorgeschlagen: Treffen mehrere Gründe zu, nennt das Ergebnis alle.

Der Coach kann Strain ab dem ersten Workout mit Herzfrequenz berechnen, wenn ein Ruhepuls da ist: aus einer Baseline oder aus dem Profil.

## Grenzen

- Eine Uhr am Handgelenk misst die Herzfrequenz beim Krafttraining weniger genau. In einer Metaanalyse war der Unterschied zwischen den Uhren und der Referenz beim Krafttraining 7,3 Schläge pro Minute, beim Radfahren 4,6 und auf dem Laufband 0,5. Der Unterschied auf dem Laufband war statistisch nicht signifikant (Zhang 2020). Das Ergebnis für ein Kraft-Workout hat einen Hinweis. Vorgeschlagen: Die Aktivitäten `traditional_strength_training` und `functional_strength_training` haben den Hinweis. Der Code des Hinweises ist `strength_workout_heart_rate`.
- Die Regel für Workouts, die sich überlappen, ignoriert auch ein Workout einer anderen Quelle, das sich nur zufällig überlappt, zum Beispiel einen Spaziergang, den eine zweite App während einer Radfahrt aufzeichnet. Der Coach vergleicht die Aktivitäten nicht.
- Haben zwei Workouts, die sich überlappen, beide Herzfrequenzwerte, zählt das längere Workout. Das gilt auch, wenn seine Herzfrequenzwerte nur einen kleinen Teil davon abdecken. Dann ist der Strain zu niedrig.
- Eine Quelle, die alle 2 Minuten ein Herzfrequenz-Sample schreibt, liefert einen weniger genauen TRIMP als eine Quelle, die alle 5 Sekunden ein Sample schreibt.
- Eine andere Methode benutzt die Anstrengung, die der Sportler für eine Einheit angibt, mal die Minuten (Foster 2001, nach Haddad 2017). Ein Review von 36 Studien fand sie valide und zuverlässig (Haddad 2017). Der Coach benutzt sie in dieser Version nicht, weil der Nutzer die Anstrengung eintragen muss. Apple schreibt für manche Workouts eine geschätzte Anstrengung. Das Projekt hat keine begutachtete Studie zu dieser Schätzung gefunden.

## Literatur

- Akubat I, Abt G. Intermittent exercise alters the heart rate-blood lactate relationship used for calculating the training impulse (TRIMP) in team sport players. J Sci Med Sport. 2011;14:249-253. [doi:10.1016/j.jsams.2010.12.003](https://doi.org/10.1016/j.jsams.2010.12.003) (Abstract)
- Crawford DA, Drake NB, Carper MJ, DeBlauw J, Heinrich KM. Validity, reliability, and application of the session-RPE method for quantifying training loads during high intensity functional training. Sports. 2018;6:84. [doi:10.3390/sports6030084](https://doi.org/10.3390/sports6030084) (Volltext)
- Desgorces FD, Hourcade JC, Dubois R, Toussaint JF, Noirez P. Training load quantification of high intensity exercises: discrepancies between original and alternative methods. PLoS One. 2020;15:e0237027. [doi:10.1371/journal.pone.0237027](https://doi.org/10.1371/journal.pone.0237027) (Volltext)
- Foster C, Florhaug JA, Franklin J, et al. A new approach to monitoring exercise training. J Strength Cond Res. 2001;15:109-115. [PMID 11708692](https://pubmed.ncbi.nlm.nih.gov/11708692/) (Abstract, Formel nach Haddad 2017)
- Haddad M, Stylianides G, Djaoui L, Dellal A, Chamari K. Session-RPE method for training load monitoring: validity, ecological usefulness, and influencing factors. Front Neurosci. 2017;11:612. [doi:10.3389/fnins.2017.00612](https://doi.org/10.3389/fnins.2017.00612) (Volltext)
- Impellizzeri FM, Tenan MS, Kempton T, Novak A, Coutts AJ. Acute:chronic workload ratio: conceptual issues and fundamental pitfalls. Int J Sports Physiol Perform. 2020;15:907-913. [doi:10.1123/ijspp.2019-0864](https://doi.org/10.1123/ijspp.2019-0864) (Abstract)
- Legall A, Gaston AF, Fruchart E. Validity of information integration based on subjective and physiological data from a real sports condition: application to the judgment of fatigue in sport. Front Sports Act Living. 2024. [doi:10.3389/fspor.2024.1338883](https://doi.org/10.3389/fspor.2024.1338883) (Volltext)
- Nes BM, Janszky I, Wisløff U, Støylen A, Karlsen T. Age-predicted maximal heart rate in healthy subjects: the HUNT Fitness Study. Scand J Med Sci Sports. 2013;23:697-704. [doi:10.1111/j.1600-0838.2012.01445.x](https://doi.org/10.1111/j.1600-0838.2012.01445.x) (Abstract)
- Tanaka H, Monahan KD, Seals DR. Age-predicted maximal heart rate revisited. J Am Coll Cardiol. 2001;37:153-156. [doi:10.1016/S0735-1097(00)01054-8](https://doi.org/10.1016/S0735-1097(00)01054-8) (Volltext)
- Ulmer JG, Tomkinson GR, Short S, Short M, Fitzgerald JS. Test-retest reliability of TRIMP in collegiate ice hockey players. Biol Sport. 2019;36:191-194. [doi:10.5114/biolsport.2019.84670](https://doi.org/10.5114/biolsport.2019.84670) (Volltext)
- Zhang Y, Weaver RG, Armstrong B, Burkart S, Zhang S, Beets MW. Validity of wrist-worn photoplethysmography devices to measure heart rate: a systematic review and meta-analysis. J Sports Sci. 2020;38:2021-2034. [doi:10.1080/02640414.2020.1767348](https://doi.org/10.1080/02640414.2020.1767348) (Abstract)
