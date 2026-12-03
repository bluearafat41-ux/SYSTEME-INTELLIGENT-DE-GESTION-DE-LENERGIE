"""
Assistant IA de Smart Energy Monitor.

Principe : PYTHON CALCULE, GEMMA REDIGE.
- Tous les chiffres, tableaux et graphiques viennent de requetes SQL.
- Gemma:2b (Ollama, en local) ne redige qu'un court commentaire a partir de ces chiffres.
- Le commentaire est refuse automatiquement s'il contient un nombre absent des donnees.

Installation : voir les 3 lignes a ajouter dans app.py (en bas, avant le lancement).
"""
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from flask import jsonify, request, session

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma:2b")
# Commentaire IA désactivé pour le moment. Pour le réactiver : mettre True (ou définir IA_ACTIVE=1).
IA_ACTIVE = os.environ.get("IA_ACTIVE", "0") == "1"


# ============================================================
# CALCULS (100 % SQL, aucune estimation)
# ============================================================

def parse_periode(debut, fin):
    """'AAAA-MM-JJ' (fin incluse) -> (debut, fin exclue) ; None si invalide."""
    try:
        d = datetime.strptime(debut, "%Y-%m-%d")
        f = datetime.strptime(fin, "%Y-%m-%d") + timedelta(days=1)
    except (ValueError, TypeError):
        return None
    if f <= d or (f - d) > timedelta(days=366):
        return None
    return d, f


def _fmt(d):
    return d.strftime("%Y-%m-%d %H:%M:%S")


def _variation(actuel, precedent):
    return round((actuel / precedent - 1) * 100, 1) if precedent and precedent > 0 else None


