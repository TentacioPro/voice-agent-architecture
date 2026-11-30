"""Print a new operator token once, with its STUDIO_OPERATOR_TOKENS entry (only the hash is stored):

    python scripts/studio/new_token.py <subject> <role>[+<role>...]

Roles: creator, publisher, reviewer, operations.
"""

import hashlib
import secrets
import sys

ROLES = ("creator", "publisher", "reviewer", "operations")
if len(sys.argv) != 3:
    raise SystemExit(__doc__)
subject, roles = sys.argv[1].lower(), sys.argv[2]
if any(r not in ROLES for r in roles.split("+")):
    raise SystemExit(f"roles must be from {ROLES}, joined with +")
tok = f"nks_{secrets.token_urlsafe(32)}"
print(f"token (give to {subject}, shown once): {tok}")
print(f"env entry (append to STUDIO_OPERATOR_TOKENS): {subject}:{roles}:{hashlib.sha256(tok.encode()).hexdigest()}")
