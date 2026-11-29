"""Original German passages for the invented student interviews.

The speaker assesses the semester overall and recounts separate episodes at
three times and in two courses. Each episode concerns only its own setting.
"""
from random import Random


_LEVEL_EPISODES = {
    "kompetenz": (
            ("Mit dem leeren Aufgabenblatt vor mir wusste ich kaum, wo ich anfangen sollte. Selbst nach dem Vorrechnen brauchte ich jemanden neben mir.",
             "Beim Üben schrieb ich die erste Zeile von der Tafel ab. Was danach zu tun war, konnte ich meinem Nachbarn nicht sagen."),
            ("Mit dem Beispiel vor der Nase bekam ich den Einstieg hin. Sobald eine Aufgabe anders aussah, musste ich nachfragen.",
             "Das Sortieren der Karten klappte. Für die Begründung brauchte ich fast jedes Mal einen Hinweis."),
            ("Die vertrauten Aufgaben löste ich allein. Bei einer neuen Variante reichte mein eigener Ansatz manchmal und manchmal eben nicht.",
             "In der Übungsgruppe konnte ich einen Teil erklären. Bei den übrigen Schritten musste ich selbst zuhören."),
            ("Meistens konnte ich meinen Lösungsweg an der Tafel begründen. Bei einem Sonderfall bat ich die Tutorin um Hilfe.",
             "Die Aufgaben aus dem Übungsheft bekam ich selbst hin. Nur mit einem ungewohnten Beispiel ging ich in die Sprechstunde."),
            ("Selbst für die Zusatzaufgabe fand ich einen eigenen Weg und konnte erklären, warum er aufging.",
             "Als die Musterlösung fehlte, prüfte ich unsere Ergebnisse mit einer anderen Methode. Beim Erklären merkte ich auch, wo in unserem Entwurf der Fehler steckte."),
    ),
    "begeisterung": (
            ("Nach dem Termin war das für mich erledigt. Mir fiel beim Heimgehen nichts ein, was ich unbedingt weitererzählen wollte.",
             "Die Gruppe redete nach der Stunde aufgeregt durcheinander. Ich packte in Ruhe ein und ging zum Bus."),
            ("Bei einer Vorführung wurde ich kurz hellhörig. Auf dem Gang war dieser Funke meistens schon wieder weg.",
             "Ich nickte bei der Präsentation und fand einen Einfall ganz nett. Zum Weitererzählen hat es bei mir kaum gereicht."),
            ("Manche Vorführungen haben mich richtig gepackt, bei anderen blieb ich ruhig sitzen. Auf dem Heimweg erzählte ich gelegentlich davon.",
             "Als wir das Ergebnis an die Wand warfen, wollte ich es meiner Mitbewohnerin zeigen. In vielen anderen Stunden blieb es beim Mitschreiben."),
            ("Ich kam oft mit Schwung aus dem Raum und erzählte beim Abendessen ungefragt von unserem Versuch.",
             "Bei den neuen Ideen musste ich mich oft bremsen, bis die anderen ausgeredet hatten. Ich wollte gleich loslegen."),
            ("Ich platzte beim Heimkommen fast mit der Neuigkeit heraus. Noch beim Kochen redete ich mit Händen und Füßen über unseren Versuch.",
             "Bei der Vorführung saß ich auf der Stuhlkante. Selbst auf dem Rückweg musste ich noch Leute anrufen und davon erzählen."),
    ),
    "frustration": (
            ("Als mein Plan nicht aufging, nahm ich mir ruhig ein frisches Blatt. Der Fehlversuch hing mir kaum nach.",
             "Auch wenn ich noch mal von vorn anfangen musste, blieb ich meistens gelassen."),
            ("Über einen misslungenen Versuch ärgerte ich mich kurz. Nach einem Schluck Wasser ging es weiter.",
             "Wenn etwas hakte, murmelte ich mal vor mich hin. Sobald ich wieder am Tisch saß, war das vorbei."),
            ("Bei einer Sackgasse schob ich die Unterlagen schon mal genervt weg. Nach einer Pause konnte ich mich meistens wieder dransetzen.",
             "Manche Rückmeldungen steckte ich gut weg, andere wurmten mich noch auf dem Heimweg."),
            ("Wenn ein Versuch scheiterte, machte mich das oft richtig wütend. Ich brauchte Abstand, bevor ich wieder an das Blatt konnte.",
             "Nach Korrekturen starrte ich oft lange auf den roten Rand. Das nagte noch an mir, wenn die Aufgabe längst vorbei war."),
            ("Wenn ich wieder am selben Punkt hängen blieb, hätte ich das Heft am liebsten in die Ecke geworfen. Das ging mir oft noch abends nach.",
             "Nach einer weiteren Absage für meinen Entwurf saß ich mit geballten Fäusten am Tisch. Es fiel mir schwer, mich überhaupt wieder daran zu setzen."),
    ),
    "langeweile": (
            ("Als es klingelte, war ich in Gedanken noch bei der Vorführung. Ich hatte gar nicht auf die Uhr gesehen.",
             "Selbst während der Wartezeit zwischen den Übungen verfolgte ich, was vorne passierte. Die Stunde ging für mich schnell herum."),
            ("Bei längeren Wiederholungen schaute ich kurz aus dem Fenster. Meistens war ich gleich wieder bei der Sache.",
             "Mir kam höchstens der Teil mit den organisatorischen Hinweisen lang vor."),
            ("Während der Übung verging die Zeit rasch. Wenn wir danach alles noch einmal durchgingen, zog sich die Stunde für mich.",
             "Manche Abschnitte fesselten mich, in anderen malte ich kleine Kästchen an den Rand und wartete auf die Pause."),
            ("Ich ertappte mich oft dabei, wie ich zur Uhr sah und ausrechnete, wie lange wir noch sitzen würden.",
             "Wenn die Folien kamen, wanderte mein Blick immer wieder zum Fenster. Viele Stunden schleppten sich dahin."),
            ("Ich zählte oft schon nach der Begrüßung die Minuten. Selbst bis zur Pause kam es mir ewig vor.",
             "Ich füllte ganze Seiten mit Kritzeleien, nur damit die Zeit irgendwie verging. Kaum eine Stunde war schnell vorbei."),
    ),
    "pruefungserwartung": (
            ("Wenn ich mir die Prüfung vorgestellt habe, sah ich mich vor einem leeren Blatt sitzen. Ich rechnete kaum damit, die Aufgaben zu bewältigen.",
             "Ich hielt es bei einem unbekannten Prüfungsbogen für sehr unwahrscheinlich, dass ich damit zurechtkäme."),
            ("Ich traute mir bei der Prüfung den vertrauten Einstieg zu. Bei den übrigen Aufgaben rechnete ich eher mit Lücken.",
             "Beim Gedanken an den Prüfungsbogen hoffte ich auf eine bekannte Aufgabe. Bei einem neuen Fall erwartete ich von mir wenig."),
            ("Ich erwartete, dass ich die vertrauten Teile der Prüfung hinbekäme. Ob ich auch einen neuen Fall lösen könnte, war für mich offen.",
             "Vor dem Prüfungstermin rechnete ich damit, einen Teil sicher zu lösen und bei einem anderen Teil ins Schwimmen zu kommen."),
            ("Ich rechnete damit, auch bei ungewohnt formulierten Prüfungsfragen meist den Einstieg zu finden. Sorgen machte mir vor allem die Schlussaufgabe.",
             "Als ich mir den Prüfungsbogen vorstellte, traute ich mir fast alle Aufgaben zu. Nur der Transferteil bereitete mir Zweifel."),
            ("Ich ging davon aus, selbst mit einer Überraschungsaufgabe in der Prüfung zurechtzukommen.",
             "Auch wenn die Fragen anders aussehen sollten als im Übungsheft, erwartete ich, meinen Lösungsweg überzeugend aufschreiben zu können."),
    ),
    "freude_interesse": (
            ("Wenn ich die Pflichtseiten fertig hatte, klappte ich das Heft zu. Von mir aus zog es mich kaum zurück zu diesen Fragen.",
             "Beim Lesen wollte ich meist nur wissen, wo der Auftrag endete. Der Inhalt selbst lockte mich kaum."),
            ("Einzelne Überschriften machten mich neugierig. Von mir aus las ich aber nur selten über den Auftrag hinaus.",
             "Eine Zeichnung sah ich mir gern noch einmal an. Für den Rest brauchte ich meistens den Arbeitsauftrag."),
            ("Bei manchen Fällen las ich gern weiter, bei anderen legte ich das Buch nach der Pflichtseite weg.",
             "Die Fragen mit Bildern reizten mich, die anschließenden Erläuterungen eher selten."),
            ("Ich blätterte nach der Aufgabe häufig weiter, einfach weil ich wissen wollte, wie der Fall ausgeht.",
             "Zu Hause habe ich mir öfter selbst eine Anschlussfrage ausgesucht. Das Nachlesen war für mich ein angenehmer Teil des Abends."),
            ("Selbst in meiner freien Zeit stöberte ich in den zusätzlichen Fällen. Ich wollte unbedingt verstehen, warum sie so verschieden ausgingen.",
             "In der Bibliothek verlor ich mich regelmäßig in den weiterführenden Kapiteln. Ich hatte richtig Vergnügen daran, einer Frage bis zum Ende nachzugehen."),
    ),
    "wichtigkeit": (
            ("Für mich konnte das Thema im Ordner ganz hinten liegen. Wenn es aus dem Studienplan verschwunden wäre, hätte mir kaum etwas gefehlt.",
             "Ich hätte die Sache auf meiner Liste der Dinge, die mir im Studium wirklich etwas bedeuten, kaum erwähnt."),
            ("Ich fand einen Gesichtspunkt durchaus bedenkenswert. Für die Frage, worauf es mir im Studium ankommt, spielte er nur am Rand eine Rolle.",
             "Wenn ich anderen von den für mich wichtigen Themen erzählte, fiel mir dieses meist erst auf Nachfrage ein."),
            ("Ich wollte das Thema im Studium behalten, aber neben anderen, die mir mindestens genauso am Herzen lagen.",
             "Ein Teil davon betraf Fragen, die mir persönlich etwas bedeuteten. Andere Inhalte hätte ich ohne großes Bedauern gestrichen."),
            ("Mir lag viel daran, dass dieses Thema im Studienplan bleibt. Ich habe es in der Studienrunde eigens angesprochen.",
             "Als wir über den Kern unseres Studiums sprachen, brachte ich diese Frage ziemlich früh ins Gespräch."),
            ("Wenn das Thema gestrichen worden wäre, hätte mir im Studium etwas Grundlegendes gefehlt. Dafür hätte ich mich auch in der Fachschaft eingesetzt.",
             "Für mich gehörte die Frage zum Kern dessen, wofür ich studiere. Bei der Beratung über den neuen Plan habe ich ausdrücklich dafür Partei ergriffen."),
    ),
    "nuetzlichkeit": (
            ("Wenn ich an einen Arbeitstag nach dem Studium dachte, fiel mir fast keine Situation ein, in der mir der Stoff helfen würde.",
             "Ich spielte im Kopf meinen künftigen Berufsalltag durch. Für diese Inhalte sah ich dort kaum einen Einsatz."),
            ("Allenfalls für eine seltene Rückfrage im Praktikum fiel mir eine Anwendung ein. Für den Alltag im Beruf brachte es mir in meinen Augen wenig.",
             "Ich konnte mir einen einzelnen Sonderfall im Betrieb vorstellen. Sonst sah ich wenig Verbindung zu meiner späteren Arbeit."),
            ("Für eine Besprechung im Beruf konnte ich mir das Verfahren gut vorstellen, für viele andere Aufgaben sah ich keinen rechten Einsatz.",
             "Einen Teil hätte ich bei der Arbeit mit Klienten gebrauchen können. Was ich mit dem Rest im Beruf anfangen sollte, blieb mir offen."),
            ("Ich konnte mir mehrere konkrete Arbeitssituationen vorstellen, in denen mir das Verfahren die Vorbereitung erleichtern würde.",
             "Beim Blick auf meine spätere Stelle fielen mir häufig Entscheidungen ein, für die ich die Methode gebrauchen könnte."),
            ("Kaum ging ich im Kopf einen Arbeitstag meines Wunschberufs durch, sah ich Anwendungen dafür. Vom ersten Gespräch bis zur Auswertung erschien mir das Werkzeug brauchbar.",
             "Ich würde die Unterlagen für meinen künftigen Arbeitsplatz unbedingt mitnehmen. Für fast jeden Arbeitsschritt fiel mir ein konkreter Einsatz ein."),
    ),
    "opportunitaetskosten": (
            ("Die Kursarbeit passte meist in eine freie Stunde. Mein Training und die Treffen mit Freunden konnten stehen bleiben.",
             "Ich bekam die Aufgaben zwischen zwei Terminen unter und musste dafür fast nie etwas absagen, das mir lieb war."),
            ("Einmal kam ich später zum gemeinsamen Kochen. Meistens konnte ich die Sachen, auf die ich mich freute, trotzdem machen.",
             "Wegen einer Abgabe verpasste ich gelegentlich den Anfang der Probe. Der Rest meines Abends blieb meist frei."),
            ("Für manche Abgaben musste ich mein Schwimmen streichen, in anderen Wochen ging beides gut nebeneinander.",
             "Ich konnte weiter zum Chor, aber mein freier Abend davor ging öfter für die Vorbereitung drauf."),
            ("Ich sagte häufig beim Training ab, um die Aufgaben fertigzubekommen. Die gemeinsame Zeit fehlte mir.",
             "Für die Abgaben verschob ich immer wieder Besuche bei meiner Schwester. Auf die hatte ich mich eigentlich gefreut."),
            ("Die Abgaben verdrängten fast alles, was ich für die freien Abende geplant hatte. Selbst die Chorauftritte musste ich sausen lassen.",
             "Ich strich über längere Zeit sowohl mein Training als auch die Treffen am Wochenende, damit ich mit den Aufgaben hinterherkam."),
    ),
    "benoetigte_anstrengung": (
            ("Für eine brauchbare Lösung hätte es meistens gereicht, die Angaben zu überfliegen und den bekannten Schritt anzuwenden.",
             "Die Aufgaben ließen sich gewöhnlich in einem Zug lösen. Ein schneller Blick auf das Blatt reichte fast immer aus."),
            ("Für die meisten Aufgaben hätte ein kurzer konzentrierter Durchgang gereicht. Nur bei einzelnen Stellen musste man genauer hinsehen.",
             "Wer die Hinweise gelesen hatte, konnte in der Regel direkt loslegen. Ein bisschen Nachdenken war nötig, viel mehr kaum."),
            ("Für eine ordentliche Lösung musste ich einige Schritte wirklich durchdenken. Einen ganzen Abend hätte das normalerweise nicht gebraucht.",
             "Ohne konzentriertes Nacharbeiten ging es bei einem Teil der Aufgaben kaum. Ein anderer Teil ließ sich ohne viel Aufwand erledigen."),
            ("Um zu einer brauchbaren Lösung zu kommen, waren meist mehrere sorgfältige Durchgänge nötig. Mit bloßem Überfliegen kam ich fachlich nicht weit.",
             "Für die normalen Aufgaben musste ich viele Einzelheiten gleichzeitig im Blick behalten. Dafür war ein längerer, ungestörter Arbeitsblock nötig."),
            ("Selbst für die Pflichtaufgaben hätte ich fast meine ganze Kraft gebraucht, um alle Schritte sauber zu begründen.",
             "Die Anforderungen an eine brauchbare Lösung gingen für mich oft über das hinaus, was ich an einem langen Arbeitstag überhaupt hätte leisten können."),
    ),
    "tatsaechliche_anstrengung": (
            ("Meistens ließ ich das Arbeitsblatt nach dem Termin in der Tasche. Ich habe mich kaum noch damit hingesetzt.",
             "Von mir aus machte ich fast keinen weiteren Versuch. Oft blieb es beim Blick auf die Aufgabe in der Stunde."),
            ("Ich schrieb mir ein paar Punkte ab und ging sie kurz durch. Sobald es mühsam wurde, legte ich das Heft meistens weg.",
             "Ich setzte mich hin und wieder an einen ersten Versuch. Zum Überarbeiten nahm ich mir selten die Zeit."),
            ("Die Pflichtaufgaben arbeitete ich ordentlich durch. Bei manchen nahm ich mir noch einen zweiten Anlauf, bei anderen blieb es beim ersten.",
             "Ich setzte mich regelmäßig ans Heft und überprüfte einen Teil der Lösungen. Beim freiwilligen Nacharbeiten war ich wechselhaft."),
            ("Ich nahm mir oft einen ganzen Arbeitsblock, schrieb meinen Lösungsweg neu und suchte bewusst nach eigenen Fehlern.",
             "Auch nach einem anspruchsvollen Termin setzte ich mich häufig noch einmal hin und überarbeitete die offenen Stellen."),
            ("Ich ging nach den Übungen selbst die kleinen Unsicherheiten noch einmal durch. Wenn die erste Lösung nicht trug, arbeitete ich mehrere neue Ansätze aus.",
             "Ich steckte fast meine ganze verfügbare Kraft in die Überarbeitung und prüfte auch nach einer fertigen Abgabe noch jeden strittigen Schritt."),
    ),
}

