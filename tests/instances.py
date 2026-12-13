"""Institutions for the tests, written the way a university's folder is: an Excel list and an instance.toml.

`pilot` has the names that are hard to tell apart (neighbouring institutions share the city's name); `valmont` is
fictional, French-speaking, and has no ROR identifier.
"""
import os
import pathlib
import sys

DEPOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEPOT / "scp-harvest"))
from instance import xlsx  # noqa: E402

PILOT = '''[instance]
id = "pilot"
short_name = "UZH"
site_url = "https://map.example.org/"
home_url = "https://www.example.org/"
contact_email = "contact@example.org"
languages = ["de", "en", "fr"]
default_language = "de"
content_languages = ["de", "en"]
country = "CH"
[instance.name]
de = "Pilot"
en = "Pilot"
fr = "Pilote"
[[lists]]
file = "list.xlsx"
[lists.columns]
name = ["Organisation"]
url = ["Webseite"]
[[organisations]]
match = "Universität Zürich"
id = "UZH"
ror = "02crff812"
names = ["Universität Zürich", "University of Zurich", "Zurich University", "Université de Zurich", "UZH", "University and ETH Zurich", "Universität und ETH Zürich"]
priority_hosts = ["citizenscience.uzh.ch"]
[[organisations]]
match = "Universitätsspital Zürich"
unit = "hospitals"
id = "USZ"
ror = "01462r250"
names = ["Universitätsspital Zürich", "University Hospital Zurich", "University Hospital of Zurich", "Zurich University Hospital"]
ambiguous = ["USZ"]
[[organisations]]
match = "Universitätsklinik Balgrist"
unit = "hospitals"
id = "Balgrist"
ror = "02yzaka98"
names = ["Balgrist"]
[[organisations]]
match = "Psychiatrische Universitätsklinik Zürich"
unit = "hospitals"
id = "PUK"
ror = "00yt5p853"
names = ["Psychiatrische Universitätsklinik Zürich", "Psychiatric University Hospital Zurich"]
ambiguous = ["PUK"]
[[organisations]]
match = "Universitäts-Kinderspital Zürich"
unit = "hospitals"
id = "Kinderspital"
ror = "035vb3h42"
names = ["Kinderspital Zürich", "University Children's Hospital Zurich"]
[recognition]
partner_names = ["ETH", "Eidgenössische Technische Hochschule", "Stadt Zürich", "Stadt Winterthur", "Kanton Zürich",
                 "Grün Stadt Zürich", "Pädagogische Hochschule"]
ambiguous_in_free_text = ["CSZ", "EBPI", "IKMZ", "ISEK", "GIUZ", "USZ", "PUK", "KiSpi", "ETH", "ETHZ", "WSL", "Empa", "linguist",
                          "psycholog", "informatik", "medizin", "geschichte"]
institutional_hosts = ["citizenscience.ch", "ethz.ch"]
context_terms = ["Zürich"]
excluded_names = ["ETH Zürich", "ETHZ", "ETH", "Eidgenössische Technische Hochschule Zürich", "Swiss Federal Institute of Technology Zurich", "Swiss Federal Institute of Technology", "Zurich University of Applied Sciences", "Zürcher Hochschule für Angewandte Wissenschaften", "ZHAW", "Zurich University of the Arts", "Zürcher Hochschule der Künste", "ZHdK", "Zurich University of Teacher Education", "Pädagogische Hochschule Zürich", "PHZH", "Zurich Insurance Group"]
[[units]]
id = "csz"
label = { en = "Citizen Science Zürich", de = "Citizen Science Zürich", fr = "Citizen Science Zürich" }
short = { en = "CSZ", de = "CSZ", fr = "CSZ" }
description = { en = "Citizen Science Zürich, the joint competence centre of UZH and ETH Zurich: support for citizen science projects, training, Participatory Science Academy.", de = "Citizen Science Zürich, das gemeinsame Kompetenzzentrum von UZH und ETH Zürich: Begleitung von Citizen-Science-Projekten, Weiterbildungen, Partizipative Wissenschaftsakademie.", fr = "Citizen Science Zürich, centre de compétences commun de l'UZH et de l'ETH Zurich : accompagnement de projets de sciences citoyennes, formations, Participatory Science Academy." }
kind = "centre"
terms = ["Citizen Science Zürich", "Citizen Science Center Zürich", "Citizen Science Centre Zürich", "citizenscience.uzh", "CSZ", "Partizipative Wissenschaftsakademie", "Participatory Science Academy"]

[[units]]
id = "theology"
label = { en = "Faculty of Theology and the Study of Religion", de = "Theologische und Religionswissenschaftliche Fakultät", fr = "Faculté de théologie et des sciences des religions" }
short = { en = "Theology", de = "Theologie", fr = "Théologie" }
description = { en = "Faculty of Theology and the Study of Religion (theology, religious studies).", de = "Theologische und Religionswissenschaftliche Fakultät (Theologie, Religionswissenschaft).", fr = "Theologische und Religionswissenschaftliche Fakultät (théologie, sciences des religions)." }
terms = ["Theologische Fakultät", "Theologische und Religionswissenschaftliche Fakultät", "Faculty of Theology", "Theologisches Seminar", "Religionswissenschaft", "Study of Religion"]
weak_terms = ["theolog"]

[[units]]
id = "law"
label = { en = "Faculty of Law", de = "Rechtswissenschaftliche Fakultät", fr = "Faculté de droit" }
short = { en = "Law", de = "Recht", fr = "Droit" }
description = { en = "Faculty of Law.", de = "Rechtswissenschaftliche Fakultät.", fr = "Rechtswissenschaftliche Fakultät." }
terms = ["Rechtswissenschaftliche Fakultät", "Faculty of Law", "Rechtswissenschaft", "Law School"]

[[units]]
id = "business"
label = { en = "Faculty of Business, Economics and Informatics", de = "Wirtschaftswissenschaftliche Fakultät", fr = "Faculté d'économie, de gestion et d'informatique" }
short = { en = "Business & Informatics", de = "Wirtschaft & Informatik", fr = "Économie" }
description = { en = "Faculty of Business, Economics and Informatics (economics, business administration, informatics).", de = "Wirtschaftswissenschaftliche Fakultät (Volkswirtschaft, Betriebswirtschaft, Informatik).", fr = "Wirtschaftswissenschaftliche Fakultät (économie, gestion, informatique)." }
terms = ["Wirtschaftswissenschaftliche Fakultät", "Faculty of Business, Economics and Informatics", "Faculty of Business Economics and Informatics", "Institut für Informatik", "Department of Informatics", "Institut für Volkswirtschaftslehre", "Department of Economics", "Institut für Betriebswirtschaftslehre", "Department of Business Administration", "Department of Banking and Finance"]
weak_terms = ["informatik", "ökonom"]

[[units]]
id = "medicine"
label = { en = "Faculty of Medicine", de = "Medizinische Fakultät", fr = "Faculté de médecine" }
short = { en = "Medicine", de = "Medizin", fr = "Médecine" }
description = { en = "Faculty of Medicine (medical institutes, public health, epidemiology, biomedical ethics…). The university hospitals have their own unit.", de = "Medizinische Fakultät (medizinische Institute, Public Health, Epidemiologie, Biomedizinische Ethik…). Die Universitätsspitäler sind eine eigene Einheit.", fr = "Medizinische Fakultät (instituts de médecine, santé publique, épidémiologie, éthique biomédicale…). Les hôpitaux universitaires ont leur propre pôle." }
terms = ["Medizinische Fakultät", "Faculty of Medicine", "Medical Faculty", "Institut für Epidemiologie", "Epidemiology, Biostatistics and Prevention", "Epidemiology Biostatistics and Prevention", "EBPI", "Institut für Hausarztmedizin", "Institute of Primary Care", "Biomedizinische Ethik", "Biomedical Ethics", "Implementation Science", "Institut für Anatomie", "Institut für Pharmakologie", "Institut für Physiologie", "Institut für Regenerative Medizin", "Institut für Medizingeschichte"]
weak_terms = ["medizin", "medicine"]
faculty_names = ["Medizinische Fakultät", "Faculty of Medicine", "Medical Faculty"]

[[units]]
id = "vetsuisse"
label = { en = "Vetsuisse Faculty", de = "Vetsuisse-Fakultät", fr = "Faculté Vetsuisse" }
short = { en = "Vetsuisse", de = "Vetsuisse", fr = "Vetsuisse" }
description = { en = "Vetsuisse Faculty (veterinary medicine, animal hospital).", de = "Vetsuisse-Fakultät (Veterinärmedizin, Tierspital).", fr = "Vetsuisse-Fakultät (médecine vétérinaire, Tierspital)." }
terms = ["Vetsuisse", "Tierspital", "veterinär", "veterinary"]

[[units]]
id = "arts"
label = { en = "Faculty of Arts and Social Sciences", de = "Philosophische Fakultät", fr = "Faculté des lettres et des sciences sociales" }
short = { en = "Arts & Social Sciences", de = "Philosophische Fakultät", fr = "Lettres & sc. sociales" }
description = { en = "Faculty of Arts and Social Sciences (social sciences, psychology, education, history, languages, communication…).", de = "Philosophische Fakultät (Sozialwissenschaften, Psychologie, Erziehungswissenschaft, Geschichte, Sprachen, Kommunikation…).", fr = "Philosophische Fakultät (sciences sociales, psychologie, sciences de l'éducation, histoire, langues, communication…)." }
terms = ["Philosophische Fakultät", "Faculty of Arts", "Faculty of Arts and Social Sciences", "Soziologisches Institut", "Department of Sociology", "Politikwissenschaft", "Department of Political Science", "Psychologisches Institut", "Department of Psychology", "psycholog", "Erziehungswissenschaft", "Department of Education", "Kommunikationswissenschaft", "Communication and Media Research", "IKMZ", "Sozialanthropologie", "Empirische Kulturwissenschaft", "ISEK", "Historisches Seminar", "Department of History", "Kunsthistorisches Institut", "Deutsches Seminar", "Englisches Seminar", "Romanisches Seminar", "Computerlinguistik", "linguist"]
weak_terms = ["archäolog", "soziolog", "anthropolog", "geschichte", "philosoph"]

[[units]]
id = "science"
label = { en = "Faculty of Science", de = "Mathematisch-naturwissenschaftliche Fakultät", fr = "Faculté des sciences" }
short = { en = "Science", de = "Naturwissenschaften", fr = "Sciences" }
description = { en = "Faculty of Science (biology, ecology, geography, chemistry, physics, mathematics…).", de = "Mathematisch-naturwissenschaftliche Fakultät (Biologie, Ökologie, Geografie, Chemie, Physik, Mathematik…).", fr = "Mathematisch-naturwissenschaftliche Fakultät (biologie, écologie, géographie, chimie, physique, mathématiques…)." }
terms = ["Mathematisch-naturwissenschaftliche Fakultät", "Faculty of Science", "Geographisches Institut", "Department of Geography", "GIUZ", "Evolutionsbiologie", "Evolutionary Biology", "Umweltwissenschaft", "Environmental Studies", "Pflanzen- und Mikrobiologie", "Plant and Microbial Biology", "Botanischer Garten", "Institut für Mathematik", "Institut für Chemie", "Institut für Physik", "Physik-Institut", "Department of Chemistry", "Department of Mathematics", "Department of Physics"]
weak_terms = ["biolog", "geograph", "ökolog", "ecolog"]

[[units]]
id = "hospitals"
label = { en = "University hospitals", de = "Universitätsspitäler", fr = "Hôpitaux universitaires" }
short = { en = "Hospitals", de = "Spitäler", fr = "Hôpitaux" }
description = { en = "University hospitals of UZH: University Hospital Zurich (USZ), Balgrist University Hospital, Psychiatric University Hospital Zurich (PUK), University Children's Hospital Zurich.", de = "Universitätsspitäler der UZH: Universitätsspital Zürich (USZ), Universitätsklinik Balgrist, Psychiatrische Universitätsklinik Zürich (PUK), Universitäts-Kinderspital Zürich.", fr = "Hôpitaux universitaires de l'UZH : Universitätsspital Zürich (USZ), Universitätsklinik Balgrist, Psychiatrische Universitätsklinik Zürich (PUK), Universitäts-Kinderspital Zürich." }
academic_home = "medicine"
kind = "hospital"
terms = ["Universitätsspital Zürich", "University Hospital Zurich", "University Hospital of Zurich", "Zurich University Hospital", "USZ", "Balgrist", "Psychiatrische Universitätsklinik", "Psychiatric University Hospital", "PUK", "Kinderspital", "University Children's Hospital", "KiSpi", "Klinik für", "psychiatr"]
'''
PILOT_ROWS = [["Universität Zürich", "https://www.uzh.ch"], ["Universitätsspital Zürich", "https://www.usz.ch"],
              ["Universitätsklinik Balgrist", "https://www.balgrist.ch"],
              ["Psychiatrische Universitätsklinik Zürich", "https://www.pukzh.ch"],
              ["Universitäts-Kinderspital Zürich", "https://www.kispi.uzh.ch"]]

