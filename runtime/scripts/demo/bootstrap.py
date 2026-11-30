"""Write the demo stack's local secrets once, so `docker compose up` needs no keys (run by the `secrets` service).

It writes /secrets/demo.env (a fresh Studio service token and the hash of a fresh admin sign-in token) and
/secrets/admin-token.txt (that sign-in token). Both stay in the stack's own Docker volume. A second start
keeps them. The LiveKit keys are fixed local-only values in docker-compose.yml, like the lab's.
"""

import hashlib
import secrets
from pathlib import Path

out = Path("/secrets")
env, token_file = out / "demo.env", out / "admin-token.txt"
if not env.exists():
    admin = "demo_adm_" + secrets.token_urlsafe(32)
    env.write_text(
        f"STUDIO_SERVICE_TOKEN={secrets.token_urlsafe(40)}\n"
        f"STUDIO_OPERATOR_TOKENS=admin:{hashlib.sha256(admin.encode()).hexdigest()}\n",
        encoding="utf-8",
    )
    token_file.write_text(admin + "\n", encoding="utf-8")
    env.chmod(0o644)
    token_file.chmod(0o644)
print("Studio sign-in token:", token_file.read_text(encoding="utf-8").strip())