# Each row alternates whole and intermediate positions on one topic's scale.
# The interviewee locates their own semester-wide position. The middle answers
# explicitly place it between adjacent descriptions without reciting a code.
_SELF_ASSESSMENT = {
    "kompetenz": (
        "Rückblickend war ich bei den Aufgaben auf jemanden angewiesen, der mich durch die einzelnen Schritte führt.",
        "Ganz ohne Hilfe kam ich kaum in Gang. Dass ich wenigstens den Einstieg meist alleine fand, wäre aber auch nicht ganz falsch. Ich lag dazwischen.",
        "Den Einstieg fand ich manchmal allein. Für das, was danach kam, fehlte mir oft die Sicherheit.",
        "Meistens brauchte ich noch eine Handreichung. Zwischen dieser Beschreibung und der, dass ich schon etwa die Hälfte allein schaffte, sehe ich mich.",
        "Was ich selbst hinbekam und wofür ich Hilfe brauchte, hielt sich für mich ziemlich die Waage.",
        "Bei rund der Hälfte kam ich allein durch, bei meinen vertrauten Fällen schon bei den meisten. Zwischen diesen beiden Bildern würde ich mich einordnen.",
        "Die meisten Aufgaben konnte ich selbst in den Griff bekommen. Bei ungewöhnlichen Fällen brauchte ich noch Unterstützung.",
        "Ich würde mich zwischen zwei Beschreibungen sehen. Die meisten Fälle konnte ich sicher allein lösen, bis zur Sicherheit auch bei jeder kniffligen Ausnahme fehlte aber noch ein Stück.",
        "Auch bei neuen und ziemlich verzwickten Fällen konnte ich mich auf mein eigenes Können verlassen.",
    ),
    "begeisterung": (
        "Den Funken, von dem andere erzählt haben, habe ich bei mir kaum gespürt.",
        "Ganz unberührt blieb ich nicht, aber selbst ein kurzer Funke war eher die Ausnahme. Dazwischen würde ich mich einordnen.",
        "Ein kurzer Funke war gelegentlich da, aber er trug mich selten über die Stunde hinaus.",
        "Ein seltener kleiner Funke wäre zu wenig gesagt, bei einigen Themen richtig mitgerissen zu sein schon ein bisschen zu viel. Ich lag dazwischen.",
        "Manches hat mich mitgerissen, anderes ließ mich ruhig. Das beschreibt meinen Eindruck am besten.",
        "Ich lag für mich zwischen den gelegentlichen Momenten, die mich mitrissen, und dem Schwung, den ich oft noch nach der Stunde spürte.",
        "Ich kam häufig beschwingt aus den Stunden und wollte die Ideen mit anderen teilen.",
        "Oft war ich richtig mitgerissen. Dass ich fast jede Stunde für den Stoff gebrannt hätte, geht etwas zu weit. Mein Platz liegt zwischen den beiden Beschreibungen.",
        "Das hat mich so gepackt, dass ich die Energie aus den Stunden fast immer mitgenommen habe.",
    ),
    "frustration": (
        "Wenn etwas schiefging, konnte ich das fast immer ohne großen Ärger wegstecken.",
        "Vollkommen gelassen war ich nicht, aber auch ein kurzer Ärger kam nicht oft vor. Ich würde mich irgendwo dazwischen verorten.",
        "Fehlversuche wurmten mich gelegentlich, aber der Ärger verflog meist schnell.",
        "Ich lag für mich zwischen einem kurzen Ärger, der gleich verflog, und Rückschlägen, die mich eine Weile beschäftigten.",
        "Rückschläge gingen mir durchaus nach. Ich konnte mich aber meistens wieder fangen.",
        "Gelegentlich verärgert beschreibt es zu schwach. Dass ich häufig noch lange an einer missglückten Aufgabe hing, ist wiederum etwas zu stark. Ich lag dazwischen.",
        "Der Ärger über Rückschläge blieb mir ziemlich oft über die Aufgabe hinaus erhalten.",
        "Ich lag zwischen zwei Erfahrungen. Häufig nagte ein Rückschlag länger an mir, aber dass er mich fast jedes Mal aus der Bahn warf, trifft es auch nicht ganz.",
        "Wenn die Arbeit ins Stocken kam, hat mich das fast jedes Mal so geärgert, dass es mir noch lange nachging.",
    ),
    "langeweile": (
        "Über das Semester gesehen wurde mir die Zeit in diesen Stunden kaum je lang.",
        "Die Stunden zogen sich für mich fast nie. Zwischen diesem Eindruck und den seltenen Wiederholungen, bei denen ich auf die Uhr sah, lag es für mich.",
        "Die Zeit zog sich für mich nur bei einzelnen Abschnitten. Meistens war ich gedanklich dabei.",
        "Nur selten auf das Ende zu warten, trifft es nicht ganz. In einem guten Teil der Stunden die Minuten zu zählen, klingt aber schon zu stark. Ich lag dazwischen.",
        "Ein Teil der Stunden verging rasch, ein anderer zog sich. Beides gehört für mich zum Bild.",
        "Ich sehe mich zwischen einzelnen längeren Durststrecken und dem Gefühl, ziemlich oft nur auf die Pause zu warten.",
        "Die Zeit zog sich für mich in ziemlich vielen Stunden.",
        "Häufig warf ich einen Blick auf die Uhr. Fast jede Stunde nur abgesessen zu haben, ginge mir etwas zu weit. Dazwischen war ich wohl.",
        "Für mich schleppten sich fast alle Stunden dahin, auch wenn noch lange keine Pause anstand.",
    ),
    "pruefungserwartung": (
        "Ich traute mir für die Prüfung kaum zu, einen unbekannten Bogen aus eigener Kraft zu bearbeiten.",
        "Völlig ratlos vor dem Bogen sah ich mich nicht. Zwischen dieser Sorge und dem Vertrauen in die vertrauten Einstiege lag meine Erwartung.",
        "Von mir erwartete ich in der Prüfung vor allem bei den vertrauten Aufgaben eine brauchbare Lösung.",
        "Nur die bekannten Teile hätte ich wohl geschafft, an guten Tagen vielleicht die Hälfte des ganzen Bogens. Meine Erwartung lag zwischen beidem.",
        "Ich erwartete von mir eine gemischte Leistung. Bei einem Teil rechnete ich mit einer Lösung, beim Rest war ich unsicher.",
        "Ich erwartete etwas mehr, als nur die Hälfte zu lösen. Den größten Teil ohne Hilfe zu schaffen, klang mir noch etwas zu sicher. Dazwischen lag es für mich.",
        "Ich traute mir zu, den größten Teil der Prüfung zu bewältigen. Zweifel hatte ich vor allem bei den schwierigsten Fragen.",
        "Den größten Teil zu bewältigen schien mir sehr gut möglich. Zwischen diesem Vertrauen und völliger Sicherheit selbst bei Überraschungsaufgaben würde ich mich einordnen.",
        "Ich traute mir die Prüfung einschließlich der ungewohnten Aufgaben wirklich zu.",
    ),
    "freude_interesse": (
        "Die Fragen selbst reizten mich kaum. Ohne den Auftrag hätte ich mich selten damit beschäftigt.",
        "Ganz gleichgültig ließ mich der Inhalt nicht. Selbst bei einzelnen Fragen aus Neugier weiterzulesen, wäre aber etwas zu viel gesagt. Ich lag dazwischen.",
        "Meine Neugier blieb meistens kurz. Nur bei einzelnen Dingen las ich aus Vergnügen weiter.",
        "Ich sehe mich zwischen dem kurzen Reiz einer einzelnen Frage und richtigem Vergnügen an einem Teil der Themen.",
        "Ein Teil der Fragen machte mir Freude, bei einem anderen blieb es bei der Pflichtlektüre.",
        "Gelegentlich las ich aus Vergnügen weiter, bei vielen Fragen blieb ich sogar länger dran. Zwischen beidem würde ich mein Interesse ansiedeln.",
        "Ich beschäftigte mich häufig gern und aus eigenem Interesse mit den Fragen.",
        "Oft blieb ich aus eigenem Antrieb dran. Dass ich fast jede freie Gelegenheit zum Weiterstöbern nutzte, ginge mir etwas zu weit. Dazwischen würde ich mich sehen.",
        "Die Fragen ließen mich aus eigenem Interesse kaum los. Das Weiterstöbern gehörte für mich zu den schönen Teilen des Studiums.",
    ),
    "wichtigkeit": (
        "Für das, was mir am Studium persönlich wichtig ist, hatte dieses Thema kaum Gewicht.",
        "Ganz ohne Gewicht war das Thema für mich nicht. Zwischen völliger Gleichgültigkeit und einem kleinen Platz am Rand meiner Interessen lag es wohl.",
        "Das Thema hatte für mich etwas Gewicht, stand aber eher am Rand dessen, was mir persönlich am Studium liegt.",
        "Nur am Rand war das Thema für mich nicht mehr. Als einen von mehreren wirklich wichtigen Teilen hätte ich es auch noch nicht bezeichnet. Ich lag dazwischen.",
        "Für mich war das ein bedeutsamer Teil des Studiums neben etlichen anderen.",
        "Ich sehe mich zwischen zwei Bildern. Das Thema war eines von mehreren wichtigen, und mir lag schon einiges daran, dass es seinen Platz behält.",
        "Mir lag persönlich viel daran, dass dieses Thema im Studium seinen Platz behält.",
        "Mir lag viel daran. Zwischen diesem großen Gewicht und dem Gefühl, ohne das Thema fehle mir der Kern meines Studiums, würde ich mich einordnen.",
        "Für mich war das Thema so zentral, dass mir ohne diesen Teil im Studium etwas Grundlegendes gefehlt hätte.",
    ),
    "nuetzlichkeit": (
        "Wenn ich an die Monate zurückdenke, fallen mir kaum Dinge ein, die ich von dort in den späteren Beruf mitnehmen wollte.",
        "Ganz ohne Einsatzmöglichkeit sah ich den Stoff nicht. Zwischen diesem Eindruck und etwas, das ich in seltenen Sonderfällen brauchen könnte, lag es für mich.",
        "Für die spätere Arbeit sah ich einzelne Ausnahmen, in denen das helfen könnte, und sonst wenig Verwendung.",
        "Einzelne berufliche Sonderfälle konnte ich mir vorstellen. Für mehrere gewöhnliche Aufgaben zu passen, wäre noch etwas zu hoch gegriffen. Ich lag dazwischen.",
        "Für einen Teil meines erwarteten Berufsalltags konnte ich damit etwas anfangen, für einen anderen Teil eher nicht.",
        "Bei einem Teil meiner späteren Arbeit war ein Einsatz gut vorstellbar. Zwischen diesem Nutzen und den vielen Einsatzmöglichkeiten eines häufig gebrauchten Werkzeugs sehe ich mich.",
        "Ich sah viele Gelegenheiten, das Gelernte bei meiner späteren Arbeit anzuwenden.",
        "Ich sah viele konkrete Anwendungen. Zwischen diesem Eindruck und einem Werkzeug für fast den ganzen Berufsalltag würde ich den Nutzen für mich einordnen.",
        "Ich sah das als Werkzeug, das ich bei fast allen wichtigen Schritten in meiner späteren Arbeit wieder brauchen würde.",
    ),
    "opportunitaetskosten": (
        "Für die Kursarbeit musste ich auf das, was mir sonst lieb war, kaum verzichten.",
        "Ich musste nur ganz selten etwas verschieben. Für mich lag das zwischen einem praktisch unberührten Kalender und gelegentlichen kleinen Absagen.",
        "Es ging gelegentlich ein Stück Freizeit verloren. Das meiste andere konnte ich trotzdem so planen wie sonst.",
        "Es ging mehr verloren als bloß eine einzelne Verabredung. Einen deutlichen Teil meiner Freizeit aufzugeben wäre aber schon zu viel gesagt. Ich lag dazwischen.",
        "Ein Teil der Dinge, die mir neben dem Studium wichtig waren, musste warten. Für einen anderen Teil blieb Platz.",
        "Ich sehe mich zwischen einzelnen Dingen, die der Arbeit weichen mussten, und größeren Teilen meiner Freizeit, auf die ich regelmäßig verzichtete.",
        "Ich musste für die Kursarbeit oft Dinge streichen, die ich außerhalb des Studiums gern gemacht hätte.",
        "Das andere Programm litt ziemlich oft unter den Aufgaben. Zwischen häufigen Absagen und einem Kalender, in dem fast nur noch Kursarbeit Platz hatte, sehe ich mich.",
        "Die Kursarbeit verdrängte fast alles, worauf ich mich außerhalb des Studiums gefreut hatte.",
    ),
    "benoetigte_anstrengung": (
        "Eine brauchbare Bearbeitung verlangte mir nach meinem Eindruck kaum Kraft oder Konzentration ab.",
        "Ganz ohne Mühe wäre es nicht gegangen. Für mich lag es zwischen einem fast mühelosen Durchgang und ein paar Stellen, an denen kurze Konzentration nötig war.",
        "Für das, was die Aufgaben verlangten, war nach meinem Eindruck nur ein kleiner Einsatz nötig.",
        "Ein kurzer konzentrierter Durchgang reichte nicht immer. Einen richtigen Arbeitsblock zu brauchen wäre noch zu viel gesagt. Ich lag dazwischen.",
        "Für eine ordentliche Bearbeitung war über das Semester hinweg ein merklicher, aber gut überschaubarer Einsatz nötig.",
        "Ich sehe den nötigen Einsatz zwischen einem gut überschaubaren Arbeitsblock und einer Bearbeitung, die schon ziemlich viel Kraft verlangt.",
        "Was eine brauchbare Lösung verlangte, kostete nach meinem Eindruck ziemlich viel Kraft und konzentrierte Arbeit.",
        "Es war sehr fordernd, meist gerade noch zu schaffen. Zwischen diesem Aufwand und einer für mich zu hohen Anforderung lag es insgesamt.",
        "Für eine wirklich ordentliche Bearbeitung war nach meinem Eindruck oft mehr Einsatz nötig, als ich vernünftig hätte aufbringen können.",
    ),
    "tatsaechliche_anstrengung": (
        "Was ich tatsächlich in die Übungen steckte, beschränkte sich meist auf das bloße Dabeisitzen.",
        "Ich blieb nicht ganz beim Zuhören. Zwischen dem bloßen Dabeisitzen und einem gelegentlichen eigenen Versuch würde ich meinen Einsatz einordnen.",
        "Ich habe mich nur ein bisschen in die Aufgaben hineingekniet. Beim gründlichen Überarbeiten hörte es meistens auf.",
        "Ich nahm die Arbeit öfter als nur vereinzelt selbst in die Hand. Bis zu einem regelmäßigen gründlichen Durchgang fehlte mir noch ein Stück. Ich lag dazwischen.",
        "Ich arbeitete die Aufgaben durch, ohne mich auf jede einzelne Lösung mit voller Kraft zu stürzen.",
        "Ich sehe meinen Einsatz zwischen regelmäßiger Bearbeitung und der vielen zusätzlichen Arbeit, die eine gründliche Überarbeitung mit sich bringt.",
        "Ich steckte häufig viel eigene Arbeit in die Aufgaben und in die Überprüfung meiner ersten Versuche.",
        "Viel eigene Arbeit trifft es schon recht gut. Zwischen diesem Einsatz und fast meiner ganzen verfügbaren Kraft würde ich mich einordnen.",
        "Ich steckte fast meine ganze verfügbare Kraft in die Aufgaben und ging meinen offenen Fragen beharrlich nach.",
    ),
}

