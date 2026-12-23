# Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, version 3.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""The design studio's calls as its website sends them: a design manager works with their own business's designs, print jobs
and papers, and a customer of the business, somebody signed out and another business's design manager get nothing."""

import base64
import json
import os
import sys
import unittest

from . import CORE  # noqa: F401  (puts the core checkout on sys.path)
from pulsar import http_api, sdk_doctypes_v16, tenancy
from tests.business_calls import ANN, BEN, BOSS, GIL, GUS, BusinessCalls

SPECS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "doctype_specs.json")
MANAGER = "Design Manager"
MAYA, MAX, GINO = BEN, "tom@acme.io", GUS  # design managers: two at acme, one at globex
SVG = '<svg xmlns="http://www.w3.org/2000/svg"><rect width="8" height="8"/></svg>'
SYSTEMS, REQUESTS, PAPERS, PRINTS = "api.design_system.", "api.design_request.", "api.document_request.", "api.print_shop."
CAMPAIGNS = "api.design_campaign."


class StudioCalls(BusinessCalls):
    def setUp(self):
        super().setUp()
        with open(SPECS, encoding="utf-8") as f:
            specs = json.load(f)
        with tenancy.use(tenancy.SHARED):  # the rights a site is set up with
            sdk_doctypes_v16.install_perms(self.store, specs.get("doctypes", specs), "Administrator")
        users = http_api.StoreUsers(self.store)
        for business, people in (("acme", (MAYA, MAX)), ("globex", (GINO,))):
            for person in people:
                with tenancy.use(business):
                    users.set_user(person, "pw", roles=[MANAGER])
                    self.tokens[person] = self.app.auth.sessions.create(person)["access_token"]
                self.change(business, "User", person, roles=[{"role": MANAGER}])
        self.put("acme", "Design System", "Acme look", system_name="Acme look", brand_name="Acme")
        self.put("acme", "Design Request", "DR-1", title="Menu", status="Ready", format="a4", requested_by=MAYA,
                 design_system="Acme look", customer="Thandi", creation="2026-12-01 08:00:00")
        self.put("acme", "Design Request", "DR-2", title="Poster", status="Ready", requested_by=MAX,
                 creation="2026-12-02 08:00:00")
        self.put("acme", "Design Candidate", "DC-1", request="DR-1", slot=1, attempt=1, score_before=60, score_after=98,
                 passed=1, selected=0)
        self.put("acme", "Design Print Job", "DPJ-1", candidate="DC-1", request="DR-1", customer="Thandi", status="Draft",
                 quantity=100, layout_json='{"up": 4}')
        self.put("acme", "Design Print Job", "DPJ-2", candidate="DC-1", request="DR-1", status="Delivered", quantity=5)
        self.put("acme", "Document Request", "DOC-1", title="Plan", business_name="Acme", document_scope="Pitch Deck",
                 status="Ready", requested_by=MAYA, outputs=[{"file_path": "/private/files/deck.pdf", "kind": "deck"}])
        self.put("acme", "Design Campaign", "DCAM-1", title="Summer", status="Ready", master_request="DR-1",
                 formats=[{"format": "a4", "action": "Master", "candidate": "DC-1"},
                          {"format": "story", "action": "Regenerate", "derived_request": "DR-1"}])


def every_call():
    """(call, arguments) of all fourteen, each naming a record of acme's where it takes one."""
    svg = base64.b64encode(SVG.encode()).decode()
    return [(CAMPAIGNS + "get_campaign_status", dict(name="DCAM-1")), (CAMPAIGNS + "list_campaigns", {}),
            (REQUESTS + "get_candidate_svg", dict(candidate="DC-1")), (REQUESTS + "get_request_status", dict(name="DR-1")),
            (REQUESTS + "list_requests", {}), (REQUESTS + "upload_file", dict(file_data=svg, filename="logo.svg")),
            (SYSTEMS + "list_design_systems", {}), (PAPERS + "get_document_status", dict(name="DOC-1")),
            (PAPERS + "list_document_requests", {}), (PRINTS + "get_hot_folder_status", {}),
            (PRINTS + "get_print_job", dict(print_job="DPJ-1")), (PRINTS + "list_print_jobs", {}),
            (PRINTS + "save_hot_folder_settings", dict(values=dict(sheet="SRA3"))),
            (PRINTS + "update_print_job", dict(print_job="DPJ-1", values=dict(quantity=1)))]


