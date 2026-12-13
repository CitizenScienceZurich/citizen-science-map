#!/usr/bin/env python3
"""Relevance criterion (scp_pertinence): real false positives and false negatives. Offline; exit code 1 if a case fails."""
import pathlib
import re
import sys
import tempfile

sys.dont_write_bytecode = True
import instances

TMP = tempfile.TemporaryDirectory(prefix="scp-instances.")
instances.use(TMP.name)
import scp_pertinence as M  # noqa: E402

globals().update({k: v for k, v in vars(M).items() if not k.startswith("__")})


def _selftest() -> int:
    """Cas issus des faux positifs et faux négatifs réellement constatés."""
    cas = [
        # (titre, résumé, verdict attendu)
        ("Multispecies deep learning using citizen science data",
         "We use observations collected by volunteers through citizen science platforms "
         "to model plant communities across Switzerland with deep learning.", "fort"),
        # Décision partagée en consultation : v1 la déclarait « strong » (75 items
        # portés par ce seul terme). La v2 ne l'accepte plus d'office — mais ne la
        # jette pas non plus : le corpus retenu contient de vrais travaux d'aide à
        # la décision menés AVEC des patient·es partenaires. Elle part en file de
        # jugement, ce qui est exactement le rôle de `limite`.
        ("Digital patient decision aids for endometriosis management: a scoping review",
         "This scoping review protocol describes how patient decision aids support shared "
         "decision making in the clinical encounter between physicians and patients with "
         "endometriosis. Inclusion criteria are defined for randomized controlled trials.", "limite"),
        ("Cohort profile: Thrombolysis in Ischemic Stroke Patients (TRISP)",
         "TRISP is an international multicentre research collaboration of stroke centres "
         "that pools observational data on thrombolysis outcomes. Participants were "
         "recruited consecutively in each centre.", "ecarte"),
        ("Jesus in History and in Memory",
         "The project studies the collective memory of early Christian communities and "
         "the transmission of narratives in the first centuries.", "ecarte"),
        ("Governing Biodiversity. The Role of Local Communities",
         "This project analyses how international regimes allocate rights to local "
         "communities in biodiversity governance, based on legal and archival analysis.", "ecarte"),
        ("Les patients partenaires dans des recherches en santé : enjeux éthiques",
         "L'article analyse la place des patients partenaires dans la conduite de la "
         "recherche en santé et les conditions éthiques de leur implication.", "fort"),
        ("Penser le tirage au sort. Modes de sélection et cadres délibératifs",
         "L'ouvrage examine le recours au tirage au sort dans les assemblées citoyennes "
         "et les mini-publics délibératifs contemporains.", "fort"),
        ("Improving Consumer-Provider Interaction with Data Products",
         "We report a co-creation process between business units and analytics teams in a "
         "company to design data products, using user testing with internal stakeholders.",
         "ecarte"),
        ("Assemblées citoyennes sur la santé : comment s'organisent-elles ?",
         "Enquête sur des assemblées citoyennes consacrées à la santé, leur recrutement "
         "par tirage au sort et la délibération des participant·es.", "fort"),
        ("Antibiotic overuse in children with viral infections",
         "We assessed antibiotic prescriptions in community health settings during the "
         "pandemic. Participants were recruited in paediatric emergency departments.", "ecarte"),
        # allemand (instance UZH)
        ("Freiwillige erfassen Wildbienen in Zürcher Gärten",
         "In diesem bürgerwissenschaftlichen Projekt sammeln Bürgerinnen und Bürger über drei Jahre Beobachtungen zu "
         "Wildbienen in Privatgärten. Die Daten werden von Forschenden der Universität ausgewertet.", "fort"),
        ("Partizipation am Arbeitsmarkt nach der Pandemie",
         "Wir analysieren die Erwerbsbeteiligung von Frauen in der Schweiz anhand von Registerdaten der Jahre 2015 bis "
         "2023. Die Partizipation am Arbeitsmarkt sank während der Pandemie deutlich.", "ecarte"),
        ("Luftqualität im Quartier messen: Mach mit!",
         "Wir laden die Quartierbevölkerung ein, mit einfachen Sensoren die Luftqualität vor der eigenen Haustür zu "
         "messen. Mach mit und hilf uns, die Daten für eine bessere Stadtplanung zu sammeln.", "limite"),
    ]
    ko = 0
    for titre, res, attendu in cas:
        v = juger(titre, res, lane="openalex")   # source limitée à l'institution
        if v.verdict != attendu:
            ko += 1
            print(f"KO  attendu={attendu:11} obtenu={v.verdict:11} « {titre[:60]} »")
            print(f"    core={v.core} ctx={v.context[:4]} exc={v.exclusions} motif={v.motif}")
    # perimeter: an organisation named, found by the lane, or a request limited to the institution; a place is not enough
    t, r = cas[0][0], cas[0][1]
    for nom, kw, attendu in [
        ("source limitée", {"lane": "openalex"}, "fort"),
        ("organisation nommée dans l'affiliation", {"affiliation": "Institut X, Universität Zürich"}, "fort"),
        ("organisation trouvée par la lane", {"institutions": ["UZH"]}, "fort"),
        ("lieu seul", {"affiliation": "Stadt Zürich"}, "limite"),
        ("institution voisine", {"affiliation": "ETH Zürich"}, "limite"),
        ("source large, rien de nommé", {"lane": "googlenews"}, "limite"),
    ]:
        v = juger(t, r, **kw)
        if v.verdict != attendu:
            ko += 1
            print(f"KO  périmètre, {nom} : attendu {attendu}, obtenu {v.verdict}")
    print(f"auto-test : {len(cas) + 6 - ko}/{len(cas) + 6} cas conformes")
    return ko


if __name__ == "__main__":
    sys.exit(1 if _selftest() else 0)
