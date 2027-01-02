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

"""The files of the design studio: an uploaded design is kept privately and reads back, and the studio of a business never
reaches the folders of the server that all businesses share."""

import base64
import os
import sys
import tempfile
import unittest
from unittest import mock

from . import CORE  # noqa: F401  (puts the core checkout on sys.path)
from pulsar import http_api, platform_api_v16, tenancy
from pulsar.ignition.services import TenantFileStore
from pulsar.plans import schemas
from .test_who_sees_a_design import ANN, GINO, MAYA, PRINTS, REQUESTS, SVG, StudioCalls

SETTINGS = "Design Studio Settings"
DATA = base64.b64encode(SVG.encode()).decode()


class FilesOfTheStudio(StudioCalls):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.reg.file_store = TenantFileStore(os.path.join(folder.name, "site"))

    def test_an_uploaded_design_is_private_and_reads_back(self):
        url = self.ok(REQUESTS + "upload_file", MAYA, file_data="data:image/svg+xml;base64," + DATA, filename="../../logo.svg")["file_url"]
        [f] = self.rows("acme", "File", file_url=url)
        self.assertEqual((f["is_private"], f["file_name"], f["owner"]), (1, "logo.svg", MAYA))
        self.change("acme", "Design Candidate", "DC-1", compliant_svg=url)
        self.assertEqual(self.ok(REQUESTS + "get_candidate_svg", MAYA, candidate="DC-1")["svg"], SVG)
        self.refused(REQUESTS + "get_candidate_svg", GINO, 404, candidate="DC-1")
        self.refused(REQUESTS + "get_candidate_svg", ANN, 403, candidate="DC-1")

    def test_only_a_picture_or_a_questions_file_that_can_be_read_is_taken(self):
        self.refused(REQUESTS + "upload_file", MAYA, 417, "Upload a PNG", file_data=DATA, filename="run.exe")
        self.refused(REQUESTS + "upload_file", MAYA, 417, "could not be read", file_data="abc", filename="logo.svg")
        self.refused(REQUESTS + "upload_file", ANN, 403, file_data=DATA, filename="logo.svg")

    def another(self):
        """A folder on the server with a file that is not this business's, and an empty one."""
        there, out = os.path.join(self.folder, "there"), os.path.join(self.folder, "out")
        os.mkdir(there)
        with open(os.path.join(there, "contract.svg"), "w", encoding="utf-8") as f:
            f.write(SVG)
        return there, out

    def test_a_business_cannot_point_its_hot_folder_at_the_server(self):
        there, out = self.another()
        self.refused(PRINTS + "save_hot_folder_settings", MAYA, 417, "can't be used here", values=dict(enabled=1, inbox=there, outbox=out))
        self.assertFalse(self.ok(PRINTS + "get_hot_folder_status", MAYA)["enabled"])

    def test_settings_written_another_way_move_no_file_of_the_server(self):
        there, out = self.another()
        self.change("acme", SETTINGS, SETTINGS, hot_folder_enabled=1, hot_folder_inbox=there, hot_folder_outbox=out)
        self.as_job("process_hot_folder")
        self.assertEqual((os.listdir(there), os.path.exists(out)), (["contract.svg"], False))

    def papers(self, business, name, **values):
        """Make a request for papers as a design manager can, run it as the worker does, and give its row back."""
        self.put(business, "Document Request", name, **dict(dict(business_name="SunriseTraders", status="Queued",
                 document_scope="Plan Chapters", requested_by=MAYA), **values))
        pipeline = self.jobs()._lib()
        self.as_job(lambda: pipeline.process_document_request(name), business)
        return self.row(business, "Document Request", name)

    def answers(self, business, **answers):
        """An answered questions.md in the business's own files; its address."""
        text = schemas.render_questions_md("business", "Sunrise Traders", seed=answers, include_full=True)
        with tenancy.use(business):
            return platform_api_v16.save_file(self.reg, "questions.md", text.encode(), 1)["file_url"]

    def test_a_papers_request_names_no_folder_of_the_server(self):
        there, _ = self.another()
        url = self.answers("acme", trading_name="Sunrise Traders")
        for field in ("workspace_root", "compliance_root", "profile_pack_dir"):
            with self.subTest(field=field):
                row = self.papers("acme", "DOC-" + field, questions_file=url, **{field: there})
                self.assertEqual((row["status"], "folder of the server" in row["error_message"]), ("Failed", True))
        self.assertEqual(os.listdir(there), ["contract.svg"])

    def test_two_businesses_of_the_same_name_never_meet_in_the_papers(self):
        row = self.papers("acme", "DOC-A", questions_file=self.answers("acme", trading_name="Sunrise Traders", mission="Only acme says this"))
        self.assertEqual((row["status"], bool(row["outputs"])), ("Ready", True), row.get("error_message"))
        mine = {f["file_name"]: f for f in self.rows("acme", "File", attached_to_name="DOC-A")}
        mine.pop("questions.md", None)  # the answers the request names: whoever may read the request opens them too
        self.assertEqual(set(mine), {o["file_path"].replace("/", "-") for o in row["outputs"]})
        self.assertEqual({f["is_private"] for f in mine.values()}, {1})
        with tenancy.use("acme"):
            text = b"".join(self.reg.file_store.read(f["file_url"]) for f in mine.values()).decode()
        self.assertIn("Sunrise Traders", text)
        other = self.papers("globex", "DOC-B")  # the same name, and no answers of its own
        self.assertEqual((other["status"], other["error_message"]), ("Failed", "Add the answered questions.md to this request first."))
        self.assertEqual((other.get("outputs") or [], self.rows("globex", "File", attached_to_name="DOC-B")), ([], []))

    def test_papers_made_again_take_the_place_of_the_first_and_name_no_folder(self):
        url = self.answers("acme", trading_name="Sunrise Traders")
        first = self.papers("acme", "DOC-A", questions_file=url)
        names = sorted(f["file_name"] for f in self.rows("acme", "File", attached_to_name="DOC-A"))
        self.change("acme", "Document Request", "DOC-A", status="Queued")
        self.as_job(lambda: self.jobs()._lib().process_document_request("DOC-A"))
        self.assertEqual(sorted(f["file_name"] for f in self.rows("acme", "File", attached_to_name="DOC-A")), names)
        self.assertNotIn(tempfile.gettempdir(), first.get("warnings") or "")

    def test_on_a_server_of_its_own_only_the_studio_folder_counts(self):
        there, _ = self.another()
        folders = self.jobs()._lib("folders")
        inside = os.path.join(self.folder, "studio", "in")
        os.makedirs(inside)
        os.symlink(there, os.path.join(self.folder, "studio", "link"))
        http_api._ctx.registry = self.reg
        self.addCleanup(setattr, http_api._ctx, "registry", None)
        self.reg.conf = dict(getattr(self.reg, "conf", None) or {}, studio_folder=os.path.join(self.folder, "studio"))
        paths = (inside, there, os.path.join(inside, "..", "..", "there"), os.path.join(self.folder, "studio", "link"),
                 os.path.join(self.folder, "studio-2"), "in", "", None)
        with mock.patch.object(folders.tenancy, "enabled", lambda: False):
            self.assertEqual([bool(folders.allowed(p)) for p in paths], [True] + [False] * 7)
            self.reg.conf.pop("studio_folder")
            self.assertIsNone(folders.allowed(inside))
        self.reg.conf["studio_folder"] = self.folder  # on a shared server not even the server's own word opens one
        self.assertIsNone(folders.allowed(inside))

    def jobs(self):
        return sys.modules["pulsar_sdk_cmds_designer_studio_jobs_ported"]

    def as_job(self, job, business="acme"):
        """Run one timed job of the studio for a business, as the worker does."""
        http_api._ctx.registry, http_api._ctx.user = self.reg, http_api.ADMIN
        try:
            with tenancy.use(business):
                (job if callable(job) else getattr(self.jobs(), job))()
        finally:
            http_api._ctx.registry = http_api._ctx.user = None


if __name__ == "__main__":
    unittest.main()
