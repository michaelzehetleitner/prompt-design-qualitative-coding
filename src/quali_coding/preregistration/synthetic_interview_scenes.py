"""Invented conversational material for the synthetic German interview fixture."""

import random
import re


# Each pair describes one independent recollection. Bracketed phrases are local
# alternatives that preserve the chronology and meaning of that recollection.
# Keep related prompts together so that the interviewer can stay on one subject.
_ARRIVAL = """
Was lag bei Ihnen auf dem Tisch, als Sie den Stundenplan zusammengestellt haben?
Ich hatte den [ausgedruckten Raumplan|Kalender vom letzten Semester] [neben dem Rechner liegen|neben der Tastatur ausgebreitet] und das Vorlesungsverzeichnis auf dem Bildschirm. Für „{a}“ gab es erst eine Zeile ohne Raum. Ich habe auf meinem Zettel einfach einen Strich gelassen. [Die Nummer kam dann|Die Raumangabe bekam ich schließlich] [mit einer Rundmail|über den Kursordner], und der Zettel lag tatsächlich noch an derselben Stelle.

Wie kamen Sie beim allerersten Termin an die Unterlagen?
[Vorne am Fenster|Auf einem der vorderen Tische] lag ein Stapel, aber das war nur das Blatt mit den Terminen. Ich hatte angenommen, das wären schon die Texte für die Sitzung. [Eine Frau neben mir|Der Mann am Gang] hat mir die Rückseite gezeigt. Da stand die Adresse für den Ordner, zusammen mit einem Hinweis, wie man nach einer ausgedruckten Fassung fragt.

Gab es etwas im Kalender, das sich noch vor der zweiten Woche geändert hat?
Ja, bei „{b}“ stand anfangs noch ein Zusatztermin [an einem Freitag|an einem Mittwoch]. Den hatte ich sogar schon [in meinen Papierkalender übernommen|auf die Liste an meiner Tür geschrieben]. In der ersten Sitzung stellte sich heraus, dass er zum Parallelkurs gehörte. Ich habe ihn durchgestrichen. Erst beim späteren Durchblättern fiel mir auf, warum ich an der Stelle einen ganzen Nachmittag freigelassen hatte.

Woran konnte man an der Tür erkennen, dass das der richtige Kurs war?
Da hing [ein schmaler Papierstreifen|eine Karte aus gelbem Karton] mit dem Namen des Kurses. Der Zettel vom Vormittag war dahinter noch zu sehen. Ich habe die Tür erst einen Spalt aufgemacht und nachgefragt. Drinnen saß [bereits jemand mit dem gleichen Blatt wie ich|jemand, der genau die Unterlagen vor sich hatte, die ich auch in der Hand hielt], und die Lehrperson schrieb gerade das Datum an die Tafel.

Was hatten Sie am ersten Tag dabei, das später zu Hause blieb?
Ich hatte einen dicken Ordner mit Trennblättern eingepackt. Nach der ersten Woche lagen da gerade mal [drei einzelne Seiten|zwei Handzettel] drin. Die meisten Unterlagen kamen als Datei, und für die Wege zwischen den Gebäuden reichte mir eine dünne Mappe. Den großen Ordner habe ich danach [auf die Fensterbank gestellt|ins unterste Regalfach gelegt] und erst am Semesterende wieder hervorgeholt.

Wie wurde bei der Einführung erklärt, wo spätere Änderungen stehen würden?
Die Lehrperson hat uns [die Kursseite einmal über den Beamer gezeigt|vorne am Bildschirm die Kursseite aufgerufen]. Ich saß ziemlich weit hinten und konnte den Namen des Reiters nicht lesen. Deshalb habe ich die Seite auf meinem Telefon geöffnet und mitgeklickt. Nachrichten standen unter [„Mitteilungen“|„Aktuelles“], während die Folien bei den einzelnen Sitzungsterminen abgelegt wurden. Das waren tatsächlich zwei verschiedene Stellen.
"""