VALMONT = '''[instance]
id = "valmont"
short_name = "UVM"
site_url = "https://carte.univ-valmont.example/"
home_url = "https://www.univ-valmont.example/"
contact_email = "carte@univ-valmont.example"
languages = ["fr", "en"]
default_language = "fr"
content_languages = ["fr"]
country = "BE"
[instance.name]
fr = "Sciences citoyennes à Valmont"
en = "Citizen science in Valmont"
[[lists]]
file = "liste.xlsx"
[lists.columns]
name = ["Structure"]
url = ["Lien"]
[[organisations]]
match = "Université de Valmont"
id = "uvm"
names = ["Université de Valmont", "Valmont University"]
[recognition]
context_terms = ["Valmont"]
excluded_names = ["Haute école de Valmont"]
[keywords]
file = "mots.xlsx"
[[press]]
host = "courrier.example"
[sources]
disabled = ["arxiv"]
[[channels.rss]]
name = "Actualités de Valmont"
url = "https://www.univ-valmont.example/rss"
organisation = "uvm"
'''


def write(folder) -> pathlib.Path:
    """Writes both institutions under a folder, used as SCP_CONTEXT."""
    folder = pathlib.Path(folder)
    for iid, toml in (("pilot", PILOT), ("valmont", VALMONT)):
        (folder / iid).mkdir(parents=True, exist_ok=True)
        (folder / iid / "instance.toml").write_text(toml, "utf-8")
    xlsx.write(folder / "pilot" / "list.xlsx", [{"name": "Liste", "header": ["Organisation", "Webseite"], "rows": PILOT_ROWS}])
    xlsx.write(folder / "valmont" / "liste.xlsx", [{"name": "Liste", "header": ["Structure", "Lien"], "rows": [
        ["Université de Valmont", "https://www.univ-valmont.example"],
        ["Blog du Laboratoire citoyen", "https://blog.labo.example/valmont"]]}])
    xlsx.write(folder / "valmont" / "mots.xlsx", [{"name": "Mots", "header": ["term", "language", "level"], "rows": [
        ["Fabrique citoyenne de Valmont", "fr", "strong"]]}])
    return folder


def use(folder, iid="pilot"):
    """Chooses an institution for this process, before the harvest modules are imported."""
    os.environ["SCP_CONTEXT"], os.environ["SCP_INSTANCE"] = str(write(folder)), iid
