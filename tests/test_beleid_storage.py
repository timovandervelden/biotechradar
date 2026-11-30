"""Pagina Beleid tegen PostgreSQL: iedere indeling is een nieuwe versie, de mens gaat voor, een keuze uit de lijnen telt niet,
en de back-up neemt de tabel mee."""
import json
import tempfile
from pathlib import Path
from uuid import uuid4

from src.radar_app.beleid import Beleid
from src.radar_app.storage_core import StorageValidationError

from _storage_extra_support import IsolatedStoreCase


class BeleidIndelingPostgreSQLTest(IsolatedStoreCase):
    def test_versies_mens_gaat_voor_en_back_up(self):
        markt = [{"baseline_id": "b1", "title": "Opschaling", "dossier": {"stokt": {"knelpunten": [{"id": "KG2", "status": "gekoppeld"}]},
                                                                          "beweging": {"oordeel": "zet_door"}}}]
        service = Beleid(self.store, lambda: markt)
        voor = service.overzicht()
        self.assertEqual((voor["dossiers"], voor["model_calls"], voor["jev"]), ([], 0, False))
        punt = next(p for p in voor["zonder_knelpunt"] if p["regel"] and p["regel"]["stand"] == "voorstel")
        self.assertIsNone(punt["indeling"])

        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO beleid_indeling(version_id, kernpunt, kop, version_number, keuze_uit, lijn, herkomst) "
                           "VALUES (%s, %s, %s, 1, 'lijn', 'toelating', 'mens')", (str(uuid4()), punt["ref"], punt["kop"]))
        self.assertEqual(service.overzicht()["te_delen"], voor["te_delen"], "een keuze uit de lijnen telt niet")

        jev = self.store.save_beleid_indeling(punt["ref"], punt["kop"], "KG2", "jev", kansen={"KG2": 0.8}, verslag={"model": "jev-test"}, changed_by="jev")
        self.assertEqual((jev["version_number"], jev["keuze_uit"], jev["kansen"], jev["schuurt"]), (2, "knelpunt", {"KG2": 0.8}, False))
        kg2 = service.overzicht()["dossiers"][0]
        self.assertEqual((kg2["id"], kg2["oordeel"], [p["ref"] for p in kg2["stappen"]["regel"]]), ("KG2", "markt_wacht", [punt["ref"]]))
        self.assertEqual(service.per_knelpunt(markt)["KG2"]["oordeel"], "markt_wacht")

        service.oordeel(punt["ref"], {"knelpunt": "KG2", "schuurt": True, "rol": None})
        self.store.save_beleid_indeling(punt["ref"], punt["kop"], "KO1", "jev")
        kg2 = service.overzicht()["dossiers"][0]
        self.assertEqual((kg2["id"], kg2["oordeel"], kg2["stappen"]["regel"][0]["indeling"]["herkomst"]), ("KG2", "schuurt", "mens"),
                         "een nieuwere jev-versie overschrijft de mens niet")
        self.assertEqual([v["version_number"] for v in self.store.beleid_indelingen() if v["kernpunt"] == punt["ref"]], [1, 2, 3, 4])

        probleem = next(p for p in voor["zonder_knelpunt"] if p["rol"] == "plan")
        rol = service.oordeel(probleem["ref"], {"knelpunt": "KG2", "schuurt": False, "rol": "probleem"})["indeling"]
        self.assertEqual(rol["rol"], "probleem")
        self.assertIn(probleem["ref"], [p["ref"] for p in service.overzicht()["dossiers"][0]["stappen"]["probleem"]])

        for ref, payload in ((punt["ref"], {"knelpunt": "KX9", "schuurt": False, "rol": None}), (punt["ref"], {"knelpunt": None, "schuurt": False}),
                             ("x-99", {"knelpunt": None, "schuurt": False, "rol": None}), (punt["ref"], {"knelpunt": None, "schuurt": "ja", "rol": None}),
                             (punt["ref"], {"knelpunt": "KG2", "schuurt": False, "rol": "plan"}),
                             (probleem["ref"], {"knelpunt": "KG2", "schuurt": False, "rol": "regel"})):
            with self.assertRaises(StorageValidationError):
                service.oordeel(ref, payload)
        with self.assertRaises(StorageValidationError):
            self.store.save_beleid_indeling(punt["ref"], punt["kop"], None, "model")

        pad = Path(tempfile.mkdtemp(prefix="radar-beleid-")) / "backup.json"
        self.store.backup(pad)
        rijen = json.loads(pad.read_text(encoding="utf-8"))["tables"]["beleid_indeling"]
        self.assertEqual((len(rijen), sorted({r[11] for r in rijen})), (5, ["knelpunt", "lijn"]))
