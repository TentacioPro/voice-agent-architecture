"""Print a new operator token and the STUDIO_OPERATOR_TOKENS entry for it: python scripts/studio/new_token.py admin"""

import hashlib
import secrets
import sys

role = sys.argv[1] if len(sys.argv) > 1 else "operator"
if role not in ("viewer", "operator", "admin"):
    raise SystemExit("role must be viewer | operator | admin")
tok = f"nks_{role[:3]}_{secrets.token_urlsafe(32)}"
print(f"token (give to the operator, shown once): {tok}")
print(f"env entry (append to STUDIO_OPERATOR_TOKENS): {role}:{hashlib.sha256(tok.encode()).hexdigest()}")
