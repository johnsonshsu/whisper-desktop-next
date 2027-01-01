# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""打包後執行檔的進入點。"""

import sys

from desktop.app import main

sys.exit(main())