def analyser(cur, d, f, h, salle_id=None):
    """Tout est calculé en SQL/Python à partir de la base. Aucune donnée inventée.
    salle_id (facultatif) restreint l'analyse à une salle."""
    scalar, fmt_date = h["scalar"], h["format_date"]
    deb, fin = _fmt(d), _fmt(f)
    duree = f - d
    jours = duree.days
    pdeb = _fmt(d - duree)
    xs = [salle_id] if salle_id else []
    cq = " AND q.salle_id=?" if salle_id else ""
    ca = " AND a.salle_id=?" if salle_id else ""
    co = " AND o.salle_id=?" if salle_id else ""
    base_c = ("FROM consommations c JOIN equipements q ON q.id=c.equipement_id "
              "WHERE c.date_heure>=? AND c.date_heure<?" + cq)
    base_cs = ("FROM consommations c JOIN equipements q ON q.id=c.equipement_id "
               "JOIN salles s ON s.id=q.salle_id WHERE c.date_heure>=? AND c.date_heure<?" + cq)

    nom_salle = None
    if salle_id:
        nom_salle = scalar(cur, "SELECT nom FROM salles WHERE id=?", (salle_id,)) or None

    nb, energie, pmax = cur.execute(
        "SELECT COUNT(*), COALESCE(SUM(c.energie),0), COALESCE(MAX(c.puissance),0) " + base_c,
        (deb, fin, *xs)).fetchone()
    prec = scalar(cur, "SELECT SUM(c.energie) " + base_c, (pdeb, deb, *xs))
    jours_donnees = scalar(cur, "SELECT COUNT(DISTINCT substr(c.date_heure,1,10)) " + base_c, (deb, fin, *xs))
    prec_jours = scalar(cur, "SELECT COUNT(DISTINCT substr(c.date_heure,1,10)) " + base_c, (pdeb, deb, *xs))

    # ---- alertes ----
    al_salle = {r["nom"]: r["n"] for r in cur.execute(
        "SELECT s.nom, COUNT(*) AS n FROM alertes a JOIN salles s ON s.id=a.salle_id "
        "WHERE a.date_heure>=? AND a.date_heure<?" + ca + " GROUP BY s.nom", (deb, fin, *xs))}
    al_equip = {r["eid"]: r["n"] for r in cur.execute(
        "SELECT a.equipement_id AS eid, COUNT(*) AS n FROM alertes a "
        "WHERE a.date_heure>=? AND a.date_heure<?" + ca + " GROUP BY a.equipement_id", (deb, fin, *xs))}
    niveaux = [{"niveau": r["niveau"], "n": r["n"]} for r in cur.execute(
        "SELECT a.niveau, COUNT(*) AS n FROM alertes a WHERE a.date_heure>=? AND a.date_heure<?" + ca +
        " GROUP BY a.niveau", (deb, fin, *xs))]
    tot, act, trait = cur.execute(
        "SELECT COUNT(*), COALESCE(SUM(UPPER(a.statut)='ACTIVE'),0), COALESCE(SUM(UPPER(a.statut)='TRAITEE'),0) "
        "FROM alertes a WHERE a.date_heure>=? AND a.date_heure<?" + ca, (deb, fin, *xs)).fetchone()
    top_al = cur.execute(
        "SELECT e.nom AS equipement, s.nom AS salle, COUNT(*) AS n FROM alertes a "
        "JOIN equipements e ON e.id=a.equipement_id LEFT JOIN salles s ON s.id=a.salle_id "
        "WHERE a.date_heure>=? AND a.date_heure<?" + ca +
        " GROUP BY e.id, e.nom, s.nom ORDER BY n DESC LIMIT 1", (deb, fin, *xs)).fetchone()
    dernieres = [{"date": fmt_date(r["date_heure"]), "salle": r["salle"] or "-",
                  "equipement": r["equipement"] or "-", "niveau": str(r["niveau"] or "INFO").upper(),
                  "statut": str(r["statut"] or "").upper(), "message": (r["message"] or "-")[:110]}
                 for r in cur.execute(
        "SELECT a.date_heure, s.nom AS salle, e.nom AS equipement, a.niveau, a.statut, a.message "
        "FROM alertes a LEFT JOIN salles s ON s.id=a.salle_id LEFT JOIN equipements e ON e.id=a.equipement_id "
        "WHERE a.date_heure>=? AND a.date_heure<?" + ca +
        " ORDER BY a.date_heure DESC, a.id DESC LIMIT 8", (deb, fin, *xs))]

    # ---- optimisations ----
    o_tot, o_att, o_app, o_gain = cur.execute(
        "SELECT COUNT(*), COALESCE(SUM(UPPER(o.statut)='EN ATTENTE'),0), "
        "COALESCE(SUM(UPPER(o.statut)='APPLIQUEE'),0), AVG(o.gain_estime) FROM optimisations o "
        "WHERE o.date_heure>=? AND o.date_heure<?" + co, (deb, fin, *xs)).fetchone()

    # ---- salles (avec comparaison à la période précédente) ----
    prec_salle = {r["nom"]: r["e"] for r in cur.execute(
        "SELECT s.nom, SUM(c.energie) AS e " + base_cs + " GROUP BY s.id, s.nom", (pdeb, deb, *xs))}
    salles = []
    for r in cur.execute("SELECT s.nom, SUM(c.energie) AS e, AVG(c.puissance) AS p " + base_cs +
                         " GROUP BY s.id, s.nom ORDER BY e DESC", (deb, fin, *xs)):
        p_prec = prec_salle.get(r["nom"], 0) or 0
        salles.append({"nom": r["nom"], "energie": round(r["e"], 2),
                       "part_pct": round(r["e"] / energie * 100, 1) if energie else 0,
                       "puissance_moy": round(r["p"], 3), "alertes": al_salle.get(r["nom"], 0),
                       "precedent": round(p_prec, 2), "variation_pct": _variation(r["e"], p_prec)})

    # ---- équipements (avec leur salle) et types ----
    equips = []
    for r in cur.execute("SELECT q.id, q.nom, q.type, s.nom AS salle, SUM(c.energie) AS e " + base_cs +
                         " GROUP BY q.id, q.nom, q.type, s.nom ORDER BY e DESC LIMIT 10", (deb, fin, *xs)):
        equips.append({"nom": r["nom"], "type": r["type"] or "-", "salle": r["salle"],
                       "energie": round(r["e"], 2), "alertes": al_equip.get(r["id"], 0)})
    types = [{"type": r["t"] or "-", "energie": round(r["e"], 2),
              "part_pct": round(r["e"] / energie * 100, 1) if energie else 0}
             for r in cur.execute("SELECT q.type AS t, SUM(c.energie) AS e " + base_c +
                                  " GROUP BY q.type ORDER BY e DESC", (deb, fin, *xs))]

    # ---- courbe : par heure si <= 2 jours, sinon par jour ----
    par_heure = jours <= 2
    serie = cur.execute("SELECT substr(c.date_heure,1,?) AS t, SUM(c.energie) AS e " + base_c +
                        " GROUP BY t ORDER BY t", (13 if par_heure else 10, deb, fin, *xs)).fetchall()

    # ---- profil par heure de la journée (0 à 23) ----
    profil = [0.0] * 24
    for r in cur.execute("SELECT substr(c.date_heure,12,2) AS hh, SUM(c.energie) AS e " + base_c +
                         " GROUP BY hh", (deb, fin, *xs)):
        try:
            profil[int(r["hh"])] = round(r["e"], 3)
        except (ValueError, TypeError, IndexError):
            pass
    nuit = sum(v for i, v in enumerate(profil) if i >= 22 or i < 6)
    part_nuit = round(nuit / energie * 100, 1) if energie else 0
    h_pointe = max(range(24), key=lambda i: profil[i]) if energie else None

    jour_pointe = None
    if not par_heure and len(serie) > 1:
        m = max(serie, key=lambda x: x["e"])
        jour_pointe = {"date": m["t"], "energie": round(m["e"], 2)}

    variation = _variation(energie, prec)
    comparaison_fiable = bool(prec > 0 and prec_jours >= jours)

    # ---- constats : phrases construites par des règles fixes, avec les vrais chiffres ----
    constats = []

    def add(k, t):
        constats.append({"k": k, "t": t})

    if nb:
        if jours_donnees < jours:
            add("warn", f"Mesures disponibles sur {jours_donnees} jour(s) sur {jours} demandé(s) : "
                        "les totaux ne couvrent que ces jours.")
        if variation is not None:
            sens = "en hausse" if variation > 0 else "en baisse"
            add("up" if variation > 0 else "down",
                f"Consommation {sens} de {abs(variation)} % par rapport à la période précédente "
                f"({round(prec, 2)} kWh).")
            if not comparaison_fiable:
                add("warn", f"La période précédente n'a des mesures que sur {prec_jours} jour(s) sur {jours} : "
                            "comparaison à prendre avec prudence.")
        else:
            add("info", "Aucune mesure sur la période précédente : comparaison impossible.")
        if not salle_id and salles:
            s0 = salles[0]
            add("info", f"Salle la plus consommatrice : {s0['nom']} avec {s0['energie']} kWh "
                        f"({s0['part_pct']} % du total).")
        hausses = [x for x in salles if x["variation_pct"] is not None and x["precedent"] > 0]
        if hausses and not salle_id:
            m = max(hausses, key=lambda x: x["variation_pct"])
            if m["variation_pct"] >= 20:
                add("up", f"Plus forte hausse : {m['nom']} ({m['variation_pct']:+} % vs période précédente).")
            b = min(hausses, key=lambda x: x["variation_pct"])
            if b["variation_pct"] <= -20:
                add("down", f"Plus forte baisse : {b['nom']} ({b['variation_pct']:+} % vs période précédente).")
        if h_pointe is not None:
            add("info", f"Heure de pointe : {h_pointe}h–{h_pointe + 1}h, "
                        f"{round(profil[h_pointe] / energie * 100, 1)} % de l'énergie de la période.")
        add("info", f"{part_nuit} % de l'énergie est consommée entre 22h et 6h.")
        if jour_pointe:
            add("info", f"Jour le plus consommateur : {jour_pointe['date']} ({jour_pointe['energie']} kWh).")
        if types:
            add("info", f"Type d'équipement le plus consommateur : {types[0]['type']} "
                        f"({types[0]['part_pct']} % du total).")
    if tot == 0:
        add("ok", "Aucune alerte sur la période.")
    else:
        add("warn" if act else "ok",
            f"{tot} alerte(s) dont {act} active(s) ; {round(trait / tot * 100)} % déjà traitées.")
        if top_al:
            add("info", f"Équipement le plus concerné par les alertes : {top_al['equipement']} "
                        f"({top_al['salle'] or '-'}), {top_al['n']} alerte(s).")
    if o_tot:
        add("info", f"{o_tot} recommandation(s) d'optimisation : {o_att} en attente, {o_app} appliquée(s)"
                    + (f" ; gain moyen estimé {round(o_gain, 1)} %." if o_gain is not None else "."))

    # ---- suggestions : règles fixes, seuils affichés (aucune IA) ----
    sugg = []
    if act:
        sugg.append({"t": f"Traiter les {act} alerte(s) active(s).", "r": "Des alertes sont encore actives.",
                     "lien": "/alertes?statut=ACTIVE"})
    if o_att:
        sugg.append({"t": f"Examiner les {o_att} recommandation(s) en attente.",
                     "r": "Des recommandations n'ont pas encore été appliquées.", "lien": "/optimisations"})
    if nb and part_nuit >= 25:
        sugg.append({"t": "Vérifier quels équipements peuvent être éteints la nuit.",
                     "r": f"Règle : plus de 25 % de l'énergie entre 22h et 6h (ici {part_nuit} %)."})
    if nb and not salle_id:
        hs = [x for x in salles if x["variation_pct"] is not None and x["precedent"] > 0
              and x["variation_pct"] >= 20]
        if hs:
            m = max(hs, key=lambda x: x["variation_pct"])
            sugg.append({"t": f"Contrôler les équipements de {m['nom']}.",
                         "r": f"Règle : hausse d'au moins 20 % (ici {m['variation_pct']:+} %).",
                         "lien": "/comparaisons"})
    if variation is not None and variation >= 10:
        sugg.append({"t": "Comparer les salles pour trouver l'origine de la hausse.",
                     "r": f"Règle : hausse globale d'au moins 10 % (ici {variation:+} %).",
                     "lien": "/comparaisons"})

    return {
        "periode": {"debut": d.strftime("%Y-%m-%d"), "fin": (f - timedelta(days=1)).strftime("%Y-%m-%d"),
                    "jours": jours, "jours_avec_donnees": jours_donnees},
        "salle": nom_salle,
        "nb_mesures": nb, "energie_kwh": round(energie, 2), "puissance_max_kw": round(pmax, 3),
        "moyenne_jour_kwh": round(energie / jours_donnees, 2) if jours_donnees else 0,
        "energie_periode_precedente_kwh": round(prec, 2), "variation_pct": variation,
        "comparaison_fiable": comparaison_fiable,
        "part_nuit_pct": part_nuit,
        "alertes": {"total": tot, "actives": act, "traitees": trait, "par_niveau": niveaux,
                    "dernieres": dernieres},
        "optimisations": {"total": o_tot, "en_attente": o_att, "appliquees": o_app},
        "salles": salles, "equipements": equips, "types": types,
        "profil_horaire": profil,
        "serie": {"pas": "heure" if par_heure else "jour",
                  "l": [x["t"][5:] + ("h" if par_heure else "") for x in serie],
                  "v": [round(x["e"], 3) for x in serie]},
        "constats": constats, "suggestions": sugg,
    }


