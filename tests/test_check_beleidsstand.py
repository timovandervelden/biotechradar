import unittest

from src.radar_app.kaartenset import load_kaartenset
from scripts.check_beleidsstand import stand_uit_oeil

# Ingekorte tekst van een OEIL-procedurepagina, zoals pagina_tekst die maakt.
LOPEND = ("Status Awaiting committee decision Key events 16/12/2025 Legislative proposal published COM(2025)1031 Summary "
          "12/02/2026 Committee referral announced in Parliament, 1st reading 10/11/2026 Vote in committee, 1st reading "
          "Forecasts pdf Forecasts Date Subject 23/11/2026 Indicative plenary sitting date, 1st reading Technical information")
AFGEROND = ("Status Procedure completed Key events 05/07/2023 Legislative proposal published COM(2023)0411 Summary "
            "28/01/2026 Approval in committee of the text agreed at early 2nd reading interinstitutional negotiations "
            "17/06/2026 Final act signed 26/06/2026 Final act published in Official Journal Technical information")


class StandUitOeilTest(unittest.TestCase):
    def setUp(self):
        self.standen = load_kaartenset().beleidsankers["standen"]

    def test_lopende_procedure_is_voorstel_met_geplande_stemming(self):
        self.assertEqual(stand_uit_oeil(LOPEND, self.standen),
                         {"stand": "voorstel", "stand_datum": "2025-12-16",
                          "volgende_stap": {"datum": "2026-11-23", "wat": "Indicative plenary sitting date, 1st reading"}})

    def test_gepubliceerde_handeling_is_aangenomen(self):
        self.assertEqual(stand_uit_oeil(AFGEROND, self.standen),
                         {"stand": "aangenomen", "stand_datum": "2026-06-26", "volgende_stap": None})


if __name__ == "__main__":
    unittest.main()