_BUILDINGS = """
Können Sie den Weg zu einem Raum beschreiben, in dem Sie vorher nie gewesen waren?
Ich bin beim ersten Mal durch den Haupteingang und dann hinter [dem Getränkeautomaten|der Garderobe] die Treppe hoch. Von dort kommt man aber nur in den alten Gebäudeteil. Man muss auf halber Höhe durch [eine Feuerschutztür und über den Verbindungsgang|die Glastür und dann auf der Galerie geradeaus]. Auf dem Rückweg habe ich erst gesehen, dass unten am Nebeneingang ein Lageplan hängt.

Wo saßen Sie normalerweise, wenn der Raum nicht ganz voll war?
Meistens an der Seite, wo es einen freien Platz neben dem Tisch gab. Da konnte ich [meine Stofftasche|die Jacke] ablegen, ohne dass jemand darübersteigen musste. Einen festen Sitzplan hatten wir nicht. Wenn schon mehrere Leute zusammen an der Seite saßen, habe ich mir einfach einen Stuhl [aus der letzten Reihe an den Gang gestellt|von der Wand an den äußeren Tisch geschoben].

Was haben Sie gemacht, wenn zwei Veranstaltungen direkt hintereinander in verschiedenen Häusern lagen?
Ich habe schon vor dem Ende die Sachen, die ich nicht mehr brauchte, in der Tasche verstaut. [Den Stift|Das Heft] ließ ich noch draußen. Zwischen den Häusern gibt es [einen überdachten Gang|einen schmalen Durchgang am Hof], den habe ich an solchen Tagen genommen. Einmal traf ich dort die Lehrperson der nächsten Stunde. Wir kamen unabhängig voneinander ziemlich genau zur selben Zeit an.

Ist Ihnen aus einem vorübergehenden Raumwechsel eine Kleinigkeit in Erinnerung geblieben?
In dem Ersatzraum gab es keine durchgehende Tafel, sondern [drei kleine Flächen nebeneinander|drei einzelne weiße Tafeln an einer Schiene]. Für die Gruppenarbeit stand auf jeder Fläche etwas anderes. Ich hatte nur die Mitte abgeschrieben, bis jemand [vom Fensterplatz|aus der ersten Reihe] fragte, was mit den beiden äußeren Aufgaben sei. Danach habe ich mein Blatt quer genommen, damit alle drei nebeneinanderpassten.

Wie lief es, wenn der Raum vor Ihrem Kurs noch belegt war?
Wir haben meistens im Flur gewartet und darauf geachtet, den Durchgang freizulassen. Einmal ging die Tür schon auf, aber die Leute drinnen [stellten gerade noch Stühle zurück|packten noch eine Stellwand zusammen]. Ich war schon mit einem Fuß im Raum und bin wieder raus. Als wir schließlich reinkamen, war sogar [noch Zeit, die Fenster zu öffnen|noch ein Augenblick übrig, um das Fenster aufzumachen].

An welcher Stelle im Gebäude haben Sie sich mit anderen verabredet?
Wir sagten meistens „bei der Uhr“. Erst später haben wir gemerkt, dass es unten zwei Uhren gibt, eine [über dem Aufzug|am Treppenabsatz] und eine bei der Glastür. Seitdem [haben wir „Glastür zum Hof“ geschrieben|stand in den Nachrichten immer „Tür zum Innenhof“]. Man konnte dort von innen sehen, ob jemand noch über den Hof kam, ohne ständig auf das Telefon zu schauen.

Wie sah der Raum nach einer Sitzung aus, in der die Tische umgestellt worden waren?
Bei „{a}“ hatten wir die Tische einmal zu kleinen Inseln geschoben. An der Innenseite der Tür hing [eine Skizze|ein Foto] mit der üblichen Anordnung. Ich habe [zwei Stühle an den Rand gestellt|die Stühle erst einmal beiseitegerückt] und zusammen mit einem Kommilitonen den mittleren Tisch gedreht. Erst als wir fertig waren, passte der Wagen mit dem Bildschirm wieder durch den Gang.
"""

_NOTES = """
Wenn ich eine Seite aus Ihrem Heft aufschlagen dürfte, wie sähe die aus?
Links standen bei mir meistens einzelne Wörter und rechts ein paar Sätze dazu. Oben habe ich [das Sitzungsdatum|den Wochentag und das Datum] hingeschrieben. Einmal war die linke Spalte so voll, dass ich das Heft drehen musste, um unten noch [den Hinweis auf die nächste Sitzung|die Aufgabe für die folgende Woche] unterzubringen. Im Nachhinein erkennt man die Seite sofort an der schrägen Schrift.

Wann haben Sie zum ersten Mal in einer schon vorhandenen Datei etwas ergänzt?
Für „{b}“ gab es ein Blatt mit [einem freien Feld unter jeder Frage|breiten Rändern neben dem Text]. Ich habe mir [eine Kopie gespeichert und dort meine Notizen eingefügt|die Datei unter einem neuen Namen abgelegt und darin mitgeschrieben]. Auf dem Gerät im Kursraum hatte ich später versehentlich wieder die leere Fassung geöffnet. Seitdem steht bei meiner eigenen Kopie zusätzlich das Datum im Dateinamen.

Wie haben Sie sich eine Stelle gemerkt, auf die Sie später zurückkommen wollten?
Ich hatte [kleine blaue Klebezettel|schmale Papierstreifen] in der Hülle vom Heft. Die steckten dann quer zwischen den Seiten, damit oben ein Stück herausragte. Bei einem Text waren es am Ende so viele, dass das auch nicht mehr geholfen hat. Da habe ich vorne [die drei Seitenzahlen notiert|nur noch die Nummern der Seiten hingeschrieben], um die es im Gespräch tatsächlich ging.

Erinnern Sie sich an eine Tafelanschrift, die auf dem Papier anders aussah?
An der Tafel war [ein Pfeil außen herumgeführt|eine Klammer über zwei Spalten gezogen]. Auf meinem Blatt hatte ich vorher schon alles enger untereinander geschrieben, da war außen kein Platz mehr. Ich habe deshalb [kleine Buchstaben an die beiden Stellen gesetzt|zwei passende Sternchen an den Rand gemalt] und darunter erklärt, wie sie zusammengehören. Das sah anders aus, aber die Verbindung war beim Nachlesen noch da.

Wie handhabten Sie Abkürzungen, die im Kurs nur mündlich erklärt wurden?
Bei der ersten Nennung habe ich das Wort ausgeschrieben und die Kurzform dahintergesetzt. Bei einem Ausdruck war ich mit dem Schreiben zu spät. Neben mir hatte jemand [nur die erste Silbe|die drei Anfangsbuchstaben] notiert. [In der Pause haben wir im Inhaltsverzeichnis nachgesehen|Am Ende der Stunde haben wir kurz ins Stichwortregister geschaut] und die ausgeschriebene Form an den Rand gesetzt.

Was wurde aus den losen Blättern, die man gelegentlich ausgeteilt bekam?
In meiner Mappe gab es [vorne eine durchsichtige Tasche|hinten ein schmales Steckfach]. Da kamen die Blätter erst einmal rein, auch wenn sie [zu einem anderen Termin|zu einer anderen Arbeitsgruppe] gehörten. Zu Hause habe ich sie nach dem Datum eingeordnet. Bei einem Blatt fehlte das Datum ganz. Ich konnte es nur noch an der Aufgabe auf der Rückseite zuordnen.

Welche Informationen blieben bei Ihnen eher auf Papier als auf dem Rechner?
Raumnummern und Uhrzeiten habe ich oft einfach auf den oberen Rand vom Heft geschrieben. Beim Termin [in der Stadtbibliothek|im Seminarhaus] konnte ich draußen das Display in der Sonne kaum lesen. Da habe ich tatsächlich das Heft aus der Tasche geholt und die Hausnummer nachgeschaut. [Die Postleitzahl hätte ich dort gar nicht gebraucht|Aufgeschrieben hatte ich mir auch noch den Eingang zum Hof].
"""

