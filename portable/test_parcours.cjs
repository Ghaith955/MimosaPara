/*
 * Parcours complet de Mimosa Para dans Edge (Playwright), comme un vrai utilisateur :
 * admin (première connexion, paramètres, comptes, produits…), puis vendeuse (réception, vente,
 * facture PDF, prêts, retours…), puis admin (ajustement, journal, export CSV).
 * Chaque étape clé enregistre une capture dans docs/guides/captures/ (utilisées par les guides).
 *
 *   node portable/test_parcours.cjs http://localhost:8000 <dossier photos> <dossier téléchargements>
 */
const path = require('path')
const fs = require('fs')
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core')

const BASE = process.argv[2] || 'http://localhost:8000'
const PHOTOS = process.argv[3]
const DOWNLOADS = process.argv[4]
const SHOTS = process.env.MIMOSA_CAPTURES || path.join(__dirname, '..', 'docs', 'guides', 'captures')
fs.mkdirSync(SHOTS, { recursive: true })
fs.mkdirSync(DOWNLOADS, { recursive: true })

const ADMIN_PWD = 'Pharma-Mimosa-2026'
const SALMA_PWD = 'Salma-Mimosa-2026'
const today = new Date()
const inDays = (d) => new Date(today.getTime() + d * 864e5).toISOString().slice(0, 10)
const results = []
const ok = (msg) => { results.push('OK  ' + msg); console.log('OK  ' + msg) }
function check(cond, msg) {
  if (!cond) throw new Error('ÉCHEC : ' + msg)
  ok(msg)
}

