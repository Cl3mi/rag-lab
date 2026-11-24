"""Brings n8n, LiteLLM and Qdrant into the state the lab needs (spec §2.4)."""
from typing import Callable

from .accounts import Account, AccountStore
from .config import Settings
from .n8n import N8nError
from .templates import render

CRED_LAB_AI = "Lab AI"
CRED_VECTOR_DB = "Vector DB"


class Provisioner:
    def __init__(self, settings: Settings, store: AccountStore, n8n_factory: Callable, litellm, qdrant,
                 templates: list[tuple[str, str]], log: Callable[[str], None] = print):
        self.settings = settings
        self.store = store
        self.n8n_factory = n8n_factory
        self.litellm = litellm
        self.qdrant = qdrant
        self.templates = templates
        self.log = log

    # ---- public commands

    def setup(self) -> None:
        owner = self._owner_session()
        users = {user["email"]: user for user in owner.list_users()}
        for acc in self.store.accounts():
            self._ensure_user(owner, users.get(acc.email), acc)
            key_changed = self._ensure_key(acc)
            self.store.save()
            session = self._session(acc)
            if key_changed:
                self.log(f"{acc.name}: new LiteLLM key, resetting account content")
                self._wipe(session, acc)
            self._ensure_content(session, acc)
            self.log(f"{acc.name}: ok")

    def reset(self, names: list[str]) -> None:
        accounts = [self.store.get(name) for name in names]  # KeyError on unknown names before touching anything
        for acc in accounts:
            session = self._session(acc)
            self._wipe(session, acc)
            self._ensure_content(session, acc)
            self.log(f"{acc.name}: reset")

    def revoke_keys(self) -> None:
        keys = [acc.litellm_key for acc in self.store.accounts() if acc.litellm_key]
        self.litellm.delete_keys(keys)
        for acc in self.store.accounts():
            acc.litellm_key = None
        self.store.save()
        self.log(f"Revoked {len(keys)} keys")

    # ---- steps

    def _owner_session(self):
        session = self.n8n_factory()
        if session.needs_owner_setup():
            session.setup_owner(self.settings.owner_email, self.settings.owner_password)
            self.log("n8n owner account created")
        session.login(self.settings.owner_email, self.settings.owner_password)
        return session

    def _session(self, acc: Account):
        session = self.n8n_factory()
        session.login(acc.email, acc.password)
        return session

    def _ensure_user(self, owner, existing: dict | None, acc: Account) -> None:
        if existing and not existing["isPending"]:
            try:
                self._session(acc)
                acc.n8n_user_id = existing["id"]
                return
            except N8nError:
                self.log(f"!! {acc.name}: stored password does not work (state file lost?) - recreating user")
        if existing:
            owner.delete_user(existing["id"])
        token = owner.invite(acc.email)
        first, last = acc.display_name
        acc.n8n_user_id = owner.accept_invitation(token, first, last, acc.password)
        self.log(f"{acc.name}: user created")

    def _ensure_key(self, acc: Account) -> bool:
        if acc.litellm_key and self.litellm.key_is_valid(acc.litellm_key):
            return False
        acc.litellm_key = self.litellm.generate_key(acc.name)
        return True

    def _ensure_content(self, session, acc: Account) -> None:
        creds = {c["name"]: c["id"] for c in session.list_credentials()}
        if CRED_LAB_AI not in creds:
            creds[CRED_LAB_AI] = session.create_credential(
                CRED_LAB_AI, "openAiApi", {"apiKey": acc.litellm_key, "url": f"{self.settings.litellm_url}/v1"})
        if CRED_VECTOR_DB not in creds:
            creds[CRED_VECTOR_DB] = session.create_credential(
                CRED_VECTOR_DB, "qdrantApi", {"qdrantUrl": self.settings.qdrant_url, "apiKey": self.settings.qdrant_api_key})

        values = {
            "__LAB_AI_CRED_ID__": creds[CRED_LAB_AI],
            "__VECTOR_DB_CRED_ID__": creds[CRED_VECTOR_DB],
            "__COLLECTION__": acc.collection,
            "__ACCOUNT__": acc.name,
        }
        existing = {wf["name"] for wf in session.list_workflows()}
        for _, template in self.templates:
            workflow = render(template, values)
            if workflow["name"] not in existing:
                session.create_workflow(workflow)

    def _wipe(self, session, acc: Account) -> None:
        for wf in session.list_workflows():
            session.delete_workflow(wf["id"])
        for cred in session.list_credentials():
            session.delete_credential(cred["id"])
        self.qdrant.delete_collection(acc.collection)