_LIBRARY = """
Wie lief das bei Ihnen ab, wenn Sie ein Buch aus dem Regal holen wollten?
Ich habe mir im Katalog [die Signatur abgeschrieben, erst die Buchstaben, dann die Ziffern|die Regalnummer notiert und den Titel direkt dahintergeschrieben]. Im Regal stand an der erwarteten Stelle [ein dünner Stellvertreter|ein Kärtchen in einer Plastikhülle]. Darauf war vermerkt, dass das Buch im Lesesaal lag. Ich bin also wieder eine Etage hoch und habe es mir dort für die Zeit bis zur nächsten Veranstaltung angesehen.

Welche Ausgabe nahmen Sie, wenn von einem Text mehrere Auflagen im Regal standen?
Ich hatte eine Seitenangabe aus dem Kurs und zwei fast gleich aussehende Bücher vor mir. In der neueren Ausgabe begann das Kapitel [ein paar Seiten früher|erst nach einem zusätzlichen Vorwort]. Ich habe deshalb [die Überschrift verglichen und mir neben die Seitenzahl die Auflage geschrieben|die Kapitelanfänge verglichen und auf meinem Zettel die Ausgabe ergänzt]. Beim gemeinsamen Nachschlagen konnten wir so sagen, über welchen Absatz wir gerade redeten.

Wie war das mit den Schließfächern vor dem Lesesaal?
Für die älteren Fächer brauchte man noch eine Münze. Ich hatte an dem Tag nur [zwei kleine Münzen|einen Schein] dabei und das passte nicht. Am Schalter bekam ich [gegen meinen Bibliotheksausweis einen Chip|einen kleinen Chip und habe meinen Ausweis dagelassen]. Als ich wieder rausging, habe ich ihn zurückgebracht. In der Zwischenzeit hatte mein Ausweis dort tatsächlich in einem kleinen Umschlag mit der Fachnummer gelegen.

Gab es einen Platz, den Sie eher zum kurzen Nachschlagen benutzt haben?
Bei den Zeitschriften stehen [ein paar hohe Tische ohne normale Stühle|zwei schmale Tische, an denen man im Stehen blättert]. Wenn ich nur einen [Titel|Verlagsnamen] prüfen wollte, habe ich mich dort mit dem Heft hingestellt. Für längere Sachen ging ich in einen anderen Raum. An einem der Stehtische lag oft noch ein Bleistift an einer Schnur, wie man ihn sonst vom Ausfüllen von Formularen kennt.

Was passiert eigentlich mit einem Buch, das man im Lesesaal nur kurz benutzt?
Ich wollte es beim ersten Mal wieder selbst einsortieren. An der Regalwand klebte aber ein Hinweis auf [den grauen Wagen|das Ablagebrett] neben dem Eingang. Da sollte man benutzte Bücher hinlegen. Auf dem Weg dorthin habe ich [die Signatur noch mal mit meinem Zettel verglichen|die Nummer vom Buchrücken noch ins Heft geschrieben], weil ich mir den Titel für eine spätere Sitzung merken wollte.

Wie fanden Sie eine Zeitschrift, deren einzelnen Beitrag Sie schon kannten?
Der Katalog zeigte mir zunächst nur den Titel der ganzen Zeitschrift. Ich habe nach dem Jahrgang geschaut und dann den gebundenen Band gesucht. Auf dem Rücken stand [eine Spanne von Monaten|die Nummer der ersten Ausgabe]. Im Band selbst musste ich [bis zum Inhaltsverzeichnis des richtigen Hefts blättern|erst die richtige Heftnummer und darin das Verzeichnis suchen]. Erst dort tauchte die Überschrift des Beitrags auf.

Haben Sie einmal etwas abholen müssen, das für Sie bereitgelegt worden war?
Ich bekam eine Nachricht, dass die Bestellung da sei, und stand zunächst an der normalen Ausleihe. Für bereitgelegte Bücher gab es aber ein eigenes Regal [bei den Fenstern|hinter dem Schalter]. Die Namen standen nicht offen dran, nur Nummern. Ich habe die Nachricht aufgerufen, meinen Zettel mit der Nummer gefunden und [das Buch am Automaten verbucht|am Automaten die Ausleihe auf meinen Namen gebucht].
"""