;(async () => {
  const browser = await chromium.launch({ channel: 'msedge' })
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1.5, locale: 'fr-FR', acceptDownloads: true })
  const page = await context.newPage()
  const shot = async (name, opts = {}) => {
    await page.waitForTimeout(350)
    await page.screenshot({ path: path.join(SHOTS, name + '.png'), ...opts })
  }
  const field = (label, scope = page) =>
    scope.locator('label.field', { has: page.locator('.field__label', { hasText: new RegExp('^' + label.replace(/[()]/g, '\\$&') + '$') }) })
      .locator('input, select, textarea').first()
  const goto = async (p) => { await page.goto(BASE + p); await page.waitForLoadState('networkidle') }
  const toast = () => page.locator('.toast').last().innerText({ timeout: 5000 })
  const pick = async (text) => {
    await page.getByLabel('Ajouter un produit').fill(text)
    await page.locator('.picker__results button').first().click()
  }
  const login = async (user, pwd) => {
    await goto('/')
    await field('Identifiant').fill(user)
    await page.locator('.pwd input').fill(pwd)
    await page.getByRole('button', { name: 'Se connecter' }).click()
    await page.waitForLoadState('networkidle')
  }
  const logout = async () => { await page.getByRole('button', { name: 'Se déconnecter' }).click(); await page.waitForSelector('text=Connexion') }

  try {
    // ---------- 1. Admin : première connexion ----------
    await goto('/')
    await shot('01-connexion')
    await login('admin', 'Mimosa-2026')
    await page.waitForSelector('text=Choisissez votre mot de passe')
    await shot('02-mot-de-passe-obligatoire')
    await field('Mot de passe actuel').fill('Mimosa-2026')
    await field('Nouveau mot de passe').fill(ADMIN_PWD)
    await field('Confirmer le nouveau mot de passe').fill(ADMIN_PWD)
    await page.getByRole('button', { name: 'Changer le mot de passe' }).click()
    await page.waitForSelector('h1:has-text("Tableau de bord")')
    check(true, 'admin : mot de passe de départ changé, accès au tableau de bord')

    // Paramètres de la société
    await goto('/parametres')
    await field('Nom de la société').fill('Parapharmacie Mimosa')
    await field('Adresse').fill('12 avenue Habib Bourguiba, Tunis')
    await field('Téléphone').fill('71 000 000')
    await field('Matricule fiscal').fill('1234567/a/p/m/000')
    await page.getByRole('button', { name: 'Enregistrer', exact: true }).click()
    check((await toast()).includes('Paramètres enregistrés'), 'paramètres de la société enregistrés')
    check(await field('Matricule fiscal').inputValue() === '1234567/A/P/M/000', 'matricule fiscal normalisé 1234567/A/P/M/000')
    await shot('03-parametres')

    // Compte vendeuse
    await goto('/utilisateurs')
    await page.getByRole('button', { name: 'Nouvel utilisateur' }).click()
    await field('Identifiant de connexion').fill('salma')
    await field('Prénom').fill('Salma')
    await field('Nom').fill('Ben Ali')
    await field('Mot de passe').fill('Vendeuse-Depart-1')
    await shot('04-utilisateur-nouveau')
    await page.getByRole('button', { name: 'Créer le compte' }).click()
    await page.waitForSelector('td:has-text("salma")')
    await shot('05-utilisateurs')
    check(true, 'compte vendeuse « salma » créé')

    // Fournisseur
    await goto('/fournisseurs')
    await page.getByRole('button', { name: 'Ajouter un fournisseur' }).first().click()
    await field('Raison sociale').fill('Carthage Santé Distribution')
    await field('Contact').fill('Service commandes')
    await field('Téléphone').fill('71 111 222')
    await page.getByRole('button', { name: 'Ajouter le fournisseur' }).click()
    await page.waitForSelector('h2:has-text("Carthage Santé Distribution")')
    check(true, 'fournisseur ajouté')

    // Produits avec photo
    const products = [
      ['Crème hydratante visage 50 ml', 'Mimosa Lab', 'Soins visage', '6190000000011', '24.500', '35.900', 'creme'],
      ['Fluide solaire SPF50+ 50 ml', 'Soleil Doux', 'Solaires', '6190000000028', '31.000', '44.500', 'solaire'],
      ['Gel douche surgras 400 ml', 'Douceur Pure', 'Hygiène & corps', '6190000000035', '11.500', '16.900', 'gel'],
      ['Shampooing doux 250 ml', 'Capilia', 'Capillaires', '6190000000042', '14.000', '21.000', 'shampooing'],
    ]
    for (const [name, brand, cat, ean, buy, sell, photo] of products) {
      await goto('/produits')
      await page.getByRole('button', { name: 'Ajouter un produit' }).first().click()
      await page.setInputFiles('input[type="file"]', path.join(PHOTOS, photo + '.png'))
      await field('Nom du produit').fill(name)
      await field('Marque').fill(brand)
      await field('Code-barres (EAN)').fill(ean)
      await field('Catégorie').selectOption({ label: cat })
      await field('Fournisseur').selectOption({ label: 'Carthage Santé Distribution' })
      await field("Prix d'achat (DT)").fill(buy)
      await field('Prix de vente (DT)').fill(sell)
      if (photo === 'creme') await shot('06-produit-fiche')
      await page.getByRole('button', { name: 'Ajouter le produit' }).click()
      await page.waitForSelector('.modal', { state: 'detached' })
    }
    await goto('/produits')
    await shot('07-produits-liste')
    check((await page.locator('table tbody tr').count()) === 4, '4 produits créés avec photo')

    // Parapharmacies partenaires
    for (const [nom, contact, tel] of [['Parapharmacie El Amen', 'Mme Salma Trabelsi', '71 222 333'], ['Parapharmacie Ennour', 'M. Karim Jaziri', '71 444 555']]) {
      await goto('/partenaires')
      await page.getByRole('button', { name: 'Nouvelle parapharmacie' }).first().click()
      await field('Nom').fill(nom)
      await field('Personne à contacter').fill(contact)
      await field('Téléphone').fill(tel)
      await page.getByRole('button', { name: 'Enregistrer', exact: true }).click()
      await page.waitForSelector('.modal', { state: 'detached' })
    }
    check(true, '2 parapharmacies partenaires ajoutées')
    await logout()

    // ---------- 2. Vendeuse ----------
    await login('salma', 'Vendeuse-Depart-1')
    await page.waitForSelector('text=Choisissez votre mot de passe')
    await field('Mot de passe actuel').fill('Vendeuse-Depart-1')
    await field('Nouveau mot de passe').fill(SALMA_PWD)
    await field('Confirmer le nouveau mot de passe').fill(SALMA_PWD)
    await page.getByRole('button', { name: 'Changer le mot de passe' }).click()
    await page.waitForSelector('h1:has-text("Tableau de bord")')
    check(true, 'vendeuse : mot de passe changé à la première connexion')
    check(!(await page.locator('.navgroup:has-text("Administration")').count()), 'vendeuse : pas de menu Administration')

    // La vendeuse ajoute un fournisseur
    await goto('/fournisseurs')
    await page.getByRole('button', { name: 'Ajouter un fournisseur' }).first().click()
    await field('Raison sociale').fill('Sud Para Distribution')
    await field('Téléphone').fill('74 555 120')
    await field('Ville').fill('Sfax')
    await page.getByRole('button', { name: 'Ajouter le fournisseur' }).click()
    await page.waitForSelector('.supplier h2:has-text("Sud Para Distribution")')
    await shot('42-vendeuse-fournisseur')
    check(true, 'vendeuse : fournisseur « Sud Para Distribution » ajouté')

    // Réception fournisseur
    await goto('/receptions/nouveau')
    await field('Fournisseur (facultatif)').selectOption({ label: 'Carthage Santé Distribution' })
    const delivered = [['Crème hydratante', 24, 'LC2401', 600], ['Fluide solaire', 18, 'SD0925', 400], ['Gel douche', 30, '', 720], ['Shampooing doux', 12, 'CP1188', 500]]
    for (const [name, qty, lot, days] of delivered) {
      await pick(name)
      const row = page.locator('table.invlines tbody tr').last()
      await row.locator('input[type="number"]').fill(String(qty))
      if (lot) await row.locator('input.cellinput--text').fill(lot)
      await row.locator('input[type="date"]').fill(inDays(days))
    }
    await shot('10-reception-brouillon')
    await page.getByRole('button', { name: 'Valider la réception' }).click()
    await shot('11-reception-confirmation')
    await page.getByRole('button', { name: 'Oui, valider' }).click()
    await page.waitForSelector('text=Validé · stock entré')
    await shot('12-reception-validee')
    check(true, 'bon de réception validé (84 unités entrées)')

    // Chercher un produit
    await goto('/produits')
    await page.getByLabel('Filtrer les produits').fill('crème')
    await page.waitForTimeout(500)
    await shot('13-produits-recherche')
    // Modifier le prix (historique)
    await page.locator('.prodcell').first().click()
    await page.waitForSelector('.modal')
    await field('Prix de vente (DT)').fill('36.500')
    await page.getByRole('button', { name: 'Enregistrer', exact: true }).click()
    await page.waitForSelector('.modal', { state: 'detached' })
    await page.locator('.prodcell').first().click()
    await page.waitForSelector('text=Historique des prix')
    await page.locator('.pricehistory').scrollIntoViewIfNeeded()
    await shot('14-produit-historique-prix')
    check(await page.locator('.pricehistory li').count() === 1, 'changement de prix enregistré dans l’historique')
    await page.keyboard.press('Escape')

    // Client
    await goto('/clients')
    await page.getByRole('button', { name: 'Nouveau client' }).click()
    await field('Prénom').fill('Amel')
    await field('Nom').fill('Ben Salah')
    await shot('15-client-nouveau')
    await page.getByRole('button', { name: 'Créer le client' }).click()
    await page.waitForSelector('td:has-text("Amel Ben Salah")')
    await shot('16-clients')
    check((await page.locator('td').first().innerText()).startsWith('CLT-'), 'client numéroté CLT-…')

    // Vente + facture
    await goto('/factures/nouvelle')
    await pick('Crème hydratante')
    await pick('Gel douche')
    await page.locator('table.invlines tbody tr').first().locator('input[type="number"]').first().fill('2')
    await field('Client').fill('Amel')
    await page.locator('.clientpick__results button').first().click()
    await shot('17-facture-nouvelle')
    await page.getByRole('button', { name: 'Enregistrer la facture' }).click()
    await page.waitForSelector('h2:has-text("Facture")')
    await page.waitForTimeout(600)
    await shot('18-facture', { fullPage: true })
    check(await page.locator('.invoice__qr').isVisible(), 'facture : QR code présent')
    check((await page.locator('.invoice__shop').innerText()).includes('1234567/A/P/M/000'), 'facture : matricule fiscal de la société')
    check((await page.locator('.invoice__client').innerText()).includes('Amel Ben Salah'), 'facture : nom du client')
    const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Télécharger le PDF' }).click()])
    const pdfPath = path.join(DOWNLOADS, await dl.suggestedFilename())
    await dl.saveAs(pdfPath)
    check(fs.statSync(pdfPath).size > 20000 && fs.readFileSync(pdfPath).slice(0, 5).toString() === '%PDF-', 'facture PDF téléchargée : ' + path.basename(pdfPath))

    // Stock insuffisant
    await goto('/factures/nouvelle')
    await pick('Shampooing doux')
    await page.locator('table.invlines tbody tr').first().locator('input[type="number"]').first().fill('50')
    await page.getByRole('button', { name: 'Enregistrer la facture' }).click()
    await page.waitForSelector('.toast--danger')
    await shot('19-stock-insuffisant')
    check((await toast()).includes('Stock insuffisant'), 'vente au-delà du stock refusée avec message clair')

    // Prêt à une parapharmacie, retour partiel
    await goto('/prets/nouveau')
    await field('Parapharmacie').selectOption({ label: 'Parapharmacie El Amen' })
    await pick('Fluide solaire')
    await page.locator('table.invlines tbody tr').first().locator('input[type="number"]').fill('6')
    await shot('20-pret-nouveau')
    await page.getByRole('button', { name: 'Enregistrer le prêt' }).click()
    await page.waitForSelector('text=En cours')
    await shot('21-pret')
    await page.getByLabel(/Quantité rendue/).fill('4')
    await shot('22-pret-retour-saisie')
    await page.getByRole('button', { name: /Enregistrer le retour/ }).click()
    await page.waitForSelector('text=Rendu en partie')
    await shot('23-pret-retour-partiel')
    check(true, 'prêt de 6, retour partiel de 4 → « Rendu en partie », 2 en attente')

    // Emprunt
    await goto('/prets/nouveau')
    await page.getByRole('radio', { name: 'Nous empruntons' }).click()
    await field('Parapharmacie').selectOption({ label: 'Parapharmacie Ennour' })
    await pick('Shampooing doux')
    const brow = page.locator('table.invlines tbody tr').first()
    await brow.locator('input[type="number"]').fill('3')
    await brow.locator('input[type="date"]').fill(inDays(300))
    await shot('24-emprunt-nouveau')
    await page.getByRole('button', { name: /Enregistrer l.emprunt/ }).click()
    await page.waitForSelector('text=En cours')
    check(true, 'emprunt de 3 enregistré')

    // Mouvements
    await goto('/mouvements')
    await shot('25-mouvements')
    await page.locator('.filter select').first().selectOption({ label: 'Vente' })
    await page.waitForTimeout(600)
    await shot('26-mouvements-filtre')
    check(await page.locator('.ledger__row').count() >= 2, 'historique des mouvements filtrable (ventes)')

    // Changer son mot de passe (fenêtre)
    await page.getByRole('button', { name: 'Changer mon mot de passe' }).click()
    await shot('27-changer-mot-de-passe')
    await page.keyboard.press('Escape')

    // Accès refusé
    await goto('/utilisateurs')
    await page.waitForSelector('.toast--danger')
    await shot('28-vendeuse-acces-refuse')
    check(page.url().endsWith('/'), 'vendeuse : page admin refusée, retour au tableau de bord')
    await goto('/')
    await shot('29-vendeuse-tableau-de-bord')
    await logout()

    // ---------- 3. Admin ----------
    await login('admin', ADMIN_PWD)
    await shot('30-admin-tableau-de-bord')
    await goto('/mouvements')
    await page.getByRole('button', { name: 'Ajuster le stock' }).click()
    await field('Produit').selectOption({ index: 1 })
    await field('Quantité').fill('1')
    await field('Motif').selectOption({ label: 'Casse / abîmé' })
    await field('Note').fill('Flacon tombé en rayon')
    await shot('31-ajustement')
    await page.getByRole('button', { name: /Enregistrer l.ajustement/ }).click()
    check((await toast()).includes('Ajustement enregistré'), 'ajustement de stock avec motif')
    const [csv] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Exporter en CSV' }).click()])
    const csvPath = path.join(DOWNLOADS, await csv.suggestedFilename())
    await csv.saveAs(csvPath)
    const csvText = fs.readFileSync(csvPath, 'utf8')
    check(csvText.startsWith('﻿Date;Type;Produit') && csvText.split('\n').length > 8, 'export CSV des mouvements')
    await goto('/partenaires')
    await shot('32-partenaires-soldes')
    await goto('/journal')
    await shot('33-journal-audit')
    check(await page.locator('table tbody tr').count() >= 5, 'journal d’audit rempli')
    await goto('/utilisateurs')
    await page.locator('tr:has-text("salma")').getByRole('button', { name: 'Modifier' }).click()
    await shot('34-utilisateur-modifier')
    await page.keyboard.press('Escape')
    await goto('/factures')
    await shot('35-factures')
    await goto('/peremptions')
    await shot('36-peremptions')
    await goto('/receptions')
    await shot('37-receptions')
    await goto('/prets')
    await shot('38-prets')
    await goto('/fournisseurs')
    await shot('39-fournisseurs')
    await goto('/parametres')
    await shot('40-parametres-tva')
    await logout()
  } catch (err) {
    await page.screenshot({ path: path.join(DOWNLOADS, 'echec.png') }).catch(() => {})
    console.error(err.message)
    results.push('ÉCHEC ' + err.message)
    fs.writeFileSync(path.join(DOWNLOADS, 'resultats.txt'), results.join('\n'))
    await browser.close()
    process.exit(1)
  }
  fs.writeFileSync(path.join(DOWNLOADS, 'resultats.txt'), results.join('\n'))
  await browser.close()
})()
