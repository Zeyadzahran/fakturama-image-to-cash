"""Fakturama Image-to-Cash: one order image to a saved Order and a linked Invoice."""

import warnings

# pywinauto 0.6.9 has an invalid escape in a docstring, and Python warns about it on import.
warnings.filterwarnings("ignore", "invalid escape sequence", SyntaxWarning)