class WhoSeesADesign(StudioCalls):
    def test_these_are_all_the_calls_of_the_studio(self):
        served = {c[0] for c in sys.modules["pulsar_sdk_cmds_designer_studio_cmds_ported"]._CMDS}
        self.assertEqual({path for path, _ in every_call()}, served)

    def test_somebody_signed_out_gets_nothing(self):
        for path, args in every_call():
            self.refused(path, None, 401, **args)

    def test_a_customer_of_the_business_gets_nothing(self):
        for path, args in every_call():
            self.refused(path, ANN, 403, **args)

    def test_another_business_never_sees_or_changes_a_design(self):
        for path, args in every_call():
            if "name" in args or "candidate" in args or "print_job" in args:
                self.refused(path, GINO, 404, **args)
        for path in (REQUESTS + "list_requests", CAMPAIGNS + "list_campaigns", SYSTEMS + "list_design_systems",
                     PAPERS + "list_document_requests", PRINTS + "list_print_jobs"):
            self.assertEqual(self.ok(path, GINO), [], path)
        for path, args in every_call():
            self.refused(path, GIL, **args)  # and its customer neither


class TheStudio(StudioCalls):
    def test_a_request_shows_its_state_and_its_candidates(self):
        out = self.ok(REQUESTS + "get_request_status", MAYA, name="DR-1")
        self.assertEqual((out["status"], [(c["name"], c["score_after"]) for c in out["candidates"]]), ("Ready", [("DC-1", 98)]))

    def test_the_list_holds_the_requests_i_made_newest_first(self):
        self.put("acme", "Design Request", "DR-3", title="Card", status="Draft", requested_by=MAYA, creation="2026-12-03 08:00:00")
        mine = [r["name"] for r in self.ok(REQUESTS + "list_requests", MAYA)]
        self.assertEqual(mine, ["DR-3", "DR-1"])
        self.assertEqual([r["name"] for r in self.ok(REQUESTS + "list_requests", MAYA, page=2, page_size=1)], ["DR-1"])
        self.assertEqual([r["name"] for r in self.ok(PAPERS + "list_document_requests", MAYA)], ["DOC-1"])
        self.assertEqual(self.ok(PAPERS + "list_document_requests", MAX), [])

    def test_a_design_that_is_not_ready_says_so(self):
        self.refused(REQUESTS + "get_candidate_svg", MAYA, 417, "no compliant SVG yet", candidate="DC-1")

    def test_a_campaign_shows_every_format(self):
        out = self.ok(CAMPAIGNS + "get_campaign_status", MAYA, name="DCAM-1")
        self.assertEqual([f["format"] for f in out["formats"]], ["a4", "story"])
        self.assertEqual(out["formats"][0]["candidate"]["name"], "DC-1")
        self.assertEqual([c["name"] for c in out["formats"][1]["candidates"]], ["DC-1"])
        self.assertEqual([c["name"] for c in self.ok(CAMPAIGNS + "list_campaigns", MAYA)], ["DCAM-1"])

    def test_the_systems_and_the_papers_read(self):
        self.assertEqual([s["name"] for s in self.ok(SYSTEMS + "list_design_systems", MAYA)], ["Acme look"])
        self.assertEqual(self.ok(PAPERS + "get_document_status", MAYA, name="DOC-1")["outputs"],
                         [{"file_path": "/private/files/deck.pdf", "kind": "deck"}])

    def test_the_print_board_changes_only_the_production_fields(self):
        out = self.ok(PRINTS + "update_print_job", MAYA, print_job="DPJ-1",
                      values=dict(quantity=250, stock="300gsm", status="In Production", customer="Somebody else", sales_invoice="INV-9"))
        self.assertEqual((out["quantity"], out["stock"], out["status"], out["layout"]), (250, "300gsm", "In Production", {"up": 4}))
        row = self.row("acme", "Design Print Job", "DPJ-1")
        self.assertEqual((row["customer"], row.get("sales_invoice")), ("Thandi", None))
        self.assertEqual([j["name"] for j in self.ok(PRINTS + "list_print_jobs", MAYA, status="Delivered")], ["DPJ-2"])
        self.assertEqual(self.ok(PRINTS + "get_print_job", MAYA, print_job="DPJ-1")["quantity"], 250)

    def test_a_print_job_takes_only_a_state_it_can_be_in(self):
        self.refused(PRINTS + "update_print_job", MAYA, 417, print_job="DPJ-1", values=dict(status="Lost"))

    def test_the_same_change_sent_twice_counts_once(self):
        for _ in range(2):
            self.ok(PRINTS + "update_print_job", MAYA, print_job="DPJ-1", values=dict(quantity=250))
        self.assertEqual(self.row("acme", "Design Print Job", "DPJ-1")["quantity"], 250)
        self.assertEqual(len(self.rows("acme", "Design Print Job")), 2)

    def test_the_settings_are_kept_per_business(self):
        self.ok(PRINTS + "save_hot_folder_settings", MAYA, values=dict(sheet="SRA3"))
        self.assertEqual(self.ok(PRINTS + "get_hot_folder_status", MAYA)["sheet"], "SRA3")
        self.assertNotEqual(self.ok(PRINTS + "get_hot_folder_status", GINO)["sheet"], "SRA3")


if __name__ == "__main__":
    unittest.main()
