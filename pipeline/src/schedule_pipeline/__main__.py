import sys

from . import failure
from .build import main

sys.exit(failure.run(main))
