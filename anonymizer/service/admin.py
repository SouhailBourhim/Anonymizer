"""Crée le premier compte (aucun compte par défaut).

python -m anonymizer.service.admin EMAIL ROLE
Mot de passe demandé au clavier, ou lu dans ANON_NEW_PASSWORD (Compose, scripts).
"""

import getpass
import os
import sys

from sqlalchemy import select

from .db import ROLES, User, audit, make_sessionmaker
from .security import hash_password
from .settings import from_env


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ROLES:
        print(__doc__, f"Rôles : {', '.join(ROLES)}", file=sys.stderr)
        return 2
    email, role = argv[0].lower(), argv[1]
    password = os.environ.get("ANON_NEW_PASSWORD") or getpass.getpass("Mot de passe : ")
    if len(password) < 12:
        print("mot de passe trop court (12 caractères minimum)", file=sys.stderr)
        return 2
    with make_sessionmaker(from_env().database_url)() as s:
        if s.scalar(select(User).where(User.email == email)):
            print("utilisateur existant", file=sys.stderr)
            return 1
        user = User(email=email, password_hash=hash_password(password), role=role)
        s.add(user)
        s.flush()
        audit(s, None, "user.create", str(user.id))
        s.commit()
    print(f"compte {role} créé (id {user.id})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
