"""Accessibilité au clavier : ouverture d'une fiche, piège de tabulation, Échap et retour du focus, radios de fiabilité,
bulle ⓘ, renvois fiche → aide, bouton « Précédent », matrice de l'Analyse, lien d'évitement, sommaire de l'aide,
pastilles, fiche ouverte par l'URL, ancien lien de thème avec « & » brut.

Origine : kbd_8881.py (port 8881 écrit en dur ; la V10j le lançait sous un autre nom après un sed sur le port).
Nettoyage (14.11.2026) : URL par SCP_BASE ; fiche ouverte par l'URL = csp-057 si elle est publiée, sinon la première
fiche ; plus d'argument « JSON à servir » (les données servies par le site sont testées telles quelles).
Usage : SCP_BASE=… [SCP_JSON=…] python3 test_clavier.py"""
import sys

from playwright.sync_api import sync_playwright

from commun import BASE, DONNEES, E, Bilan, charger, ecouter, verifier_donnees_servies

S = Bilan('clavier')
FICHE = 'csp-057' if 'csp-057' in E else DONNEES['entities'][0]['id']

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = ecouter(b.new_page(viewport={'width': 1280, 'height': 900}), S)
    with S.section('Fiche au clavier'):
        charger(pg)
        verifier_donnees_servies(S, pg)
        pg.focus('#grid .card'); cid = pg.evaluate('document.activeElement.dataset.id')
        pg.keyboard.press('Enter'); pg.wait_for_selector('#drawer.on')
        S.ok('Entrée sur une carte ouvre la fiche (focus sur « Fermer »)', pg.evaluate('document.activeElement.classList.contains("close")'), cid)
        S.ok('fiche = dialog modal étiqueté', pg.evaluate('(()=>{const d=document.querySelector("#drawer");return d.getAttribute("role")==="dialog"&&d.getAttribute("aria-modal")==="true"&&!!document.getElementById(d.getAttribute("aria-labelledby"))})()'))
        inside = True
        for _ in range(60):
            pg.keyboard.press('Tab')
            if not pg.evaluate('document.querySelector("#drawer").contains(document.activeElement)'):
                inside = False
                break
        S.ok('Tab reste piégé dans la fiche (60 pressions)', inside)
        pg.keyboard.press('Shift+Tab'); S.ok('Shift+Tab reste dans la fiche', pg.evaluate('document.querySelector("#drawer").contains(document.activeElement)'))
        pg.keyboard.press('Escape')
        S.ok('Échap : focus rendu à la carte d\'origine', pg.evaluate('document.activeElement.dataset.id') == cid, pg.evaluate('document.activeElement.dataset.id'))
        S.ok('fiche fermée = inert', pg.evaluate('document.querySelector("#drawer").hasAttribute("inert") && !document.querySelector("main").hasAttribute("inert")'))
    with S.section('Fiabilité et bulle ⓘ'):
        pg.focus('#fFiab input[value=""]'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(250)
        S.ok('flèche → dans Fiabilité sélectionne « haute »', pg.evaluate('state.fiab') == 'haute', pg.evaluate('location.hash'))
        pg.keyboard.press('ArrowRight'); pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(250)
        S.ok('→ → atteint « faible »', pg.evaluate('state.fiab') == 'faible')
        pg.focus('#fiabInfo'); pg.keyboard.press('Enter'); S.ok('ⓘ au clavier (Entrée) ouvre la bulle', pg.is_visible('#fiabPop'))
        pg.keyboard.press('Escape'); S.ok('Échap ferme la bulle et rend le focus au ⓘ', not pg.is_visible('#fiabPop') and pg.evaluate('document.activeElement.id') == 'fiabInfo')
    with S.section('Fiche → aide, « Précédent »'):
        pg.check('#fFiab input[value=""]'); pg.focus('#grid .card'); cid = pg.evaluate('document.activeElement.dataset.id'); pg.keyboard.press('Enter'); pg.wait_for_selector('#drawer.on')
        pg.click('#drawer [data-aide="themes"]'); pg.wait_for_selector('#aide.on')
        S.ok('renvoi fiche → aide (section thèmes)', not pg.evaluate('document.querySelector("#drawer").classList.contains("on")') and 'aide=themes' in pg.evaluate('location.hash'), pg.evaluate('location.hash'))
        pg.keyboard.press('Escape'); S.ok('fermeture aide : focus rendu à la carte', pg.evaluate('document.activeElement.dataset.id') == cid)
        pg.click('#helpLink'); pg.wait_for_selector('#aide.on'); pg.go_back(); pg.wait_for_timeout(300)
        S.ok('« Précédent » ferme l\'aide sans quitter l\'app', not pg.evaluate('document.querySelector("#aide").classList.contains("on")') and pg.url.startswith(BASE), pg.url)
    with S.section('Analyse au clavier'):
        pg.click('#views .vbtn[data-view="analyse"]'); pg.focus('#matrix td.cell:not(.zero) button'); pg.keyboard.press('Enter'); pg.wait_for_timeout(200)
        S.ok('case de matrice activable au clavier', pg.evaluate('state.view') == 'cartes')
        S.ok('Analyse → Cartes : focus sur la 1re carte', pg.evaluate('document.activeElement.classList.contains("card")'))
        pg.click('#views .vbtn[data-view="analyse"]'); pg.focus('#matrix button[data-sort="sante"]'); pg.keyboard.press('Enter'); pg.wait_for_timeout(100)
        S.ok('tri matrice au clavier : focus conservé + aria-sort', pg.evaluate('document.activeElement.dataset.sort') == 'sante' and pg.evaluate('document.activeElement.closest("th").getAttribute("aria-sort")') == 'descending')
        S.ok('matrice : plus de role=button sur th/td', pg.evaluate('document.querySelectorAll("#matrix th[role],#matrix td[role]").length') == 0)
        pg.go_back(); pg.wait_for_timeout(300)
        S.ok('« Précédent » depuis Analyse → vue Cartes', pg.evaluate('state.view') == 'cartes', pg.evaluate('location.hash'))
    with S.section('Lien d\'évitement, sommaire, pastilles'):
        pg.click('#kpis .kpi[data-type="projet"]'); pg.focus('.skip'); pg.keyboard.press('Enter'); pg.wait_for_timeout(150)
        S.ok('« Aller au contenu » garde les filtres et focalise <main>', pg.evaluate('state.type') == 'projet' and pg.evaluate('document.activeElement.id') == 'main', pg.evaluate('location.hash'))
        pg.click('#helpLink'); pg.wait_for_selector('#aide.on'); pg.click('#aide .aidetoc button[data-goto="limites"]')
        S.ok('sommaire aide : titre focalisé', pg.evaluate('document.activeElement.tagName') == 'H3')
        pg.keyboard.press('Tab'); S.ok('Tab depuis le titre reste dans l\'aide', pg.evaluate('document.querySelector("#aide").contains(document.activeElement)'))
        S.ok('lien d\'évitement inert pendant l\'aide', pg.evaluate('document.querySelector(".skip").hasAttribute("inert")'))
        pg.keyboard.press('Escape')
        pg.click('#fiabInfo'); pg.click('#fiabPop [data-aide]'); pg.wait_for_selector('#aide.on'); pg.keyboard.press('Escape')
        S.ok('bulle → aide → Échap : focus rendu au bouton ⓘ', pg.evaluate('document.activeElement.id') == 'fiabInfo')
        pg.focus('#pills .pill'); pg.keyboard.press('Enter'); pg.wait_for_timeout(100)
        S.ok('retrait de pastille : focus conservé', pg.evaluate('document.activeElement.id==="q" || document.activeElement.classList.contains("pill")'), pg.evaluate('document.activeElement.id||document.activeElement.className'))
    with S.section('Fiche ouverte par l\'URL, ancien lien de thème'):
        pg2 = ecouter(b.new_page(), S, 'page 2')
        charger(pg2, 'id=' + FICHE); pg2.wait_for_selector('#drawer.on'); pg2.keyboard.press('Escape')
        S.ok(f'fiche ouverte par URL ({FICHE}) → Échap : focus sur <main>', pg2.evaluate('document.activeElement.id') == 'main')
        charger(pg2, 'theme=Sant%C3%A9%20communautaire%2C%20coproduction%20&%20PPI&type=projet')
        S.ok('ancien #theme avec « & » brut', pg2.evaluate('state.theme') == 'sante' and pg2.evaluate('state.type') == 'projet', pg2.evaluate('location.hash'))
        pg2.close()
    b.close()
S.console('aucune erreur JS ni avertissement de console')
sys.exit(S.fin())
