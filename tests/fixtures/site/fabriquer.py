#!/usr/bin/env python3
"""Writes the test data of the site suites (tests/test_site.py…), for the pilot institution of tests/instances.py.

Fictitious cards of every type, in German, English and French, chosen to exercise what the site shows: units and
partners, themes, project status read in the text (« abgeschlossen », « läuft noch »), subtypes (SNSF grant, European
project, workshop, course, network, event), people linked to projects and publications (key people), a partner
organisation, names with an apostrophe (« L’Atelier d’Air »), a date « seit 2015 », media and a social post (removed by
rule), and a removal with its reason. The build turns them into the site's data, as on a server.

    python3 tests/fixtures/site/fabriquer.py      # rewrites the JSON files next to this script
"""
import json
import pathlib

ICI = pathlib.Path(__file__).resolve().parent
U = "https://www.uzh.ch/projekte/"


def projet(i, name, faculty, desc, theme_hint="", people=(), url=None, date=None, typ="projet", **kw):
    return {"id": f"csp-{i:03d}", "type": typ, "name": name, "institution": "UZH", "faculty": faculty,
            "affiliation": kw.pop("affiliation", "Universität Zürich"), "domain": theme_hint, "description": desc,
            "people": list(people), "url": url or U + name.lower().replace(" ", "-").replace("’", "")[:40],
            "evidence": "page on uzh.ch, a site of the list", "confidence": 0.85, "source_run": "fixture",
            **({"date": date} if date else {}), **kw}


ANNA, BEAT, CLARA, DAVID = "Anna Muster", "Beat Beispiel", "Clara Citoyenne", "David Daten"
ENTS = [
    projet(1, "Wildbienen im Garten", "Institut für Evolutionsbiologie",
           "Freiwillige zählen Wildbienen in privaten Gärten. Das Projekt ist abgeschlossen.", "biodiversité",
           (ANNA, BEAT), date="2019-04-01"),
    projet(2, "Stadtnatur melden", "Geographisches Institut",
           "Bürgerinnen und Bürger melden Beobachtungen der Stadtnatur. Das Projekt läuft noch bis 2027, "
           "in Kooperation mit Pro Natura.", "Umwelt", (ANNA,), date="2024-03-01"),
    projet(3, "Gesundheit im Quartier", "Institut für Epidemiologie, Biostatistik und Prävention",
           "Partizipative Forschung mit Anwohnenden zur Gesundheitsförderung. Laufzeit 2021 bis 2023.", "santé",
           (BEAT, CLARA), date="2021-01-01"),
    projet(4, "Mitreden im Gemeinderat", "Institut für Politikwissenschaft",
           "Ein Bürgerpanel berät die Gemeinde zur Demokratie im Quartier. Seit 2015 jedes Jahr.", "démocratie",
           (CLARA,), date="2015-06-01"),
    projet(5, "Erinnerungen an die Fabrik", "Historisches Seminar",
           "Oral History: Ehemalige Arbeiterinnen transkribieren gemeinsam mit Forschenden ihre Erinnerungen.",
           "humanités", (DAVID,), date="2022-09-01"),
    projet(6, "L’Atelier d’Air", "Geographisches Institut",
           "Des habitant·es mesurent la qualité de l'air avec des capteurs fabriqués ensemble.", "environnement",
           (ANNA, DAVID), date="2023-05-01"),
    projet(7, "Ethik der Bürgerwissenschaft", "Institut für Biomedizinische Ethik",
           "Ethik, Wissenschaft und Gesellschaft: Leitfaden für partizipative Forschung.", "", (CLARA,),
           date="2020-02-01"),
    projet(8, "Hören in der Stadt", "Medizinische Fakultät ; Universitätsspital Zürich",
           "Partizipative Lärmkartierung mit Patientinnen und Patienten.", "", (BEAT,), date="2024-10-01",
           affiliation="Medizinische Fakultät ; Universitätsspital Zürich"),
    projet(9, "Wasser im Fokus", "Geographisches Institut", "Citizen science monitoring of streams with schools.",
           "eau", (DAVID,), url="https://data.snf.ch/grants/grant/990001", date="2025-01-01"),
    projet(10, "Open Seas Observatory", "Institut für Evolutionsbiologie",
           "European project on marine citizen science.", "", (ANNA,), url="https://cordis.europa.eu/project/id/990002",
           date="2022-01-01"),
    projet(11, "Doppelt erfasst", "Geographisches Institut", "Ein zweiter Eintrag desselben Projekts.", "", (),
           date="2019-04-01"),
    projet(12, "Workshop Citizen Science für Museen", "Citizen Science Zürich",
           "Ein Workshop für Museen, die Citizen-Science-Projekte planen.", "", (CLARA,), typ="formation",
           date="2025-03-10"),
    projet(13, "CAS Partizipative Forschung", "Citizen Science Zürich",
           "Weiterbildung (CAS) in partizipativer Forschung, 15 ECTS.", "", (ANNA,), typ="formation", date="2024-09-01"),
    projet(14, "Summer School on Participatory Research", "Citizen Science Zürich",
           "One week of methods of citizen science and participatory research.", "", (), typ="formation",
           date="2023-07-01"),
    projet(15, "Netzwerk Bürgerwissenschaft Zürich", "Citizen Science Zürich",
           "Netzwerk von Forschenden und Bürgerinnen für Citizen Science.", "", (ANNA, BEAT), typ="réseau"),
    projet(16, "Labor für partizipative Stadtforschung", "Geographisches Institut",
           "Ein Labor, das Citizen-Science-Projekte in der Stadt begleitet.", "", (DAVID,), typ="unité"),
    projet(17, "Tagung Citizen Science Schweiz", "Citizen Science Zürich",
           "Eine Tagung für Forschende und Bürgerinnen, jedes Jahr im Herbst.", "", (), typ="dispositif",
           date="2025-11-15"),
    {"id": "csp-018", "type": "unité", "name": "Pro Natura", "institution": "Partenaire externe",
     "domain": "Partenaire externe", "faculty": "", "affiliation": "", "description": "", "people": [], "url": "",
     "evidence": "Partner of 2 resources of the map in their funders' records (SNSF)", "confidence": 0.85,
     "source_run": "fixture", "partner_of": ["csp-002", "csp-009"]},
]
for i, (name, aff, orcid) in enumerate([(ANNA, "Department of Geography, University of Zurich", "0000-0001-0000-0011"),
                                        (BEAT, "Institut für Epidemiologie, Universität Zürich", "0000-0001-0000-0012"),
                                        (CLARA, "Institut für Politikwissenschaft, Universität Zürich", ""),
                                        (DAVID, "Historisches Seminar, Universität Zürich", "")], 20):
    ENTS.append({"id": f"csp-{i:03d}", "type": "personne", "name": name, "institution": "UZH", "faculty": "",
                 "affiliation": aff, "domain": "", "description": "", "people": [name], "url": "",
                 "evidence": "Tied to Universität Zürich on 3 resources of the map", "confidence": 0.85,
                 "source_run": "fixture", **({"orcid": orcid} if orcid else {})})

