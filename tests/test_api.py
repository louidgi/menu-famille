# SPDX-License-Identifier: AGPL-3.0-or-later
import pytest
import requests
from fastapi.testclient import TestClient
from app import config, db, importer, updates


@pytest.fixture
def client(tmp_path, monkeypatch, clock):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "menu.db")
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(config, "APP_PASSWORD", "mdp-test")
    from app import auth
    auth._fails.clear()
    from app.main import app
    with TestClient(app) as c:
        yield c


def login(c, pw="mdp-test"):
    return c.post("/api/login", json={"password": pw})


def test_api_protegee(client):
    for path in ("/api/plan", "/api/shopping", "/api/recipes", "/api/settings", "/api/backup"):
        assert client.get(path).status_code == 401
    assert client.get("/healthz").status_code == 200


def test_login_mauvais_mot_de_passe_puis_limitation(client):
    assert login(client, "faux").status_code == 401
    for _ in range(5):
        login(client, "faux")
    assert login(client).status_code == 429  # même avec le bon mot de passe : verrouillé 15 min


def test_session_cookie_et_deconnexion(client):
    r = login(client)
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert client.get("/api/me").status_code == 200
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401


def test_session_expiree(client, clock):
    login(client)
    clock.advance(31)
    assert client.get("/api/me").status_code == 401


def test_changer_le_mot_de_passe_en_env_revoque_les_sessions(client, monkeypatch, tmp_path):
    login(client)
    from app import auth, db
    monkeypatch.setattr(config, "APP_PASSWORD", "nouveau")
    c = db.connect(); auth.init_user(c); c.close()
    assert client.get("/api/me").status_code == 401
    assert login(client, "nouveau").status_code == 200


def test_parcours_complet(client):
    login(client)
    plan = client.get("/api/plan?days=7").json()
    assert len(plan["days"]) == 7 and plan["total_cost"] > 0
    first = next(e for d in plan["days"] for e in d["entries"])
    r = client.post(f"/api/plan/{first['id']}/replace", json={"reason": "refuse_ingredient", "ingredient": "champignons"})
    assert r.status_code == 200
    assert "champignon" in client.get("/api/refused").json()
    rid = client.get("/api/plan").json()["days"][0]["entries"][0]["recipe"]["id"]
    rec = client.get(f"/api/recipes/{rid}").json()
    assert rec["steps"] and rec["ingredients"] and rec["family_portions"] == pytest.approx(3.8)
    shop = client.get("/api/shopping").json()
    assert shop["count_todo"] > 5
    it = shop["items"][0]
    out = client.post("/api/shopping/ops", json={"ops": [{"op_id": "t1", "type": "buy", "ingredient": it["ingredient"], "qty": it["buy_qty"]}]}).json()
    assert out["applied"] == 1
    assert next(i for i in out["list"]["items"] if i["ingredient"] == it["ingredient"])["status"] == "done"


def test_erreurs_metier_en_400(client):
    login(client)
    assert client.post("/api/plan/9999/skip", json={}).status_code == 400
    assert client.post("/api/plan/9999/replace", json={"reason": "autre"}).status_code == 400


def test_import_url_et_enregistrement(client, monkeypatch):
    login(client)
    html = open("tests/fixtures/recette-exemple.html", encoding="utf-8").read()
    monkeypatch.setattr(importer, "fetch_html", lambda url: html)
    d = client.post("/api/recipes/import", json={"url": "https://exemple-recettes.test/gratin"}).json()
    assert d["title"] == "Gratin d'exemple"
    d["ingredients"] = [{"raw": l["raw"], "ingredient": l["ingredient"]} if l["ingredient"] else l["raw"] for l in d["ingredients"]]
    rid = client.post("/api/recipes", json=d).json()["id"]
    assert client.get(f"/api/recipes/{rid}").json()["title"] == "Gratin d'exemple"


def test_import_echec_message_utilisateur(client):
    login(client)
    r = client.post("/api/recipes/import", json={"url": "http://127.0.0.1/x"})
    assert r.status_code == 422 and "privé" in r.json()["detail"]


def test_sauvegarde_telechargeable_et_quotidienne(client, tmp_path):
    login(client)
    r = client.get("/api/backup")
    assert r.status_code == 200 and r.content[:15] == b"SQLite format 3"
    from app.main import backup_db
    assert backup_db() is not None or list((tmp_path / "backups").glob("menu-*.db"))


def test_saisie_manuelle_recette(client):
    login(client)
    rid = client.post("/api/recipes", json={"title": "Crêpes", "servings": 4, "protein": "veggie", "carb": "autre", "meals": "d",
                                              "ingredients": ["250 g de farine", "50 cl de lait", "3 oeufs"], "steps": ["Mélanger.", "Cuire."]}).json()["id"]
    ing = {i["ingredient"]: i for i in client.get(f"/api/recipes/{rid}").json()["ingredients"]}
    assert set(ing) == {"farine", "lait", "oeuf"}

