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

"""Which folders of the server's own disk the studio may touch.

The hot folder and a document request each hold paths that a business types in. Without a limit a business could name any
folder: the hot folder moves every file it finds there. So only what lies inside the folder that the server's own
configuration gives the studio (`studio_folder` in the site's configuration, which no business can write) is used, and on
a server that many businesses share there is none."""

import os

from pulsar import sdk_fx_v16 as fx
from pulsar import tenancy

HOT_REFUSED = "The hot folder can't be used here. Upload the files in the studio instead."


def allowed(path):
    """The real path when the studio may use this folder, else None."""
    base = None if tenancy.enabled() else fx.conf.get("studio_folder")
    if not (path and base and os.path.isabs(str(path))):
        return None
    base, real = os.path.realpath(base), os.path.realpath(str(path))
    return real if real == base or real.startswith(base.rstrip(os.sep) + os.sep) else None


def hot(cfg):
    """(inbox, outbox) of the hot folder's settings, or None when either may not be used."""
    pair = allowed(cfg.get("inbox")), allowed(cfg.get("outbox"))
    return pair if all(pair) else None