# The frequency concerns an observable act or expectation on a particular
# occasion. It is neither a number supplied by the speaker nor an answer label.
# The five observations per topic let a flat trajectory and equal courses use
# distinct events as evidence.
_OBSERVATIONS = {
    "kompetenz": (
        "Ich fand {at} bei einem neuen Arbeitsblatt {f} allein den ersten sinnvollen Schritt.",
        "Ich konnte {at} beim Austausch am Tisch {f} erklären, warum mein eigener Ansatz aufging.",
        "Ich entdeckte {at} bei der Durchsicht meiner Ergebnisse {f} selbst, wo ich mich vertan hatte.",
        "Ich kam {at} bei den Zusatzaufgaben {f} ohne den Tipp auf der Rückseite weiter.",
        "Ich konnte {at} in der Kleingruppe {f} eine Rückfrage aus eigener Überlegung beantworten.",
    ),
    "begeisterung": (
        "Ich kam {at} nach einer Vorführung {f} so beschwingt raus, dass ich sofort davon erzählen wollte.",
        "Ich sprudelte {at} auf dem Weg zur Mensa {f} noch vor Ideen aus der Stunde über.",
        "Ich ertappte mich {at} beim Abendessen {f} dabei, wie ich mit leuchtenden Augen von unserem Versuch berichtete.",
        "Ich wollte {at} nach der Präsentation {f} am liebsten gleich mit anderen loslegen.",
        "Ich schrieb {at} meiner Mitbewohnerin {f} schon auf dem Heimweg, wie sehr mich die neue Idee gepackt hatte.",
    ),
    "frustration": (
        "Ich musste {at} nach einer missglückten Aufgabe {f} erst einmal vor die Tür, weil ich mich so ärgerte.",
        "Ich trug {at} den Ärger über einen verworfenen Entwurf {f} noch im Bus mit mir herum.",
        "Ich klappte {at} bei einer Sackgasse {f} vor lauter Ärger das Heft zu.",
        "Ich saß {at} nach einer Korrektur {f} eine Weile da und haderte mit meinem Versuch.",
        "Ich musste {at} bei der Überarbeitung {f} Abstand gewinnen, bevor mein Ärger mich wieder arbeiten ließ.",
    ),
    "langeweile": (
        "Ich sah {at} in der zweiten Hälfte der Stunde {f} zur Uhr, weil sich die Minuten zogen.",
        "Ich malte {at} während der Wiederholung {f} Kästchen auf meinen Block, um die Zeit herumzubringen.",
        "Ich wartete {at} bei den Besprechungen {f} darauf, dass endlich die Pause anfing.",
        "Ich zählte {at} bei den Vorführungen {f} im Kopf aus, wie lange wir noch sitzen mussten.",
        "Ich ertappte mich {at} beim Blick aus dem Fenster {f} dabei, wie ich mir das Ende der Stunde herbeiwünschte.",
    ),
    "pruefungserwartung": (
        "Ich rechnete {at} beim Blick auf einen Musterbogen {f} damit, die Fragen aus eigener Kraft beantworten zu können.",
        "Ich traute mir {at} beim Durchsprechen möglicher Prüfungsfälle {f} einen brauchbaren Lösungsweg zu.",
        "Ich dachte {at} beim Lernen {f}, dass ich auch mit einer anders formulierten Prüfungsfrage zurechtkommen würde.",
        "Ich stellte mir {at} die Prüfungssituation vor und erwartete {f}, trotz Zeitdruck einen Einstieg zu finden.",
        "Ich ging {at} bei den Probeklausuren {f} davon aus, auch den Transferteil in der richtigen Prüfung zu schaffen.",
    ),
    "freude_interesse": (
        "Ich blätterte {at} nach der Pflichtseite {f} weiter, weil ich neugierig war, wie der Fall ausgeht.",
        "Ich zog {at} in der Bibliothek {f} aus Vergnügen noch einen Band zum Thema aus dem Regal.",
        "Ich ging {at} auf dem Heimweg {f} einer Frage aus der Stunde nach, einfach weil sie mich reizte.",
        "Ich suchte mir {at} {f} einen zusätzlichen Fall aus, weil ich Lust hatte, ihn zu knacken.",
        "Ich kehrte {at} {f} aus eigener Neugier zu den Abbildungen auf dem Arbeitsblatt zurück.",
    ),
    "wichtigkeit": (
        "Ich führte das Thema {at} in der Studienrunde {f} von mir aus an, wenn es um das ging, was uns persönlich wichtig war.",
        "Ich setzte {at} bei meinen Notizen zum Lehrplan {f} neben dieses Thema ein Zeichen für Dinge, die mir besonders am Herzen lagen.",
        "Ich zählte das Thema {at} {f} zu den Teilen des Studiums, auf die ich ungern verzichten würde.",
        "Ich trat {at} bei Gesprächen über den Wahlbereich {f} dafür ein, dass diese Frage ihren Platz behält.",
        "Ich nannte {at} diese Inhalte {f}, wenn ich Freunden erklärte, worauf es mir in meinem Studium ankommt.",
    ),
    "nuetzlichkeit": (
        "Mir fiel {at} bei einer Übung {f} eine konkrete Aufgabe aus meinem Wunschberuf ein, bei der ich das verwenden könnte.",
        "Ich sah {at} in den Methodenblättern {f} etwas, das mir später bei einer Besprechung am Arbeitsplatz helfen würde.",
        "Ich notierte {at} neben einer Methode {f} eine Situation aus dem Berufsalltag, in der ich sie einsetzen könnte.",
        "Ich konnte {at} beim Gespräch über mein Praktikum {f} zeigen, wo mir das Gelernte beruflich weiterhelfen würde.",
        "Ich dachte {at} beim Durchgehen der Fälle {f} an einen konkreten Arbeitsschritt, den ich damit im Beruf erleichtern könnte.",
    ),
    "opportunitaetskosten": (
        "Ich musste {at} wegen der Kursaufgaben {f} eine Chorprobe aus meinem Kalender streichen.",
        "Ich sagte {at} {f} ein Treffen mit Freunden ab, weil am selben Abend noch eine Abgabe fertig werden musste.",
        "Ich musste {at} {f} mein freies Wochenende verkürzen, um für den Kurs weiterzuarbeiten.",
        "Ich tauschte {at} {f} den Abend am Sportplatz gegen den Platz am Schreibtisch, damit ich den Auftrag rechtzeitig fertig bekam.",
        "Ich musste {at} wegen der Vorbereitung {f} einen Besuch verschieben, auf den ich mich gefreut hatte.",
    ),
    "benoetigte_anstrengung": (
        "Ich hielt {at} bei einer normalen Übung {f} einen langen, ungestörten Arbeitsblock für nötig, um sie sauber zu lösen.",
        "Ich brauchte {at} für die Begründung auf dem Blatt {f} mehrere konzentrierte Anläufe, damit sie überhaupt schlüssig war.",
        "Ich stellte {at} beim Lesen des Pflichtteils {f} fest, dass ein schneller Durchgang für eine brauchbare Lösung viel zu wenig wäre.",
        "Ich hätte {at} für den geforderten Lösungsweg {f} meine ganze Aufmerksamkeit über längere Zeit aufbringen müssen.",
        "Ich sah {at} beim Entwurf {f}, dass für ein brauchbares Ergebnis noch gründliche Denkarbeit nötig war.",
    ),
    "tatsaechliche_anstrengung": (
        "Ich setzte mich {at} nach der Stunde {f} noch einmal hin und arbeitete meinen Lösungsweg eigenhändig neu aus.",
        "Ich nahm mir {at} in der Bibliothek {f} einen ganzen Arbeitsblock für die Überarbeitung meiner Aufgaben.",
        "Ich ging {at} zu Hause {f} selbst die Stellen noch einmal durch, an denen ich im Unterricht unsicher gewesen war.",
        "Ich arbeitete {at} {f} an einem anderen Ansatz weiter, obwohl mein erster Entwurf schon auf dem Papier stand.",
        "Ich holte {at} mein Heft {f} noch einmal heraus und überprüfte die einzelnen Schritte auf eigene Initiative.",
    ),
}