_GROUPS = """
Wie kam es dazu, dass Sie in einer bestimmten Arbeitsgruppe gelandet sind?
Auf jedem Tisch lag ein Kärtchen mit [einem Symbol|einem Buchstaben]. Beim Reinkommen hatten wir passende Zettel bekommen. Ich saß zunächst noch an meinem üblichen Platz und habe erst nach der Erklärung den Tisch gewechselt. Am Ende waren wir zu viert. Zwei aus der Runde kannten sich schon, die anderen Namen haben wir [auf das Aufgabenblatt geschrieben|in die vierte Zeile auf dem Bogen gesetzt].

Wer hat bei gemeinsamen Treffen eigentlich die Absprachen festgehalten?
Beim ersten Treffen hatte ich das freie Blatt vor mir, also habe ich mitgeschrieben. Neben jeden Punkt kam [ein Kürzel|der Vorname] von der Person, die etwas mitbringen wollte. Danach habe ich ein Foto davon in die Gruppe gestellt. [Beim nächsten Treffen hatte jemand das Foto ausgedruckt|Eine Woche später brachte jemand einen Ausdruck von dem Foto mit], und wir haben auf dem Ausdruck einfach weitergeschrieben.

Wie ging Ihre Gruppe vor, wenn nicht alle zur selben Zeit kommen konnten?
Wir hatten einmal nur etwa zwanzig Minuten zu dritt, bevor die nächste Person dazukam. Deshalb haben wir [die Materialliste|die Reihenfolge der Beiträge] zuerst durchgesehen und die offenen Punkte [auf einem zweiten Blatt gesammelt|am Rand auf einen eigenen Zettel geschrieben]. Als die vierte Person kam, musste niemand von vorne anfangen. Ich habe kurz das Blatt herumgedreht und gezeigt, welche Zeilen noch leer waren.

Was stand auf dem Tisch, wenn Sie gemeinsam an einem Entwurf saßen?
In der Mitte lag ein Ausdruck, und jede Person hatte einen anderen Stift. Mein Stift war [grün|violett], das weiß ich noch, weil er beim Kopieren so hell herauskam. Wir haben Ergänzungen erst außen an den Rand geschrieben. [Erst danach hat eine Person die Änderungen am Rechner eingetragen|Nach der Runde hat jemand den Rechner herangezogen und die Ergänzungen eingetippt], während die anderen die Stellen auf dem Papier noch einmal durchgingen.

Können Sie sich an eine Übergabe zwischen zwei Leuten in der Gruppe erinnern?
Ich hatte eine Datei vorbereitet und musste vor dem Ende des Treffens los. Auf einen Zettel habe ich geschrieben, welche [Tabelle noch leer war|Bildunterschrift noch fehlte]. [Den habe ich unter die Tastatur geschoben und kurz Bescheid gesagt|Der Zettel lag dann neben der Maus, und beim Rausgehen habe ich noch darauf gezeigt]. Abends kam die Ergänzung zurück. An dem Zettel hing dann auf dem Foto noch eine zweite handschriftliche Notiz.

Wie haben Sie bei einer Gruppenpräsentation den Wechsel zwischen den Beiträgen geregelt?
Wir haben am Anfang einmal nur die Übergänge gesprochen. Ich war nach [der kurzen Einführung|der Beschreibung des Materials] dran und hatte das erste Wort meines Abschnitts auf eine Karte geschrieben. Die Person vor mir [legte ihre Karte auf den Tisch|drehte ihre Karte mit der Schrift nach unten], das war unser Zeichen. Wir brauchten deshalb keinen Satz darüber, wer jetzt als Nächstes das Wort bekommt.

Wo notierte Ihre Gruppe Fragen, die sich erst während der Arbeit ergaben?
Wir hatten am Ende des Dokuments einen Abschnitt mit kleinen Strichen. Eine Frage dort betraf [das Datum auf dem Deckblatt|die Schreibweise eines Titels]. Ich habe sie in der nächsten Sitzung vorgelesen und die Antwort [direkt dahintergesetzt|in die Zeile daruntergeschrieben]. Als wir später die Fassung für die Abgabe erstellt haben, haben wir den Abschnitt als Ganzes herausgenommen.
"""

