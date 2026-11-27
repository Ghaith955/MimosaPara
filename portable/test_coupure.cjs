/*
 * Cas réel du client : le programme s'arrête pendant la saisie d'un produit.
 * Attendu : message clair en français (pas « Failed to fetch »), fiche conservée ; après « Lancer l'application »,
 * même port, et un nouveau clic sur « Ajouter le produit » enregistre le produit.
 *
 *   node portable/test_coupure.cjs "<dossier Mimosa Para>" <capture.png>
 */
const fs = require('fs')
const path = require('path')
const { spawn } = require('child_process')
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core')

const ROOT = process.argv[2]
const SHOT = process.argv[3]
const state = () => JSON.parse(fs.readFileSync(path.join(ROOT, 'donnees', 'serveur.json'), 'utf8'))
const waitFor = async (cond, ms = 30000) => {
  const end = Date.now() + ms
  while (Date.now() < end) { if (cond()) return true; await new Promise((r) => setTimeout(r, 300)) }
  throw new Error('délai dépassé')
}
const launch = () => spawn('cmd.exe', ['/c', path.join(ROOT, "Lancer l'application.cmd")], { cwd: ROOT, detached: true, stdio: 'ignore' }).unref()
const running = () => fs.existsSync(path.join(ROOT, 'donnees', 'serveur.json'))

;(async () => {
  launch()
  await waitFor(running)
  const port1 = state().port
  const BASE = `http://localhost:${port1}`
  const b = await chromium.launch({ channel: 'msedge' })
  const p = await b.newPage({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1.5 })
  const field = (label) => p.locator('label.field', { has: p.locator('.field__label', { hasText: new RegExp('^' + label.replace(/[()]/g, '\\$&') + '$') }) }).locator('input, select').first()
  await p.goto(BASE + '/')
  await field('Identifiant').fill('admin')
  await p.locator('.pwd input').fill('Mimosa-2026')
  await p.getByRole('button', { name: 'Se connecter' }).click()
  await field('Mot de passe actuel').fill('Mimosa-2026')
  await field('Nouveau mot de passe').fill('Pharma-Mimosa-2026')
  await field('Confirmer le nouveau mot de passe').fill('Pharma-Mimosa-2026')
  await p.getByRole('button', { name: 'Changer le mot de passe' }).click()
  await p.waitForSelector('h1:has-text("Tableau de bord")')

  // Fiche remplie comme sur la photo du client
  await p.goto(BASE + '/produits'); await p.waitForLoadState('networkidle')
  await p.getByRole('button', { name: 'Ajouter un produit' }).first().click()
  await p.getByRole('button', { name: 'Nouvelle catégorie' }).click()
  await p.getByLabel('Nom de la nouvelle catégorie').fill('Orthopédiques')
  await p.getByLabel('Nom de la nouvelle catégorie').press('Enter')
  await p.waitForSelector('.newcat', { state: 'detached' })
  await field('Nom du produit').fill('coudiere simple')
  await field('Marque').fill('orthomed')
  await field('Code-barres (EAN)').fill('6192480902005')
  await field("Prix d'achat (DT)").fill('23.529')
  await field('Prix de vente (DT)').fill('35.300')
  await field('TVA (%)').fill('0')
  await field("Seuil d'alerte").fill('4')
  await field('Stock maximum').fill('8')

  // Le programme s'arrête (comme si la fenêtre avait été fermée)
  fs.writeFileSync(path.join(ROOT, 'donnees', 'arreter.demande'), 'stop')
  await waitFor(() => !running())
  await p.getByRole('button', { name: 'Ajouter le produit' }).click()
  const toast = await p.locator('.toast--danger').last().innerText({ timeout: 10000 })
  await p.waitForTimeout(600)
  if (SHOT) await p.screenshot({ path: SHOT })
  const kept = await field('Nom du produit').inputValue()

  // Relance : même port, la fenêtre ouverte se reconnecte
  launch()
  await waitFor(running)
  const port2 = state().port
  await p.getByRole('button', { name: 'Ajouter le produit' }).click()
  await p.waitForSelector('.modal', { state: 'detached', timeout: 15000 })
  const listed = await p.locator('text=coudiere simple').count()

  const result = { message: toast, fiche_conservee: kept, port_avant: port1, port_apres: port2, produit_enregistre: listed > 0 }
  console.log(JSON.stringify(result))
  fs.writeFileSync(path.join(ROOT, 'donnees', 'arreter.demande'), 'stop')
  await b.close()
  const ok = /ne répond plus/.test(toast) && !/fetch/i.test(toast) && kept === 'coudiere simple' && port1 === port2 && listed > 0
  process.exit(ok ? 0 : 1)
})().catch((e) => { console.error(e.message); process.exit(1) })
