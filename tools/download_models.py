# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""從命令列下載模型：python -m tools.download_models large-v3-turbo"""

import sys
import time

from core.models import MODELS, download

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for key in sys.argv[1:]:
        last = 0.0

        def show(done: int, total: int) -> None:
            global last
            if time.monotonic() - last > 5 or done == total:
                last = time.monotonic()
                print(f"{key}: {done / 1e9:.2f} / {total / 1e9:.2f} GB", flush=True)

        print("完成：", download(MODELS[key], on_progress=show), flush=True)