_MATERIAL = """
Ist Ihnen von einer Vorführung etwas abseits des eigentlichen Inhalts im Gedächtnis geblieben?
Die Lehrperson hatte zwei Fassungen von einem Schaubild dabei, eine auf Papier und eine an der Wand. Auf Papier war [die Linie am unteren Rand|ein kleines Kästchen neben dem Titel] noch zu sehen, auf der Leinwand aber abgeschnitten. Ich war mit dem Ausdruck neben dem Projektor und habe ihn kurz hochgehalten, [damit die Leute dahinter wussten|damit man auch von den hinteren Plätzen sehen konnte], wo die Abbildung eigentlich aufhörte.

Wie sah eine Aufgabe aus, bei der Sie Gegenstände statt eines Texts vor sich hatten?
Auf dem Tisch lag ein Umschlag mit [Fotokarten|bedruckten Pappstreifen], [alle etwa so groß wie Postkarten|ungefähr handtellergroß und mit abgerundeten Ecken]. Wir sollten sie nach einem selbst gewählten Merkmal ordnen und unsere Einteilung aufschreiben. Ich habe zuerst nach der Beschriftung geschaut, mein Gegenüber nach dem Bild. Auf unserem Blatt standen deshalb am Ende zwei Anordnungen, mit einem kleinen Lageplan für jede.

Was haben Sie von einem Rundgang mit zurück in den Kurs gebracht?
Wir hatten einen Ausschnitt vom Geländeplan auf einem Klemmbrett. Unterwegs habe ich [die überklebten Schilder|die unterschiedlichen Wegepfeile] eingezeichnet und an zwei Stellen einfach einen Kreis gemacht. Im Raum haben wir [die Pläne auf die Fensterbank gelegt|die Blätter mit Klammern an eine Schnur gehängt]. Bei einem Kreis wusste ich erst durch einen Blick auf das Foto wieder, welchen Eingang ich gemeint hatte.

Wie lief ein Termin, bei dem es auf die genaue Reihenfolge ankam?
Wir hatten einzelne Arbeitsschritte auf kleinen Karten und sollten sie zunächst auf dem Tisch auslegen. Ich habe meine Karte mit [der Materialausgabe|der Rückgabe des Bogens] [an den Rand geschoben|erst einmal beiseitegelegt], damit wir die Mitte umsortieren konnten. Jemand hat zum Schluss die ganze Reihe fotografiert. Das Foto war unsere Unterlage für die Besprechung, die Karten gingen zurück in den Umschlag.

Gab es etwas, das Sie nur über Kopfhörer bearbeiten konnten?
In einem Nebenraum stand ein Rechner mit einer kurzen Aufnahme. Ich habe einen Abschnitt [zweimal abgespielt|noch einmal von der Zeitmarke aus gestartet], weil ich eine Stelle [auf dem Aufgabenblatt markieren|auf unserem Bogen eintragen] sollte. Draußen wartete schon die nächste Person. [Bevor ich aufgestanden bin, habe ich die Aufnahme|Zum Schluss habe ich das Stück] an den Anfang gesetzt und den Hörer wieder neben die Tastatur gelegt.

Welche Rolle spielte eine Uhr bei einer der praktischen Übungen?
Für eine Beobachtungsaufgabe hatten wir kurze Zeitabschnitte vereinbart. Ich saß neben der Uhr und gab immer ein Zeichen, damit die anderen [auf dem Bogen eine neue Zeile anfingen|den Strich für den nächsten Abschnitt zogen]. Einmal war [die nächste Gruppe schon vor der Tür|auf dem Flur eine Durchsage zu hören]. Wir haben die Unterbrechung in der letzten Spalte vermerkt und dann weitergemacht.

Wissen Sie noch, wie unterschiedliche Ergebnisse aus einer Übung nebeneinandergelegt wurden?
Die Bögen hatten keine Namen, nur [ein farbiges Eck|eine Nummer oben rechts]. Alle kamen [auf einen langen Tisch|in zwei Reihen auf die Fensterbank], und wir gingen einmal der Reihe nach daran vorbei. Beim zweiten Durchgang habe ich die Zeile aus meinem eigenen Bogen wiedererkannt. Für die Besprechung haben wir uns auf die Kennzeichen bezogen und die Bögen liegen lassen.
"""

