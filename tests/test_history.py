# SPDX-License-Identifier: AGPL-3.0-or-later
from datetime import timedelta
from app import shopping as SH


def test_historique_groupe_par_jour_net_et_sans_aujourdhui(conn, clock):
    d0 = clock.day
    SH.apply_ops(conn, [{"op_id": "h1", "type": "buy", "ingredient": "lait", "qty": 1000}])
    SH.apply_ops(conn, [{"op_id": "h2", "type": "buy", "ingredient": "lait", "qty": 500}])
    SH.apply_ops(conn, [{"op_id": "h3", "type": "buy", "ingredient": "oeuf", "qty": 6}])
    SH.apply_ops(conn, [{"op_id": "h4", "type": "unbuy", "ingredient": "oeuf"}])   # net 0 : absent
    clock.advance(1)
    SH.apply_ops(conn, [{"op_id": "h5", "type": "buy", "ingredient": "riz", "qty": 500}])  # aujourd'hui : exclu
    h = SH.history(conn, 30)
    assert h["today"] == (d0 + timedelta(days=1)).isoformat()
    assert [d["date"] for d in h["days"]] == [d0.isoformat()]
    assert h["days"][0]["items"] == [{"ingredient": "lait", "qty": 1500.0, "text": "1,5 L"}]


def test_panier_se_vide_au_changement_de_jour(conn, clock):
    SH.apply_ops(conn, [{"op_id": "p1", "type": "buy", "ingredient": "oeuf", "qty": 6}])
    assert any(i["ingredient"] == "oeuf" and i["status"] == "done" for i in SH.compute_list(conn)["items"])
    clock.advance(1)
    assert not any(i["ingredient"] == "oeuf" for i in SH.compute_list(conn)["items"])
