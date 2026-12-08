"""The fixed list of lab accounts and their persisted credentials (state/accounts.json)."""
import json
import os
import random
import re
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

ACCOUNT_NAMES = [f"student{i:02d}" for i in range(1, 9)] + ["tutor01", "tutor02"]
CHECK_ACCOUNT = "ragcheck"  # hidden account used only by check.sh --rag; not on handouts

ALL_ACCOUNTS = ACCOUNT_NAMES + [CHECK_ACCOUNT]

# Short, unambiguous words so passwords are easy to type from a printed card.
_WORDS = ["Alpe", "Berg", "Gipfel", "Hang", "Joch", "Kamm", "Moos", "Rinne", "Sattel", "Tal", "Wald", "Zirbe"]


def generate_password(rng: random.Random) -> str:
    return f"{rng.choice(_WORDS)}-{rng.randint(1000, 9999)}-{rng.choice(_WORDS).lower()}"


@dataclass
class Account:
    name: str
    email: str
    password: str
    n8n_user_id: str | None = None
    litellm_key: str | None = None
    pg_password: str | None = None

    @property
    def collection(self) -> str:
        return self.name

    @property
    def pg_role(self) -> str:
        """The account's own Postgres login role."""
        return f"vec_{self.name}"

    @property
    def schema(self) -> str:
        """The account's schema in the vectors database (owned by pg_role)."""
        return self.name

    @property
    def table(self) -> str:
        """The unqualified vector table name; search_path resolves it into the account's schema
        (created by n8n's PGVector node on first insert)."""
        return "chunks"

    @property
    def display_name(self) -> tuple[str, str]:
        match = re.fullmatch(r"([a-z]+)(\d+)", self.name)
        return (match[1].capitalize(), match[2]) if match else ("Rag", "Check")


class AccountStore:
    def __init__(self, data: dict, email_domain: str, rng: random.Random, path: Path | None = None):
        self._path = path
        self._accounts = {}
        for name in ALL_ACCOUNTS:
            stored = data.get(name)
            if stored:
                self._accounts[name] = Account(**stored)
            else:
                self._accounts[name] = Account(name, f"{name}@{email_domain}", generate_password(rng))

    @classmethod
    def load(cls, path: Path, email_domain: str, rng: random.Random | None = None) -> "AccountStore":
        path = Path(path)
        data = json.loads(path.read_text()) if path.exists() else {}
        store = cls(data, email_domain, rng or secrets.SystemRandom(), path)
        store.save()
        return store

    def get(self, name: str) -> Account:
        return self._accounts[name]

    def accounts(self) -> list[Account]:
        return [self._accounts[name] for name in ACCOUNT_NAMES]

    def provisioned(self) -> list[Account]:
        """Every account setup provisions: the student-facing ones plus the check account."""
        return self.accounts() + [self._accounts[CHECK_ACCOUNT]]

    def save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {name: asdict(acc) for name, acc in self._accounts.items()}
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)
