"""Main chain services wiring."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
os.environ["DRYDOCK_DATA"] = tempfile.mkdtemp(prefix="drydock-chain-")


class MainChainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import db
        import seed

        db.DB_PATH.unlink(missing_ok=True)
        seed.seed_data()

    def test_ships_list(self) -> None:
        from services.ship_registry import list_ships

        items = list_ships()
        self.assertTrue(len(items) >= 1)

    def test_cert_issue_voids_drafts(self) -> None:
        from services.hull_thickness import record_reading
        from services.seaworth_cert import create_draft, issue_formal_from_draft, list_certificates
        from services.ship_registry import create_ship

        # 测厚门槛适航闸：转正需越过测厚门槛，故显式造一条全部合格的船
        ok_ship = create_ship(
            {
                "imo_code": "9990001",
                "ship_name": "贯验合格船",
                "ship_type": "多用途",
                "gross_tonnage": 20000.0,
                "flag_state": "中国",
            },
            "dispatcher",
        )
        ok_sid = int(ok_ship["id"])
        record_reading(
            {
                "ship_id": ok_sid,
                "zone_code": "D-BOT-01",
                "plate_side": "底板",
                "reading_mm": 12.0,
                "min_allow_mm": 10.0,
                "gauge_serial": "UT-0001",
            },
            "dispatcher",
        )

        draft = create_draft(
            {"ship_id": ok_sid, "cert_no": "SWC-TEST-DR", "remarks": "unittest"},
            "dispatcher",
        )
        formal = issue_formal_from_draft(int(draft["id"]), "SWC-TEST-FM", "dispatcher")
        self.assertEqual(formal["status"], "正式")
        certs = list_certificates(ok_sid)
        statuses = {c["cert_no"]: c["status"] for c in certs}
        self.assertEqual(statuses.get("SWC-TEST-FM"), "正式")
        self.assertEqual(statuses.get("SWC-TEST-DR"), "作废")

    def test_exit_survey_complete(self) -> None:
        from services.exit_survey import complete_survey, list_surveys

        surveys = list_surveys()
        self.assertTrue(surveys)
        sid = int(surveys[0]["id"])
        row = complete_survey(sid, "dispatcher")
        self.assertIn(row["result"], {"通过", "不通过"})


if __name__ == "__main__":
    unittest.main()