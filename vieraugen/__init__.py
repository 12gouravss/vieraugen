"""VierAugen: fatigue-aware approval for AI automations."""
import sys

if sys.version_info < (3, 10):
    sys.exit(f"VierAugen needs Python 3.10 or newer. This is Python {sys.version.split()[0]}.\n"
             "With conda: conda create -y -n vieraugen python=3.12 && conda activate vieraugen")