_FREQUENCY = (
    ("kein einziges Mal", "nie", "nicht ein einziges Mal", "nicht einmal", "wirklich nie"),
    ("fast nie", "so gut wie nie", "nur in seltenen Ausnahmefällen", "praktisch nie", "kaum je"),
    ("ganz selten", "nur vereinzelt", "höchstens vereinzelt", "nur ausnahmsweise", "nur an einzelnen Tagen"),
    ("eher selten", "nicht besonders oft", "nur gelegentlich", "an wenigen Tagen", "nur sporadisch"),
    ("hin und wieder", "ab und zu", "gelegentlich", "manchmal", "ab und an"),
    ("immer wieder", "wiederholt", "an etlichen Tagen", "in etlichen Fällen", "bei einigen Gelegenheiten"),
    ("recht häufig", "ziemlich regelmäßig", "an vielen Tagen", "in vielen Fällen", "recht oft"),
    ("meistens", "meist", "in der Regel", "üblicherweise", "gewöhnlich"),
    ("sehr oft", "sehr häufig", "an den meisten Tagen", "in den allermeisten Fällen", "mit wenigen Ausnahmen"),
    ("fast jedes Mal", "fast immer", "beinahe jedes Mal", "so gut wie immer", "bis auf seltene Ausnahmen"),
    ("jedes Mal", "ausnahmslos", "wirklich jedes Mal", "immer", "ohne Ausnahme"),
)
_MISSING = {None, "Missing", "keine Angabe", "not enough information"}
_LEVELS = ("1", "1-2", "2", "2-3", "3", "3-4", "4", "4-5", "5")


