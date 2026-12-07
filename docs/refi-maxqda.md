# Übernahme aus MAXQDA

Stand 7.12.2026, reduzierter Umfang von M3: eine einmalige Übernahme eines MAXQDA-Projekts, das nur PDFs enthält. Geprüft mit einem Export aus MAXQDA 26. Die Projektdateien selbst liegen nicht im Repo.

```bash
uv run python tools/import_maxqda_pdf.py projekt.qdpx neues_projekt.qda
```

Das Werkzeug legt ein neues QualCoder-Projekt an. Es ist kein Menüpunkt im Programm.

## Was MAXQDA 26 in die .qdpx schreibt

- **Text-Codierungen in PDFs sind enthalten**, anders als im Handbuch beschrieben: als `PDFSelection` mit dem Rechteck um die Stelle, ohne den Text.
- **Das Rechteck zählt vom unteren Seitenrand.** Der REFI-Import von QualCoder zählt von oben und macht aus jeder Codierung eine Fläche an der falschen Stelle. Deshalb ein eigenes Werkzeug.
- **Textstelle oder Fläche:** Bei Textstellen ist `firstY` kleiner als `secondY`, bei selbst gezogenen Flächen größer.
- **Stellen über einen Seitenwechsel** stehen als zwei Rechtecke mit gleichem Code und gleicher Uhrzeit auf aufeinanderfolgenden Seiten. Sie werden wieder eine Codierung, sonst stimmt die Anzahl nicht.
- **Der Text der PDFs fehlt** (kein `Representation`). Das Werkzeug liest ihn so aus, wie QualCoder es beim Import einer PDF tut.

## Was übernommen wird

Codes mit Untercodes, Farben (ähnlichste Farbe aus der Palette von QualCoder) und Memos, PDFs, Text-Codierungen, Flächen, Kommentare zu Segmenten, Dokumentgruppen als Dateiattribut „Dokumentgruppe“.

## Was nicht genau ist

- **Anfang und Ende in der Zeile:** Bei mehrzeiligen Stellen nennt das Rechteck nur die Zeilen. Beginnt in der ersten Zeile ein Satz, beginnt die Codierung dort; endet in der letzten Zeile ein Satz, endet sie dort. Sonst gilt die ganze Zeile.
- **Stellen über zwei Spalten** und manche über einen Seitenwechsel: Das Rechteck umfasst fast die ganze Seite. Das Werkzeug nimmt den Satz, der über die Lücke läuft, gibt der Codierung ein Memo „Stelle prüfen“ und nennt sie in der Ausgabe.
- Genau würde es mit der Excel-Liste der codierten Segmente, die den Text jeder Stelle enthält (`RFI-03` in der ursprünglichen Form).

## Nicht umgesetzt

Andere Quellen als PDF (das Werkzeug bricht dann ab), interne Links (`RFI-02`; im geprüften Projekt gab es keine), freie Memos, Dokumentvariablen, Transkripte (`RFI-04`).