def test_stock_ajout_direct_unite_et_nouvel_article(client):
    login(client)
    assert client.post("/api/stock", json={"name": "Farine", "qty": 1.5, "unit": "kg"}).status_code == 200
    assert client.post("/api/stock", json={"name": "Sirop", "qty": 2, "unit": "l"}).status_code == 200
    s = {x["ingredient"]: x for x in client.get("/api/stock").json()}
    assert s["farine"]["qty"] == pytest.approx(1500)
    assert s["sirop"]["kind"] == "ml" and s["sirop"]["qty"] == pytest.approx(2000)


def test_conditionnement_valide(client):
    login(client)
    assert client.put("/api/ingredients/lait", json={"pack_qty": 6000, "pack_label": "pack de 6 × 1 L", "price": 6.6}).status_code == 200
    lait = next(i for i in client.get("/api/ingredients").json() if i["name"] == "lait")
    assert lait["pack_qty"] == 6000 and lait["pack_label"] == "pack de 6 × 1 L"
    assert client.put("/api/ingredients/lait", json={"pack_qty": -1}).status_code == 400
    assert client.put("/api/ingredients/lait", json={"aisle": "Nimporte"}).status_code == 400


def test_recurrents_ajout_retrait_et_suppression_d_ingredient(client):
    login(client)
    assert client.post("/api/recurrents", json={"name": "Blédine", "weekly_qty": 300, "unit": "g"}).status_code == 200
    assert "blédine" in {r["name"] for r in client.get("/api/recurrents").json()}
    client.delete("/api/recurrents/blédine")
    assert "blédine" not in {r["name"] for r in client.get("/api/recurrents").json()}
    assert client.delete("/api/ingredients/blédine").status_code == 200       # inutilisé, pas du catalogue de départ
    assert client.delete("/api/ingredients/oignon").status_code == 400        # utilisé par des recettes
    assert client.delete("/api/ingredients/papier toilette").status_code == 400   # catalogue de départ


def test_a_propos_protege_et_coherent(client):
    assert client.get("/api/about").status_code == 401
    login(client)
    d = client.get("/api/about").json()
    assert d["version"] and d["schema"] == len(db.MIGRATIONS) and d["python"]


class _R:
    ok = True
    def __init__(self, tag="v1.1.0", url="https://github.com/louidgi/menu-famille/releases/tag/v1.1.0"):
        self.tag, self.url = tag, url
    def json(self):
        return {"tag_name": self.tag, "html_url": self.url}


def _setup(monkeypatch, version, resp):
    monkeypatch.setenv("SOURCE_URL", "https://github.com/louidgi/menu-famille")
    monkeypatch.setattr(updates, "__version__", version)
    monkeypatch.setitem(updates._CACHE, "until", 0.0)
    if isinstance(resp, Exception):
        def boom(*a, **k): raise resp
        monkeypatch.setattr(updates.requests, "get", boom)
    else:
        monkeypatch.setattr(updates.requests, "get", lambda *a, **k: resp)


def test_mise_a_jour_detectee(monkeypatch):
    _setup(monkeypatch, "1.0.0", _R())
    assert updates.update_info()["tag"] == "v1.1.0"


def test_pas_de_mise_a_jour_si_a_jour_ou_en_dev(monkeypatch):
    _setup(monkeypatch, "1.1.0", _R())
    assert updates.update_info() is None
    _setup(monkeypatch, "dev", _R())
    assert updates.update_info() is None


def test_echec_reseau_silencieux_et_url_suspecte_refusee(monkeypatch):
    _setup(monkeypatch, "1.0.0", requests.ConnectionError())
    assert updates.update_info() is None
    _setup(monkeypatch, "1.0.0", _R(url="https://evil.example/x"))
    assert updates.update_info() is None


def test_note_et_favori_sont_independants(client):
    login(client)
    rid = client.get("/api/recipes").json()[0]["id"]
    url = f"/api/recipes/{rid}/rate"
    client.post(url, json={"favorite": True})
    client.post(url, json={"rating": -1})
    r = client.get(f"/api/recipes/{rid}").json()
    assert r["rating"] == -1 and r["favorite"] is True      # changer la note ne retire pas le favori
    client.post(url, json={"rating": 99})
    assert client.get(f"/api/recipes/{rid}").json()["rating"] == 1   # borné
    assert client.post(url, json={"rating": "abc"}).status_code == 400
    assert client.post("/api/recipes/9999/rate", json={"rating": 1}).status_code == 404