def evidence_passages(topic_id: str, level: str | None, trend: str | None, course: str | None,
                      rng: Random, *, courses=("Montagskurs", "Donnerstagskurs")) -> dict[str, str]:
    """Return independent first-person passages, without speaker tags or rating codes.

    The interviewer asks for the whole semester before level, which contains
    the interviewee's overall self-positioning. The separate level_detail
    can appear elsewhere in an exchange about that topic. Each timed / named
    observation addresses one occasion. Unavailable aspects have empty fields.
    """
    observations = _OBSERVATIONS[topic_id]
    if level not in _MISSING and level not in _LEVELS:
        raise ValueError(f"Unknown interview level: {level!r}")
    if trend not in _MISSING and trend not in {"Increase", "Decrease", "Constant", "Nicht-linear"}:
        raise ValueError(f"Unknown interview trend: {trend!r}")
    if course not in _MISSING and course not in {"Ja", "Nein"}:
        raise ValueError(f"Unknown interview course judgment: {course!r}")
    if (not isinstance(courses, (tuple, list)) or len(courses) != 2
            or any(not isinstance(s, str) or not s.strip() for s in courses) or len(set(courses)) != 2):
        raise ValueError("Pass two different nonempty course titles")
    result = dict.fromkeys(("level", "level_detail", "early", "middle", "late", "course_a", "course_b"), "")
    if level not in _MISSING:
        index = _LEVELS.index(level)
        result["level"] = _SELF_ASSESSMENT[topic_id][index]
        adjacent = tuple(int(n) for n in level.split("-"))
        result["level_detail"] = rng.choice(_LEVEL_EPISODES[topic_id][rng.choice(adjacent) - 1])
        centre = index + 1
    else:
        centre = rng.randint(1, 9)
    # Keep both ends inside the plausible band at the scale extremes. At a
    # middle level the contrast can span more than one frequency expression.
    step = min(2, centre, len(_FREQUENCY) - 1 - centre)
    lower, higher = centre - step, centre + step
    incidents = rng.sample(observations, len(observations))
    # Use different, equivalent phrasings even if every episode belongs to the
    # same band (a flat trajectory with equivalent courses).
    wording = {}

    def describe(phrase, occasion, strength):
        if strength not in wording:
            wording[strength] = rng.sample(_FREQUENCY[strength], len(_FREQUENCY[strength]))
        return phrase.format(at=occasion, f=wording[strength].pop())

    if trend not in _MISSING:
        if trend == "Nicht-linear":
            low_first = rng.choice((False, True))
            path = (lower, higher, lower) if low_first else (higher, lower, higher)
        else:
            path = {"Increase": (lower, centre, higher), "Decrease": (higher, centre, lower),
                    "Constant": (centre, centre, centre)}[trend]
        occasions = ("in den ersten Wochen", "um die Semestermitte", "in den letzten Wochen")
        for key, at, phrase, strength in zip(("early", "middle", "late"), occasions, incidents[:3], path, strict=True):
            result[key] = describe(phrase, at, strength)
    if course not in _MISSING:
        pair = (centre, centre) if course == "Nein" else rng.sample((lower, higher), 2)
        for key, name, phrase, strength in zip(("course_a", "course_b"), courses, incidents[3:], pair, strict=True):
            result[key] = describe(phrase, f"im Kurs „{name}“", strength)
    return result
