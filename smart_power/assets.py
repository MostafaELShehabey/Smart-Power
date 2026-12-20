"""The app's own scripts and styles, loaded again after each change (20-12-2026).

Nginx tells the browser, and the proxy in front of the public site, to keep an asset for a year.
A file under the same address is then never asked for again: after the single menu's update the
old sp_shell.js and sp_theme.css were still the ones served. So each address ends with a stamp of
the file's content, `…/sp_shell.js?v=1a2b3c4d`: a changed file has another address, an unchanged
one keeps its own and stays cached.
"""

import hashlib
from pathlib import Path

PREFIX = "/assets/smart_power/"
PUBLIC = (Path(__file__).parent / "public").resolve()
STAMP_LENGTH = 8  # sp-allow-number: letters of the content hash in the address


def fresh(path: str) -> str:
	"""The asset's address with the stamp of its content; as given when the file is not there
	(or is not a file of the app's public folder)."""
	file = (PUBLIC / path.removeprefix(PREFIX)).resolve()
	if not file.is_relative_to(PUBLIC) or not file.is_file():
		return path
	stamp = hashlib.md5(file.read_bytes(), usedforsecurity=False).hexdigest()[:STAMP_LENGTH]
	return f"{path}?v={stamp}"