# ============================================================
# GEMMA (Ollama) + controle des chiffres
# ============================================================

def appeler_ollama(prompt):
    body = json.dumps({"model": OLLAMA_MODEL, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0.1, "num_predict": 220}}).encode()
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as r:
        return json.loads(r.read())["response"].strip()


def nombres_valides(texte, faits):
    """Refuse le commentaire s'il contient un nombre qui n'est pas dans les donnees."""
    permis = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", json.dumps(faits))]
    for m in re.findall(r"\d+(?:[.,]\d+)?", texte):
        v = float(m.replace(",", "."))
        if not any(abs(v - p) <= max(0.01, abs(p) * 0.01) for p in permis):
            return False
    return True


# ============================================================
# PAGE (design du site : cartes qui se retournent, diagramme anime)
# ============================================================

FLIP_IA = {
    "ia-calcul": ('<h3>Qui calcule ?</h3><div class="fl-ex fl-chain"><div>'
                  '<b>Base SQL</b><i></i><b>Python</b><i></i><b>Tableaux</b></div></div>'
                  '<p>Consommation, alertes, salles, équipements et comparaisons sont calculés par le code, '
                  'jamais par l\'IA.</p>'),
    "ia-ia": ('<h3>Rôle de Gemma</h3><div class="fl-row"><svg class="fl-ring" viewBox="0 0 44 44">'
              '<circle class="bg" cx="22" cy="22" r="18"/><circle class="fg" cx="22" cy="22" r="18"/></svg>'
              '<div><b>3 phrases maximum</b><span>Elle reçoit uniquement les chiffres déjà calculés.</span></div></div>'
              '<span class="fl-pulse">Chiffre inconnu : REJETÉ</span>'),
    "ia-limites": ('<h3>Ce qu\'il faut savoir</h3><div class="fl-swap"><span class="badge badge-orange b1">COMMENTAIRE IA</span>'
                   '<span class="badge badge-green b2">✓ TABLEAUX = RÉFÉRENCE</span></div>'
                   '<p>Le contrôle automatique vérifie les chiffres, pas le sens des phrases. '
                   'En cas de doute, fiez-vous aux tableaux.</p>'),
}