PUBS = [
    ("Citizen science monitoring of wild bees in Zurich gardens", 2020, [ANNA, BEAT, "Paul Ailleurs"]),
    ("Partizipative Gesundheitsforschung im Quartier", 2023, [BEAT, CLARA]),
    ("Bürgerpanels und lokale Demokratie", 2022, [CLARA]),
    ("Oral history with former factory workers", 2024, [DAVID, "Maria Extern"]),
    ("L’air de la ville : mesures citoyennes", 2024, [ANNA, DAVID]),
    ("Ethics of citizen science: a guide", 2021, [CLARA]),
    ("A dataset of stream observations by school classes", 2025, [DAVID]),
]
PUBLICATIONS = [{"id": f"pub-{i:03d}", "title": t, "year": y, "source": "OpenAlex", "doi": f"10.99999/site.{i}",
                 "url": f"https://doi.org/10.99999/site.{i}", "authors": a, "phrases": ["citizen science"],
                 "scp_tier": "GARDER", "kind": "dataset" if "dataset" in t else "publication"}
                for i, (t, y, a) in enumerate(PUBS, 1)]
MEDIA = [
    {"source": "Tages-Anzeiger", "title": "Freiwillige zählen Wildbienen in Zürich", "url": "https://www.tagesanzeiger.ch/wildbienen",
     "year": 2020, "authors": [], "snippet": "Ein Citizen-Science-Projekt der Universität Zürich.", "etype": "news",
     "scp_tier": "GARDER", "scope_ok": True},
    {"source": "SRF", "title": "Stadtnatur: Bürgerinnen melden Beobachtungen", "url": "https://www.srf.ch/audio/stadtnatur",
     "year": 2024, "authors": [], "snippet": "Radiobeitrag über Stadtnatur melden.", "etype": "news",
     "scp_tier": "GARDER", "scope_ok": True},
    {"source": "Bluesky", "title": "Join our citizen science day!", "url": "https://bsky.app/profile/x/post/1",
     "year": 2025, "authors": [], "snippet": "Social post.", "etype": "social", "scp_tier": "GARDER", "scope_ok": True},
]
OVERRIDES = {"_lisez_moi": "Corrections of the test data (format: defaults/corrections.json).",
             "exclusions": {"csp-011": {"categorie": "doublons", "motif": "Doublon de csp-001 (même projet, autre page)",
                                        "garder": "csp-001"}}}

(ICI / "cartographie_donnees.json").write_text(json.dumps({"meta": {"titre": "Site test data", "date": "2026-11-30"},
                                                           "entities": ENTS}, ensure_ascii=False, indent=1), "utf-8")
(ICI / "cs_corpus_publications.json").write_text(json.dumps({"n": len(PUBLICATIONS), "publications": PUBLICATIONS},
                                                            ensure_ascii=False, indent=1), "utf-8")
(ICI / "cs_media_evenements.json").write_text(json.dumps({"n": len(MEDIA), "items": MEDIA}, ensure_ascii=False, indent=1), "utf-8")
(ICI / "retours_scp_overrides.json").write_text(json.dumps(OVERRIDES, ensure_ascii=False, indent=1), "utf-8")
(ICI / "cs_allsources_ecartes.json").write_text(json.dumps({"n": 0, "items": []}, indent=1), "utf-8")
print(f"{len(ENTS)} cards, {len(PUBLICATIONS)} publications, {len(MEDIA)} media items → {ICI}")