_BETWEEN = """
Was konnte man in einer kurzen Pause zwischen zwei Terminen überhaupt erledigen?
Bei mir reichte die Zeit ungefähr für den Weg zur Garderobe und wieder zurück. Einmal sollte ich noch [einen Schlüssel am Empfang abgeben|ein Buch in den Rückgabekasten werfen]. Dafür bin ich außen um das Gebäude gegangen. Als ich wieder im Raum ankam, standen [die Stühle schon anders|die Stuhlreihen bereits quer zum Fenster], weil wir für den zweiten Teil des Termins die Plätze wechseln sollten.

Woran orientierten Sie sich mittags, wenn sich der nächste Kurs nach hinten verschoben hatte?
Ich habe geschaut, wann in der Mensa die Ausgabe schließt. An einem Tag stand auf der Tafel noch das Gericht vom Vormittag, aber am Schalter gab es schon [Nudeln mit Gemüse|Reis mit Bohnen]. Wir haben uns [mit den Tabletts an den Rand gesetzt|an einen kleinen Tisch neben der Rückgabe gesetzt], weil eine Person aus unserer Runde nach dem Essen direkt zur Arbeit musste.

Kam einmal jemand von außerhalb für einen Termin an die Hochschule?
Bei uns war eine Person zu Gast, die das Gebäude nicht kannte. Ich war etwas früher da und habe [am Seiteneingang|bei der Infotafel] gewartet. Auf dem Weg zum Raum wollte sie wissen, wo man nachher ein Taxi rufen kann. Das konnte ich ihr [vom Fenster im Treppenhaus aus zeigen|zeigen, als wir am Fenster im ersten Stock vorbeigingen]. Dann sind wir zusammen in den Kurs gegangen.

Was geschah mit Nachrichten, die genau während einer Sitzung hereinkamen?
Mein Telefon lag normalerweise mit dem Bildschirm nach unten in der Tasche. In der Pause habe ich es einmal herausgeholt, weil unsere Gruppe einen Raum für später suchte. Da waren schon [zwei Zimmernummern|mehrere Uhrzeiten] im Gespräch. Ich habe nur [den letzten Stand abgeschrieben|mir die letzte Nachricht mit der Angabe herausgesucht] und eine kurze Rückfrage geschickt, welche Angabe jetzt gelten sollte.

Hatten Sie einen Ort für die Zeit zwischen zwei weit auseinanderliegenden Terminen?
Wenn ich länger warten musste, saß ich manchmal im Gang neben dem Innenhof. Dort gab es [eine breite Holzbank|eine Nische mit zwei Stühlen] und eine Steckdose. Von meinem Platz aus sah ich die Menschen auf dem Weg zur Mensa. Einmal habe ich dort fast eine ganze Pause damit verbracht, [die losen Seiten in meiner Mappe neu zu sortieren|die Handzettel nach Fächern und Datum zu ordnen].

Können Sie einen Regentag auf dem Campus aus dem Gedächtnis beschreiben?
Bei der Tür standen tropfende Schirme in einem Eimer, und ich habe meinen zusammengefaltet [unter den Stuhl gelegt|seitlich an die Tischkante gehängt]. Auf dem Rückweg kam ich an einer Baustelle vorbei, wo [ein Brett|eine Gummimatte] über einer großen Pfütze lag. Später hatte mein Heft einen feuchten Rand. Die Tasche war auf der Seite, die am Mantel lag, noch nass gewesen.

Wie verlief ein Tag, an dem Sie für etwas nur ganz kurz noch einmal zurückmussten?
Ich war schon [an der Haltestelle|auf dem Weg zum Fahrradständer], als mir einfiel, dass mein Ladekabel an der Steckdose hing. Die nächste Gruppe war noch nicht da. Die Tür stand offen und ich konnte es einfach holen. Erst auf dem zweiten Weg nach draußen habe ich gesehen, dass jemand [eine passende weiße Kappe|die kleine Schutzhülle vom Stecker] neben das Kabel gelegt hatte.
"""

_WRITING = """
Was passiert bei Ihnen zwischen einem ersten Stichwort und einem fertigen Absatz?
Bei einer Aufgabe hatte ich erst eine Frage oben auf die Seite geschrieben und darunter einzelne Wörter gesammelt. Dann habe ich die Wörter mit [kleinen Zahlen|farbigen Punkten] sortiert und den ersten Satz unter die Liste gesetzt. [In der Datei blieb die Liste eine Weile darüber stehen|Die Stichwörter blieben erst einmal über dem Text stehen]. Gelöscht habe ich sie erst, als ich den Absatz im Zusammenhang gelesen hatte.

Erzählen Sie von einer Stelle, bei der das Layout die Arbeit bestimmt hat.
Für eine Übersicht gab es eine Vorlage im Hochformat. Meine Tabelle war [eine Spalte zu breit|durch die langen Überschriften zu groß], und beim Ausdruck war rechts etwas abgeschnitten. Ich habe die Tabelle [auf eine eigene Seite im Querformat gezogen|auf eine Seite für sich gelegt und die Seite gedreht]. Dafür musste ich die Seiten davor und dahinter neu nummerieren. Am Ende war das leichter nachzuvollziehen als die erste Fassung.

Wie kennzeichneten Sie Sätze, deren Herkunft Sie später noch prüfen wollten?
Ich habe hinter solche Sätze zwei eckige Klammern gesetzt und darin [eine Seitenzahl mit Fragezeichen|den Anfang vom Titel] notiert. Beim nächsten Bibliotheksbesuch konnte ich gezielt in den Unterlagen nachsehen. Einmal stand auf meinem Zettel bloß ein Nachname. Da bin ich [das Literaturverzeichnis am Ende des Kursblatts durchgegangen|die Literaturliste vom Semesterbeginn von oben nach unten durchgegangen] und habe den Titel dort gefunden.

Wann haben zwei Fassungen derselben Datei eine Rolle gespielt?
In „{a}“ sollte einmal nur ein kleiner Abschnitt neu eingereicht werden. Ich hatte [die erste Fassung und die überarbeitete Kopie in demselben Ordner|beide Fassungen nebeneinander auf dem Schreibtisch vom Rechner abgelegt]. An den Namen allein konnte man [auf dem kleinen Display|in der schmalen Spalte] das Datum nicht sehen. Ich habe beide geöffnet und den letzten Absatz verglichen, bevor ich die richtige Fassung hochgeladen habe.

Welche Spuren hinterließ eine Rückmeldung auf Ihrem Papier?
Auf meinem Ausdruck war eine Wellenlinie unter [einem Übergang|einer Zwischenüberschrift] und am Rand stand nur eine kurze Frage. Ich habe die Stelle [daneben mit Bleistift neu formuliert|auf der freien Hälfte der Seite mit einem dünnen Stift umgeschrieben]. Später am Rechner habe ich die beiden Fassungen laut nebeneinander gelesen und die neue eingetragen. Auf dem Papier konnte man hinterher noch gut sehen, was ursprünglich dort gestanden hatte.

Wie brachten Sie ein Bild und die dazugehörige Beschreibung wieder zusammen?
Bei einer Dokumentation lagen alle Bilder in einem Ordner und hatten die Nummern von der Kamera. Ich hatte [die Bildnummern|die letzten drei Ziffern] auf den Rand meines Bogens geschrieben. Zweimal war derselbe Gegenstand zu sehen, [einmal von oben und einmal von der Seite|auf einer Übersichtsaufnahme und noch einmal von der Seite]. Für die Beschreibung brauchte ich die Aufnahme von der Seite, weil nur dort die Beschriftung lesbar war.

Womit haben Sie einen Text für jemanden aufbereitet, der nicht im Kurs saß?
Für einen Aushang sollten wir einen Absatz aus unserem Arbeitsblatt übernehmen. Darin kamen zwei Wörter vor, die wir in der Sitzung vorher erklärt bekommen hatten. Ich habe [den ersten Ausdruck ausgeschrieben|die Abkürzung durch das volle Wort ersetzt] und einen Verweis auf das Blatt entfernt. Auf dem Aushang gab es ja [keine Rückseite mit den Erläuterungen dazu|keine zweite Seite, auf der man hätte nachschlagen können].
"""