def installer(app, h):
    """h = dictionnaire des outils de app.py (voir les lignes a ajouter)."""
    get_db, scalar, fill = h["get_db"], h["scalar"], h["fill"]
    page_template, header, flip_js = h["page_template"], h["header"], h["flip_js"]
    json_data = h["json_data"]

    h["FLIP_BACKS"].update(FLIP_IA)
    h["MENU"].append(("assistant", "/assistant", "07", "Assistant IA"))
    h["PAGE_NOTES"]["assistant"] = "Analyse de la consommation, des alertes et des salles sur la période de votre choix."

    # ---------- API ----------
    @app.route("/api/assistant/analyse")
    def api_assistant_analyse():
        p = parse_periode(request.args.get("debut", ""), request.args.get("fin", ""))
        if not p:
            return jsonify({"erreur": "Période invalide (366 jours maximum, début avant fin)."}), 400
        try:
            sid = int(request.args.get("salle", "")) or None
        except ValueError:
            sid = None
        db = get_db()
        try:
            return jsonify(analyser(db.cursor(), *p, h, sid))
        finally:
            db.close()

    @app.route("/api/assistant/commentaire")
    def api_assistant_commentaire():
        if not IA_ACTIVE:
            return jsonify({"texte": None, "erreur": "Commentaire IA désactivé."})
        p = parse_periode(request.args.get("debut", ""), request.args.get("fin", ""))
        if not p:
            return jsonify({"erreur": "Période invalide."}), 400
        maintenant = datetime.now().timestamp()
        if maintenant - session.get("ia_t", 0) < 10:        # anti-abus : 1 appel / 10 s
            return jsonify({"erreur": "Patientez quelques secondes."}), 429
        session["ia_t"] = maintenant
        db = get_db()
        try:
            faits = analyser(db.cursor(), *p, h)
        finally:
            db.close()
        if faits["nb_mesures"] == 0:
            return jsonify({"texte": None})
        # l'IA ne reçoit que des chiffres calculés (pas les messages d'alerte)
        resume = {k: faits[k] for k in ("periode", "energie_kwh", "puissance_max_kw",
                                         "energie_periode_precedente_kwh", "variation_pct")}
        resume["alertes"] = {k: faits["alertes"][k] for k in ("total", "actives", "par_niveau")}
        resume["top_salles"] = faits["salles"][:3]
        resume["top_equipements"] = faits["equipements"][:3]
        prompt = ("Tu rédiges en français un résumé de 3 phrases maximum, sans liste. "
                  "Utilise UNIQUEMENT les chiffres du JSON. N'invente aucun chiffre, aucune cause, "
                  "aucun conseil. Si une information est absente, ne la mentionne pas.\n"
                  f"DONNÉES : {json.dumps(resume, ensure_ascii=False)}\nRésumé :")
        try:
            texte = appeler_ollama(prompt)[:700]
        except Exception as e:
            return jsonify({"texte": None, "erreur": f"IA indisponible : {type(e).__name__} : {e}"})
        if not nombres_valides(texte, faits):
            return jsonify({"texte": None,
                            "erreur": "Commentaire écarté : il contenait un chiffre non vérifié."})
        return jsonify({"texte": texte})

    # ---------- PAGE ----------
    @app.route("/assistant")
    def assistant():
        db = get_db()
        cur = db.cursor()
        premiere = scalar(cur, "SELECT MIN(date_heure) FROM consommations")
        derniere = scalar(cur, "SELECT MAX(date_heure) FROM consommations")
        liste_salles = [{"id": r["id"], "nom": r["nom"]} for r in cur.execute("SELECT id, nom FROM salles ORDER BY nom")]
        db.close()

        diagramme = h["diagramme_html"](
            "dgIA", "Comment l'assistant répond",
            "Du message envoyé jusqu'à l'analyse affichée : les chiffres d'abord, le commentaire ensuite.",
            [("screen", "Votre message", "Vous écrivez « analyse le système » (ou deux dates).", "Chat"),
             ("gauge", "Choix de la période", "L'assistant vous demande de choisir les dates à analyser.", "Dates"),
             ("database", "Calcul", "Le code lit la base : consommation, alertes, salles, équipements, comparaison.", "SQL + Python"),
             (("bulb", "Commentaire IA", "Gemma résume en 3 phrases. Tout chiffre absent des données est rejeté.", "Gemma:2b")
              if IA_ACTIVE else
              ("chart", "Affichage", "Tableaux, comparaisons et graphiques s'affichent dans le chat.", "Résultat"))],
            "Les tableaux et graphiques viennent toujours de votre base de données.")

        css = ("<style>#chatLog{height:640px;overflow-y:auto;display:flex;flex-direction:column;gap:12px;padding:6px}"
               ".bub{max-width:92%;padding:12px 16px;border-radius:16px;font-size:13px;line-height:1.6}"
               ".bub.wide{max-width:100%;width:100%}"
               ".bub.me{align-self:flex-end;background:var(--accent);color:#fff}"
               ".bub.bot{align-self:flex-start;background:var(--soft);border:1px solid var(--line)}"
               ".bub h4{margin:16px 0 8px}.bub p{margin:6px 0}"
               ".bub .grid-4{margin:12px 0}.bub .grid-2{margin:12px 0}"
               ".bub .chart-card{padding:16px}.bub .chart-card h3{font-size:14px;margin-bottom:8px}"
               ".bub .chart-container{height:230px}"
               ".per{display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin:10px 0}"
               ".per label{font-size:12px;font-weight:800}"
               ".per input{display:block;margin-top:4px;padding:8px;border:1px solid var(--line);border-radius:9px;"
               "background:var(--card);color:var(--ink);font:inherit}"
               ".up{color:#dc2626;font-weight:800}.down{color:#15803d;font-weight:800}"
               ".per select,.per input[type=number]{display:block;margin-top:4px;padding:8px;width:auto;border:1px solid var(--line);"
               "border-radius:9px;background:var(--card);color:var(--ink);font:inherit}"
               ".ct{display:grid;gap:8px;margin:10px 0}"
               ".ct div{padding:10px 13px;border-radius:11px;background:var(--card);border:1px solid var(--line);border-left:5px solid #16a89a;font-size:12.5px}"
               ".ct .warn{border-left-color:#f59e0b}.ct .up{border-left-color:#dc2626;color:inherit;font-weight:400}"
               ".ct .down,.ct .ok{border-left-color:#16a34a;color:inherit;font-weight:400}"
               ".sg{display:grid;gap:8px;margin:10px 0}"
               ".sg div{padding:10px 13px;border-radius:11px;background:var(--card);border:1px dashed var(--accent);font-size:12.5px}"
               ".sg small{display:block;color:var(--muted);margin-top:3px}"
               "@media print{body.pr *{visibility:hidden}body.pr .printing,body.pr .printing *{visibility:visible}"
               "body.pr .printing{position:absolute;left:0;top:0;width:100%;max-width:100%}"
               "body.pr #chatLog{height:auto;overflow:visible}}"
               ".chat-in{display:flex;gap:10px;margin-top:14px}.chat-in input{flex:1;padding:13px;"
               "border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--ink);font:inherit}"
               "</style>")

        if IA_ACTIVE:
            cartes = ('<div class="grid-3" style="margin-bottom:18px">'
                      '<div class="card rise" data-flip="ia-calcul"><h3>D\'où viennent les chiffres ?</h3>'
                      '<p>Ils sont calculés directement depuis votre base de données par le code du site, pas par l\'IA.</p></div>'
                      '<div class="card rise" data-flip="ia-ia"><h3>Que fait l\'IA ?</h3>'
                      '<p>Elle rédige un court commentaire à partir des chiffres déjà calculés, puis ce texte est contrôlé.</p></div>'
                      '<div class="card rise" data-flip="ia-limites"><h3>Quelles limites ?</h3>'
                      '<p>Le modèle est petit (Gemma:2b) : le commentaire est un complément, les tableaux font foi.</p></div></div>')
            intro = ("Écrivez « analyse le système », choisissez la période : vous obtenez la consommation, les alertes, "
                     "les salles, les équipements, les comparaisons et les graphiques. L'IA ne fait que rédiger un résumé.")
        else:
            cartes = ('<div class="grid-3" style="margin-bottom:18px">'
                      '<div class="card rise" data-flip="ia-calcul"><h3>D\'où viennent les chiffres ?</h3>'
                      '<p>Ils sont calculés directement depuis votre base de données par le code du site.</p></div></div>')
            intro = ("Écrivez « analyse le système », choisissez la période : vous obtenez la consommation, les alertes, "
                     "les salles, les équipements, les comparaisons et les graphiques.")

        content = (
            header("Analyse", "Assistant d'analyse", intro)
            + css
            + cartes
            + diagramme
            + '<div class="card rise"><div id="chatLog"></div><div class="chat-in">'
              '<input id="chatIn" placeholder="Ex : analyse le système" autocomplete="off">'
              '<button class="btn" id="chatSend" type="button">Envoyer</button></div></div>'
            + fill(ASSIST_JS, FIRST=str(premiere)[:10] if premiere else "",
                   LAST=str(derniere)[:10] if derniere else "",
                   IA="true" if IA_ACTIVE else "false",
                   SALLES=json_data(liste_salles))
            + flip_js()
        )
        return page_template("Assistant IA", content, "assistant")


