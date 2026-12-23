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
from pulsar import http_api, tenancy
from pulsar.ignition.services import TenantFileStore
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
        self.refused(PRINTS + "save_hot_folder_settings", MAYA, 417, "server of your own", values=dict(enabled=1, inbox=there, outbox=out))
        self.assertFalse(self.ok(PRINTS + "get_hot_folder_status", MAYA)["enabled"])

    def test_settings_written_another_way_move_no_file_of_the_server(self):
        there, out = self.another()
        self.change("acme", SETTINGS, SETTINGS, hot_folder_enabled=1, hot_folder_inbox=there, hot_folder_outbox=out)
        self.as_job("process_hot_folder")
        self.assertEqual((os.listdir(there), os.path.exists(out)), (["contract.svg"], False))

    def test_a_papers_request_names_no_folder_of_the_server(self):
        there, _ = self.another()
        self.change("acme", "Document Request", "DOC-1", status="Queued", document_scope="Briefs", workspace_root=there,
                    compliance_root=there)
        pipeline = self.jobs()._lib()
        seen = []
        with mock.patch.object(pipeline.plans_bridge, "export_briefs", lambda name, **at: seen.append(at) or dict(
                output_dir=self.folder, briefs=[], coaching=[])):
            self.as_job(lambda: pipeline.process_document_request("DOC-1"))
        self.assertEqual(seen, [dict(workspace_root=None, compliance_root=None)])

    def jobs(self):
        return sys.modules["pulsar_sdk_cmds_designer_studio_jobs_ported"]

    def as_job(self, job):
        """Run one timed job of the studio for acme, as the worker does."""
        http_api._ctx.registry, http_api._ctx.user = self.reg, http_api.ADMIN
        try:
            with tenancy.use("acme"):
                (job if callable(job) else getattr(self.jobs(), job))()
        finally:
            http_api._ctx.registry = http_api._ctx.user = None


if __name__ == "__main__":
    unittest.main()
