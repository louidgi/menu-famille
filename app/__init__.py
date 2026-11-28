# SPDX-License-Identifier: AGPL-3.0-or-later
import os
__version__ = os.getenv("APP_VERSION", "").lstrip("v") or "dev"   # injecté par la CI depuis le tag Git