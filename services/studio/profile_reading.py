"""The load check with judges who read their plan for 15 to 45 seconds before they approve it (WEB-062). On this branch only, for measuring.

    DEMO_PASSCODE=... python profile_reading.py URL"""
import os
import random
import sys
import threading
import time

import load_check

approve, rest, one = load_check.Judge.approve, random.Random(7), threading.Lock()


def after_reading(self):
    with one:
        seconds = rest.uniform(15, 45)
    time.sleep(seconds)
    approve(self)


load_check.Judge.approve = after_reading
load_check.run(sys.argv[1], os.environ["DEMO_PASSCODE"], slow_is_fine=True, ip_header="X-Forwarded-For")
