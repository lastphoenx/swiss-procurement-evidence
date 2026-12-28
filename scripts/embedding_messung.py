#!/usr/bin/env python3
"""Misst, wie gut Embedding-Modelle Beschaffungsfragen den richtigen Textstellen zuordnen. Nur Python 3.9+, keine Installation.

Alle Texte sind erfunden. Gemessen wird je Modell und Variante:
  Treffer@1   steht die richtige Stelle an erster Position?
  Treffer@3   steht eine richtige Stelle unter den ersten drei?
  MRR         mittlerer Kehrwert des Rangs der ersten richtigen Stelle (1,0 ist perfekt)
  Abstand     mittlere Ähnlichkeit zur besten richtigen minus zur besten falschen Stelle (grösser ist besser)
Varianten: ohne Anweisung / mit Anweisung vor der Frage (wie von Qwen3-Embedding empfohlen) / auf 1024 Dimensionen gekürzt.

Aufruf (Werte wie in secrets.env, nie in den Chat):
    set -a; . ./secrets.env; set +a
    python3 embedding_messung.py            # beide Modelle
    python3 embedding_messung.py --details  # zusätzlich die falsch beantworteten Fragen
Optional: CHECK_EMBED_MODELS="Qwen3-Embedding-4B,harrier-oss-v1-0.6b" (Komma getrennt).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

URL = (os.environ.get("SPE_LLM_URL") or os.environ.get("CHECK_URL", "")).rstrip("/")
TOKEN = os.environ.get("SPE_LLM_API_KEY") or os.environ.get("CHECK_TOKEN", "")
MODELS = [
    m.strip() for m in os.environ.get("CHECK_EMBED_MODELS", "Qwen3-Embedding-4B,harrier-oss-v1-0.6b").split(",") if m.strip()
]
DETAILS = "--details" in sys.argv
INSTRUCT = "Instruct: Given a supplier question about tender documents, retrieve the passages that answer it\nQuery: "

DOCS = {
    "D01": "Sämtliche produktiven Daten müssen in der Schweiz gespeichert werden.",
    "D02": "Sicherungskopien dürfen in einem Rechenzentrum innerhalb des EWR abgelegt werden, sofern sie verschlüsselt sind.",
    "D03": "Die Lösung unterstützt die Anmeldung über SAML 2.0 oder OpenID Connect.",
    "D04": "Administrative Zugriffe erfordern eine Mehrfaktor-Authentisierung.",
    "D05": (
        "Die Verfügbarkeit des Produktivsystems beträgt mindestens 99,5 Prozent pro Kalenderjahr, "
        "gemessen ohne angekündigte Wartungsfenster."
    ),
    "D06": (
        "Geplante Wartungsarbeiten sind mindestens fünf Arbeitstage im Voraus anzukündigen und "
        "finden ausserhalb der Bürozeiten statt."
    ),
    "D07": "Störungen der Priorität 1 werden innert 30 Minuten während der Servicezeiten beantwortet.",
    "D08": "Die Servicezeiten sind Montag bis Freitag von 07.30 bis 17.30 Uhr, ausgenommen kantonale Feiertage.",
    "D09": "Die Lösung ist mandantenfähig; Daten verschiedener Organisationseinheiten sind logisch getrennt.",
    "D10": "Fachdaten sind über eine dokumentierte REST-Schnittstelle im JSON-Format abrufbar.",
    "D11": "Die Weboberfläche erfüllt die Anforderungen der Richtlinie WCAG 2.1 auf Stufe AA.",
    "D12": "Die Benutzeroberfläche steht auf Deutsch zur Verfügung; Englisch ist wünschenswert.",
    "D13": "Der Quellcode der individuell entwickelten Software geht mit dem Zuschlag in das Eigentum der Auftraggeberin über.",
    "D14": "Eingesetzte Drittkomponenten dürfen nur unter Lizenzen stehen, die den Betrieb ohne zusätzliche Kosten erlauben.",
    "D15": "Der Beizug von Subunternehmern ist der Auftraggeberin vorgängig schriftlich zu melden.",
    "D16": "Die Anbieterin weist mindestens zwei vergleichbare Projekte der letzten fünf Jahre nach.",
    "D17": (
        "Der durchschnittliche Jahresumsatz der letzten drei Geschäftsjahre beträgt mindestens "
        "das Doppelte des Angebotspreises."
    ),
    "D18": "Der Preis ist als Festpreis in Schweizer Franken ohne Mehrwertsteuer anzugeben.",
    "D19": "Fragen zu den Ausschreibungsunterlagen sind bis zum in der Ausschreibung genannten Datum einzureichen.",
    "D20": "Die Angebote werden nach Ablauf der Eingabefrist durch zwei Personen geöffnet und protokolliert.",
    "D21": (
        "Die Abnahme erfolgt nach einem Abnahmetest anhand der vereinbarten Abnahmekriterien; "
        "Mängel werden nach Schweregrad klassifiziert."
    ),
    "D22": "Die Anbieterin schult bis zu zwanzig Anwenderinnen und Anwender vor der Inbetriebnahme.",
    "D23": "Betriebs- und Benutzerdokumentation sind in deutscher Sprache zu liefern und bei Änderungen nachzuführen.",
    "D24": "Alle sicherheitsrelevanten Ereignisse werden protokolliert; Protokolle werden mindestens zwölf Monate aufbewahrt.",
    "D25": "Les données de production doivent être hébergées exclusivement en Suisse.",
    "D26": "L'accès administrateur exige une authentification multifacteur.",
}
QUERIES = [
    ("Dürfen die Produktivdaten im Ausland liegen?", {"D01", "D25"}),
    ("Wo dürfen Backups gespeichert werden?", {"D02"}),
    ("Welche Anmeldeverfahren muss die Lösung unterstützen?", {"D03"}),
    ("Braucht es für Administratoren eine zweite Authentisierungsstufe?", {"D04", "D26"}),
    ("Welche Verfügbarkeit wird verlangt?", {"D05"}),
    ("Wie früh müssen Wartungsarbeiten angekündigt werden?", {"D06"}),
    ("Wie schnell muss bei einem schweren Ausfall reagiert werden?", {"D07"}),
    ("Zu welchen Zeiten ist der Support erreichbar?", {"D08"}),
    ("Können mehrere Organisationseinheiten getrennt arbeiten?", {"D09"}),
    ("Gibt es eine Programmierschnittstelle?", {"D10"}),
    ("Muss die Software für Menschen mit Behinderungen zugänglich sein?", {"D11"}),
    ("Wem gehört der Quellcode nach dem Zuschlag?", {"D13"}),
    ("Darf Open-Source-Software verwendet werden?", {"D14"}),
    ("Muss ich Unterakkordanten melden?", {"D15"}),
    ("Wie viele Referenzprojekte sind nachzuweisen?", {"D16"}),
    ("Wie lange müssen Logs aufbewahrt werden?", {"D24"}),
    ("Wie sind die Preise anzugeben, mit oder ohne MWST?", {"D18"}),
    ("Bis wann kann ich Fragen stellen?", {"D19"}),
    ("Wie wird die Software abgenommen?", {"D21"}),
    ("In welcher Sprache wird die Dokumentation erwartet?", {"D23"}),
]


def embed(model: str, texts: list[str]) -> list[list[float]]:
    request = urllib.request.Request(
        f"{URL}/embeddings", method="POST", data=json.dumps({"model": model, "input": texts}).encode("utf-8"),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            rows = sorted(json.loads(response.read().decode("utf-8"))["data"], key=lambda row: row["index"])
    except urllib.error.HTTPError as error:
        raise SystemExit(f"Embedding {model}: Status {error.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
        raise SystemExit(f"Embedding {model}: {type(error).__name__}") from None
    return [row["embedding"] for row in rows]


def unit(vector: list[float], dims: int | None = None) -> list[float]:
    vector = vector[:dims] if dims else vector
    norm = sum(x * x for x in vector) ** 0.5 or 1.0
    return [x / norm for x in vector]


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


def score(doc_vectors, query_vectors):
    ids = list(DOCS)
    hit1 = hit3 = 0
    reciprocal = margin = 0.0
    misses = []
    for (question, relevant), query in zip(QUERIES, query_vectors, strict=False):
        sims = sorted(((dot(query, vector), doc_id) for doc_id, vector in zip(ids, doc_vectors, strict=False)), reverse=True)
        ranks = [i for i, (_, doc_id) in enumerate(sims, start=1) if doc_id in relevant]
        hit1 += ranks[0] == 1
        hit3 += ranks[0] <= 3
        reciprocal += 1.0 / ranks[0]
        best_true = max(s for s, d in sims if d in relevant)
        best_false = max(s for s, d in sims if d not in relevant)
        margin += best_true - best_false
        if ranks[0] > 1:
            misses.append((question, sims[0][1], ranks[0]))
    n = len(QUERIES)
    return hit1 / n, hit3 / n, reciprocal / n, margin / n, misses


def main() -> int:
    if not URL or not TOKEN:
        print("SPE_LLM_URL und SPE_LLM_API_KEY müssen gesetzt sein (siehe Kopf der Datei).")
        return 2
    print(f"{len(DOCS)} erfundene Textstellen, {len(QUERIES)} Fragen. Adresse und Schlüssel werden nicht ausgegeben.\n")
    print(f"{'Modell / Variante':<52}{'Treffer@1':>10}{'Treffer@3':>10}{'MRR':>7}{'Abstand':>9}")
    for model in MODELS:
        docs_raw = embed(model, list(DOCS.values()))
        plain_raw = embed(model, [q for q, _ in QUERIES])
        instr_raw = embed(model, [INSTRUCT + q for q, _ in QUERIES])
        variants = [("ohne Anweisung", None, plain_raw), ("mit Anweisung", None, instr_raw)]
        if len(docs_raw[0]) > 1024:
            variants += [
                ("ohne Anweisung, auf 1024 gekürzt", 1024, plain_raw),
                ("mit Anweisung, auf 1024 gekürzt", 1024, instr_raw),
            ]
        for label, dims, query_raw in variants:
            h1, h3, mrr, margin, misses = score([unit(v, dims) for v in docs_raw], [unit(v, dims) for v in query_raw])
            print(f"{model + ' | ' + label:<52}{h1:>10.2f}{h3:>10.2f}{mrr:>7.2f}{margin:>9.3f}")
            if DETAILS and misses:
                for question, top, rank in misses:
                    print(f"      Frage «{question}»: richtige Stelle auf Rang {rank}, stattdessen {top}")
    print("\nDimensionen: " + ", ".join(f"{m} {len(embed(m, ['x'])[0])}" for m in MODELS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