ASSIST_JS = r"""<script>
(function(){
var FIRST="__FIRST__",LAST="__LAST__",IA=__IA__,SALLES=__SALLES__,nb=0;
var log=document.getElementById("chatLog"),inp=document.getElementById("chatIn");
function esc(t){return String(t==null?"":t).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
function bulle(h,w){var d=document.createElement("div");d.className="bub "+w;d.innerHTML=h;log.appendChild(d);log.scrollTop=log.scrollHeight;return d}
function addDays(s,n){var d=new Date(s+"T00:00:00Z");d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)}
function tab(heads,rows){return "<div class='table-card' style='padding:6px'><table><thead><tr>"+heads.map(function(h){return "<th>"+h+"</th>"}).join("")+"</tr></thead><tbody>"+rows.map(function(r){return "<tr>"+r.map(function(c){return "<td>"+c+"</td>"}).join("")+"</tr>"}).join("")+"</tbody></table></div>"}
function vari(v){if(v==null)return "<small class='mut'>-</small>";return "<span class='"+(v>0?"up":"down")+"'>"+(v>0?"+":"")+v+" %</span>"}
function carte(lbl,val,unit,sub){return "<div class='stat'><small>"+lbl+"</small><div class='sv'><strong>"+val+"</strong><em>"+unit+"</em></div><span class='ss'>"+sub+"</span></div>"}
function graphe(g,l,titre){return "<div class='chart-card'><h3>"+titre+"</h3><div class='chart-container'><canvas id='"+g+l+"'></canvas></div></div>"}

function rendu(j,g,tarif){
 if(!j.nb_mesures)return "Aucune mesure sur cette période"+(j.salle?" pour "+esc(j.salle):"")+".";
 var p=j.periode,h="<b>Analyse du "+esc(p.debut)+" au "+esc(p.fin)+(j.salle?" · "+esc(j.salle):" · tout le bâtiment")+"</b>";
 var v=j.variation_pct;
 h+="<div class='grid-4'>"
  +carte("Consommation",j.energie_kwh,"kWh",j.nb_mesures+" mesures")
  +carte("Moyenne par jour",j.moyenne_jour_kwh,"kWh",p.jours_avec_donnees+" jour(s) de données")
  +carte("Puissance maximale",j.puissance_max_kw,"kW","sur la période")
  +carte("Vs période précédente",v==null?"-":(v>0?"+":"")+v,"%",v==null?"comparaison impossible":j.energie_periode_precedente_kwh+" kWh avant")
  +carte("Alertes",j.alertes.total,"",j.alertes.actives+" active(s) · "+j.alertes.traitees+" traitée(s)")
  +carte("Énergie de nuit (22h-6h)",j.part_nuit_pct,"%","part du total")
  +carte("Recommandations",j.optimisations.total,"",j.optimisations.en_attente+" en attente")
  +(tarif>0?carte("Coût estimé",(j.energie_kwh*tarif).toFixed(2),"","kWh × tarif saisi ("+tarif+")"):"")
  +"</div>";
 h+="<h4>Constats</h4><div class='ct'>"+j.constats.map(function(c){return "<div class='"+esc(c.k)+"'>"+esc(c.t)+"</div>"}).join("")+"</div>";
 h+="<div class='grid-2'>"+graphe(g,"a","Évolution (kWh par "+j.serie.pas+")")+graphe(g,"p","Profil par heure de la journée (kWh)")
  +(j.salles.length>1?graphe(g,"b","Salles : période et période précédente"):"")
  +"<div class='chart-card'><h3>Alertes par niveau</h3><div class='chart-container'>"+(j.alertes.par_niveau.length?"<canvas id='"+g+"c'></canvas>":"<div class='mut' style='padding:30px'>Aucune alerte</div>")+"</div></div>"
  +graphe(g,"d","Équipements les plus consommateurs")+graphe(g,"t","Répartition par type d'équipement")+"</div>";
 h+="<h4>Salles et comparaison</h4>"+tab(["Salle","Énergie (kWh)","Part","Puiss. moy. (kW)","Alertes","Période précédente (kWh)","Évolution"],
   j.salles.map(function(s){return [esc(s.nom),s.energie,s.part_pct+" %",s.puissance_moy,s.alertes,s.precedent,vari(s.variation_pct)]}));
 h+="<h4>Équipements et leur salle</h4>"+tab(["Équipement","Type","Salle","Énergie (kWh)","Alertes"],
   j.equipements.map(function(e){return [esc(e.nom),esc(e.type),esc(e.salle),e.energie,e.alertes]}));
 h+="<h4>Types d'équipements</h4>"+tab(["Type","Énergie (kWh)","Part"],j.types.map(function(t){return [esc(t.type),t.energie,t.part_pct+" %"]}));
 if(j.alertes.dernieres.length)h+="<h4>Dernières alertes de la période</h4>"+tab(["Date","Salle","Équipement","Niveau","Statut","Message"],
   j.alertes.dernieres.map(function(a){return [esc(a.date),esc(a.salle),esc(a.equipement),esc(a.niveau),esc(a.statut),esc(a.message)]}));
 if(j.suggestions.length)h+="<h4>Suggestions <small class='mut'>(règles fixes du site, seuils indiqués ; ce n'est pas de l'IA)</small></h4><div class='sg'>"
   +j.suggestions.map(function(s){return "<div>"+esc(s.t)+(s.lien?" <a href='"+esc(s.lien)+"'>Ouvrir</a>":"")+"<small>"+esc(s.r)+"</small></div>"}).join("")+"</div>";
 h+="<div class='per'><button class='btn light' data-act='csv' type='button'>Exporter en CSV</button><button class='btn light' data-act='pdf' type='button'>Imprimer / PDF</button></div>";
 return h;
}
function graphiques(j,g){
 if(!window.Chart)return;
 var P=window.PAL||["#168b83"],$=function(l){return document.getElementById(g+l)};
 new Chart($("a"),{type:"line",data:{labels:j.serie.l,datasets:[{label:"Énergie (kWh)",data:j.serie.v,borderColor:"#168b83",backgroundColor:"rgba(22,139,131,.15)",fill:true,tension:.3,pointRadius:2}]},
  options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{ticks:{maxTicksLimit:10}},y:{beginAtZero:true}}}});
 var hh=[];for(var i=0;i<24;i++)hh.push(i+"h");
 new Chart($("p"),{type:"bar",data:{labels:hh,datasets:[{label:"Énergie (kWh)",data:j.profil_horaire,backgroundColor:"#26a997"}]},
  options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{ticks:{maxTicksLimit:12}},y:{beginAtZero:true}}}});
 if($("b")){
  var ds=[{label:"Période",data:j.salles.map(function(s){return s.energie}),backgroundColor:"#168b83"}];
  if(j.salles.some(function(s){return s.precedent>0}))ds.push({label:"Période précédente",data:j.salles.map(function(s){return s.precedent}),backgroundColor:"#9ca3af"});
  new Chart($("b"),{type:"bar",data:{labels:j.salles.map(function(s){return s.nom}),datasets:ds},
   options:{responsive:true,maintainAspectRatio:false,indexAxis:"y",plugins:{legend:{display:ds.length>1,position:"bottom"}}}});
 }
 if($("c"))new Chart($("c"),{type:"doughnut",data:{labels:j.alertes.par_niveau.map(function(n){return n.niveau}),datasets:[{data:j.alertes.par_niveau.map(function(n){return n.n}),backgroundColor:["#f97316","#dc2626","#16a34a","#6366f1"]}]},
  options:{responsive:true,maintainAspectRatio:false,cutout:"58%",plugins:{legend:{position:"bottom"}}}});
 new Chart($("d"),{type:"bar",data:{labels:j.equipements.map(function(e){return e.nom+" ("+e.salle+")"}),datasets:[{label:"Énergie (kWh)",data:j.equipements.map(function(e){return e.energie}),backgroundColor:P}]},
  options:{responsive:true,maintainAspectRatio:false,indexAxis:"y",plugins:{legend:{display:false}}}});
 new Chart($("t"),{type:"doughnut",data:{labels:j.types.map(function(t){return t.type}),datasets:[{data:j.types.map(function(t){return t.energie}),backgroundColor:P}]},
  options:{responsive:true,maintainAspectRatio:false,cutout:"58%",plugins:{legend:{position:"bottom"}}}});
}
function csv(j){
 function c(v){return '"'+String(v==null?"":v).replace(/"/g,'""')+'"'}
 var L=["Analyse;"+j.periode.debut+";"+j.periode.fin+";"+(j.salle||"Tout le bâtiment"),"","Salle;Energie_kWh;Part_%;Puissance_moy_kW;Alertes;Precedent_kWh;Evolution_%"];
 j.salles.forEach(function(s){L.push([c(s.nom),s.energie,s.part_pct,s.puissance_moy,s.alertes,s.precedent,s.variation_pct==null?"":s.variation_pct].join(";"))});
 L.push("","Equipement;Type;Salle;Energie_kWh;Alertes");
 j.equipements.forEach(function(e){L.push([c(e.nom),c(e.type),c(e.salle),e.energie,e.alertes].join(";"))});
 var b=new Blob(["\ufeff"+L.join("\r\n")],{type:"text/csv;charset=utf-8"}),a=document.createElement("a");
 a.href=URL.createObjectURL(b);a.download="analyse_"+j.periode.debut+"_"+j.periode.fin+".csv";document.body.appendChild(a);a.click();a.remove();
}
function lancer(d1,d2,salle,tarif){
 var nomS="";if(salle)SALLES.forEach(function(s){if(String(s.id)===String(salle))nomS=" · "+s.nom});
 bulle("Analyse du "+esc(d1)+" au "+esc(d2)+esc(nomS),"me");
 var g="g"+(++nb),w=bulle("Calcul en cours…","bot wide"),q="?debut="+encodeURIComponent(d1)+"&fin="+encodeURIComponent(d2)+(salle?"&salle="+encodeURIComponent(salle):"");
 fetch("/api/assistant/analyse"+q).then(function(r){return r.json().then(function(j){return {ok:r.ok,j:j}})}).then(function(x){
  if(!x.ok){w.textContent=x.j.erreur||"Erreur";return}
  w.innerHTML=rendu(x.j,g,tarif||0);
  if(!x.j.nb_mesures)return;
  graphiques(x.j,g);
  w.querySelector("[data-act=csv]").onclick=function(){csv(x.j)};
  w.querySelector("[data-act=pdf]").onclick=function(){w.classList.add("printing");document.body.classList.add("pr");window.print();document.body.classList.remove("pr");w.classList.remove("printing")};
  log.scrollTop=w.offsetTop-10;
  if(!IA)return;
  var c=bulle("<span class='mut'>Commentaire IA en cours de génération…</span>","bot");
  fetch("/api/assistant/commentaire"+q).then(function(r){return r.json()}).then(function(j){
   c.innerHTML=j.texte?"<b>Commentaire IA</b> <small class='mut'>(généré automatiquement, chiffres contrôlés ; les tableaux font foi)</small><p>"+esc(j.texte)+"</p>":"<small class='mut'>"+esc(j.erreur||"Pas de commentaire.")+"</small>";
   log.scrollTop=log.scrollHeight
  }).catch(function(){c.textContent="Commentaire IA indisponible."})
 }).catch(function(){w.textContent="Erreur réseau."})
}
function demander(){
 if(!FIRST){bulle("Aucune donnée dans la base.","bot");return}
 var opts="<option value=''>Tout le bâtiment</option>"+SALLES.map(function(s){return "<option value='"+s.id+"'>"+esc(s.nom)+"</option>"}).join("");
 var b=bulle("<b>Quelle période voulez-vous analyser ?</b><div class='per'><label>Du <input type='date' class='d1' min='"+FIRST+"' max='"+LAST+"' value='"+addDays(LAST,-6)+"'></label><label>au <input type='date' class='d2' min='"+FIRST+"' max='"+LAST+"' value='"+LAST+"'></label><label>Salle <select class='sl'>"+opts+"</select></label><label>Tarif par kWh (facultatif)<input type='number' class='tf' min='0' step='any' placeholder='ex : 0.15' style='width:130px'></label><button class='btn ok' type='button'>Analyser</button></div><div class='per'><button class='btn light' data-n='1' type='button'>Dernier jour</button><button class='btn light' data-n='7' type='button'>7 jours</button><button class='btn light' data-n='30' type='button'>30 jours</button><button class='btn light' data-n='0' type='button'>Tout</button></div><small class='mut'>Données disponibles du "+FIRST+" au "+LAST+". Le tarif sert uniquement à calculer un coût estimé : kWh × tarif que vous saisissez.</small>","bot");
 function opt(){return [b.querySelector(".sl").value,parseFloat(b.querySelector(".tf").value)||0]}
 b.querySelector(".ok").onclick=function(){var o=opt();lancer(b.querySelector(".d1").value,b.querySelector(".d2").value,o[0],o[1])};
 [].forEach.call(b.querySelectorAll("[data-n]"),function(x){x.onclick=function(){var n=+x.dataset.n,o=opt();lancer(n?addDays(LAST,-(n-1)):FIRST,LAST,o[0],o[1])}});
}
function envoyer(){
 var t=inp.value.trim();if(!t)return;inp.value="";bulle(esc(t),"me");
 var dates=t.match(/\d{4}-\d{2}-\d{2}/g);
 if(dates&&dates.length>=2)lancer(dates[0],dates[1],"",0);
 else if(/analys/i.test(t))demander();
 else bulle("Je sais faire une chose : analyser le système. Écrivez « analyse le système », ou donnez deux dates (ex : 2026-11-01 2026-11-15).","bot");
}
document.getElementById("chatSend").onclick=envoyer;
inp.addEventListener("keydown",function(e){if(e.key==="Enter")envoyer()});
bulle("Bonjour. Écrivez <b>« analyse le système »</b> : je vous demande la période, la salle (facultatif) et un tarif (facultatif), puis j'affiche consommation, constats, alertes, salles, équipements, comparaisons et graphiques.","bot");
})();
</script>"""