_EQUIPMENT = """
Gab es eine Gelegenheit, bei der ein Ausdruck erst beim zweiten Anlauf stimmte?
Der erste Ausdruck war auf beiden Seiten bedruckt, obwohl wir die Seiten nebeneinander auf den Tisch legen wollten. Ich habe beim Gerät [die Einstellung für einzelne Blätter gesucht|noch einmal den Auftrag am Bildschirm geöffnet]. Die erste Fassung wurde hinterher trotzdem verwendet. Wir haben sie [zusammengeheftet und bei den restlichen Unterlagen als Exemplar zum Nachschlagen abgelegt|mit einer Büroklammer an den Umschlag geheftet, in den später die einzelnen Blätter kamen].

Was erinnern Sie von dem Moment, bevor eine Präsentation auf der Wand erschien?
Ich stand neben dem Pult und konnte den Rechner sehen, auf der Wand war aber noch das Bild mit der Raumnummer. Am Pult lag eine kleine Anleitung [mit drei Zeichnungen|auf einer laminierten Karte]. [Die Person am Rechner hat die Eingangsquelle gewechselt|Die Lehrperson hat auf die Taste für den angeschlossenen Rechner gedrückt]. Ich habe von der Seite nur kurz gesagt, als die erste Folie auch hinten zu sehen war.

Wie haben Sie Dokumente gescannt, bei denen zwei Seiten nicht dicht nebeneinanderlagen?
Im Kopierraum stand ein Gerät, bei dem man die Seiten von oben aufnimmt. Ich habe [einen dunklen Papierstreifen zwischen die beiden Blätter gelegt|die Blätter auf einem Stück dunklen Karton ausgerichtet], damit man die Ränder später erkennen konnte. Am Bildschirm war [eine Ecke schief|noch ein Stück von meiner Hand] zu sehen. Die eine Seite habe ich neu aufgenommen, bevor ich die Datei gespeichert habe.

Ergibt sich aus Ihrem Kurs noch eine Geschichte mit einem ausgeliehenen Gerät?
Für einen Termin hatten wir einen kleinen Lautsprecher ausgeliehen. Bei der Ausgabe wurde auf einer Liste abgehakt, dass [das kurze Kabel|das Netzteil] mit dabei war. Nach dem Termin stand ich mit der Tasche wieder am Schalter. Wir haben [alles auf die Ablage gelegt|den Inhalt der Tasche auf dem Tresen ausgebreitet], und die Person hinter dem Schalter ist die Liste in umgekehrter Reihenfolge durchgegangen.

Wo landeten die Aufnahmen, die Sie im Kurs selbst gemacht hatten?
Wir sollten nur die Tafel und unsere eigenen Materialien aufnehmen. Meine Bilder waren anfangs noch [zwischen den privaten Fotos auf dem Telefon|in der normalen Bilderansicht zwischen den Aufnahmen vom Wochenende]. Am Abend habe ich sie nach [den Uhrzeiten|der Reihenfolge im Heft] aussortiert und in den Kursordner kopiert. Dabei ist mir ein verwackeltes Foto aufgefallen. Auf dem nächsten war dieselbe Tafel zum Glück noch einmal ganz zu sehen.

Welche Unterschiede bemerkten Sie zwischen der Ansicht im Kursraum und Ihrem Gerät zu Hause?
Eine Abbildung hatte im Raum zwei klar getrennte Flächen. Auf meinem Bildschirm sahen die Farben fast gleich aus. Ich habe deshalb auf [die gestrichelte Linie|die Buchstaben bei den Achsen] geachtet, die ebenfalls eingetragen waren. Bei meinen Notizen zu Hause habe ich [die Bezeichnungen aus der Legende übernommen|die beiden Beschriftungen wörtlich aus der Legende abgeschrieben]. So konnte ich die Stellen später auch auf einem Schwarzweißausdruck auseinanderhalten.

Wie ging es weiter, als Sie einmal nur einen Teil einer Datei brauchten?
Für die Sitzung brauchten wir aus einem langen Dokument nur die letzten Seiten. Ich habe sie [am Rechner in der Bibliothek|an meinem Laptop] als eigene Datei abgespeichert. [Die Seitenzählung am unteren Rand blieb dabei die alte|Unten auf den Blättern stand weiterhin die Seitenzahl vom langen Dokument]. Auf den Ausdruck habe ich deshalb oben noch die Nummer vom ursprünglichen Arbeitsblatt geschrieben, damit sich das im Kurs richtig zuordnen ließ.
"""

_CLOSING = """
Was wurde am letzten Termin tatsächlich noch im Raum erledigt?
Wir hatten am Schluss noch [ein Bündel Moderationskarten|ein paar beschriftete Mappen] auf dem Fensterbrett liegen. Jede Person sollte sich [die eigenen Sachen heraussuchen|die Unterlagen aus der eigenen Gruppe mitnehmen]. Ich hatte anfangs nur meinen Nachnamen draufgeschrieben und musste kurz suchen. Während wir zusammenräumten, hat die Lehrperson den Termin für die Rückgabe der übrigen Unterlagen an die Tafel geschrieben.

Wie unterschieden Sie zum Schluss Materialien aus den zwei Kursen?
Die Mappen von „{a}“ und „{b}“ sahen äußerlich fast gleich aus. Ich habe bei der einen [den Anfangsbuchstaben|einen kleinen Kreis] auf den Rücken geschrieben. Bei der anderen blieb der Aufkleber vom Semesterbeginn. Als ich alles aus dem Rucksack genommen habe, war noch ein loses Blatt dazwischen. [An der Kopfzeile konnte ich sehen|Am Datum unter der Überschrift sah ich noch], in welche Mappe es gehörte.

Welche Unterlage haben Sie am Ende noch einmal aus einer Nachricht herausgesucht?
Ich brauchte eine Bestätigung für einen Termin und hatte sie irgendwann als Anhang bekommen. In meiner Suche tauchten erst nur Nachrichten auf, in denen dasselbe Datum stand. Über [den Betreff der ersten Einladung|den Namen des Anhangs] fand ich dann die richtige. Ich habe die Bestätigung [in den Ordner mit den Kursunterlagen gelegt|zusammen mit den übrigen Unterlagen aus dem Kurs abgelegt].

Wie sah das Einsammeln von geliehenem Material zum Schluss aus?
Am Ausgang standen zwei Kisten. Die eine war für [die Karten|die Klemmbretter] und die andere für Stifte und Kleinteile. Ich habe [noch einen einzelnen Stift auf dem Boden unter unserem Tisch gefunden|beim Zurückstellen meines Stuhls noch einen Stift vom Boden aufgehoben]. Als ich ihn vorne abgegeben habe, stand die Schachtel mit den übrigen Stiften schon in der größeren Kiste und man konnte den Deckel schließen.

Was blieb auf Ihrem Schreibtisch zurück, als der letzte Kurstag vorbei war?
Da lag noch [ein gefaltetes Programm|ein Zettel mit einer Zimmernummer] [zwischen dem Kalender und der Lampe|ein Stück unter der Schreibtischunterlage]. Ich habe erst ein paar Tage später aufgeräumt und den Zettel wieder in der Hand gehabt. Auf der Rückseite stand eine Adresse, die ich noch brauchte. Die habe ich in mein Heft übernommen, bevor ich das lose Papier weggelegt habe.

Gibt es einen kleinen Handgriff, an dem Sie das Ende des Semesters festmachen?
Ich nehme [die alten Termine aus der Wochenansicht, die neben meinem Tisch hängt|die Zettel mit den Kursterminen von der Pinnwand neben meinem Tisch]. Bei einem Termin hatte ich nur [ein Fragezeichen|einen Pfeil zum Freitag] eingetragen und musste noch einmal im Kalender nachsehen, was damit gemeint war. Das Blatt vom Semester habe ich dann zusammengefaltet. Es steckt jetzt vorne in der Mappe, gleich vor dem ersten ausgeteilten Arbeitsblatt.
"""

_MIDDLE_BLOCKS = (_BUILDINGS, _NOTES, _LIBRARY, _GROUPS, _MATERIAL, _BETWEEN, _WRITING, _EQUIPMENT)
_ALTERNATIVE = re.compile(r"\[([^\[\]]+)\]")


def scene_turns(rng: random.Random, courses: tuple[str, str]) -> list[tuple[str, str]]:
    """Return a new, seeded sequence of contextual interview questions and answers.

    The opening and closing frame the conversation. Middle topics and the
    recollections within them vary by interview. No survey labels enter here.
    """
    def render(line: str) -> str:
        varied = _ALTERNATIVE.sub(lambda match: rng.choice(match[1].split("|")), line)
        return varied.format(a=courses[0], b=courses[1])

    middle = list(_MIDDLE_BLOCKS)
    rng.shuffle(middle)
    turns = []
    for block in (_ARRIVAL, *middle, _CLOSING):
        recollections = block.strip().split("\n\n")
        rng.shuffle(recollections)
        for recollection in recollections:
            question, answer = recollection.splitlines()
            turns.append((render(question), render(answer)))
    return turns
