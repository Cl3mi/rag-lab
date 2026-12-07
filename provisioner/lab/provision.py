"""Brings n8n, LiteLLM and the vector database into the state the lab needs (spec §2.4)."""
import json
import secrets
from typing import Callable

from .accounts import Account, AccountStore
from .config import Settings
from .n8n import N8nError
from .templates import render

CRED_LAB_AI = "Lab AI"
CRED_VECTOR_DB = "Vector DB"
TABLE_RUNS = "Evaluation runs"
RUNS_COLUMNS = [{"name": "label", "type": "string"}, {"name": "run_at", "type": "date"},
                {"name": "hit_rate", "type": "number"}, {"name": "correctness", "type": "number"},
                {"name": "faithfulness", "type": "number"}, {"name": "context_noise", "type": "number"},
                {"name": "details", "type": "string"}]
WF_CHAT = "02 Chat"
PAGES = ("03 Chunk inspector", "05 Results")  # published, so their webhook URLs work


class ProvisionError(RuntimeError):
    pass


class Provisioner:
    def __init__(self, settings: Settings, store: AccountStore, n8n_factory: Callable, litellm, vectordb,
                 templates: list[tuple[str, str]], code: dict[str, str] | None = None,
                 golden_set: list[dict] | None = None, log: Callable[[str], None] = print):
        self.settings = settings
        self.store = store
        self.n8n_factory = n8n_factory
        self.litellm = litellm
        self.vectordb = vectordb
        self.templates = templates
        self.code = code or {}
        self.golden_set = golden_set or []
        self.log = log

    # ---- public commands

    def setup(self) -> None:
        """Idempotent and non-destructive: never wipes student work. One failing account does not stop the rest."""
        owner = self._owner_session()
        users = {user["email"]: user for user in owner.list_users()}
        failed = []
        self.vectordb.ensure_database()
        self.vectordb.ensure_extension()
        for acc in self.store.provisioned():
            try:
                session = self._ensure_user(owner, users.get(acc.email), acc)
                self._ensure_key(acc)
                self.store.save()  # a crash must never lose an issued key
                self._ensure_vector_account(acc)
                self._ensure_content(session, acc)
                self.store.save()
                self.log(f"{acc.name}: ok")
            except Exception as exc:
                self.log(f"!! {acc.name}: FAILED: {exc}")
                failed.append(acc.name)
        if failed:
            raise ProvisionError(f"setup failed for: {', '.join(failed)}")

    def reset(self, names: list[str]) -> None:
        accounts = [self.store.get(name) for name in names]  # KeyError on unknown names before touching anything
        self.vectordb.ensure_database()
        self.vectordb.ensure_extension()
        owner = None  # opened lazily, once per call
        for acc in accounts:
            try:
                session = self._session(acc)
            except N8nError as exc:
                if exc.status_code != 401:
                    raise
                # Password changed or user missing: reset is the documented way out, so recreate the user.
                owner = owner or self._owner_session()
                existing = next((u for u in owner.list_users() if u["email"] == acc.email), None)
                if existing:
                    owner.delete_user(existing["id"])
                self.log(f"!! {acc.name}: login failed - user recreated")
                session = self._create_user(owner, acc)
            self._ensure_key(acc)  # before wiping, so the new credential gets a valid key
            self.store.save()
            self._wipe(session, acc)
            self._ensure_vector_account(acc)  # the wipe drops the schema; recreate it before content needs it
            self._ensure_content(session, acc)
            self.log(f"{acc.name}: reset")

    def revoke_keys(self) -> None:
        keys = [acc.litellm_key for acc in self.store.provisioned() if acc.litellm_key]
        self.litellm.delete_keys(keys)
        for acc in self.store.provisioned():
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

    def _ensure_user(self, owner, existing: dict | None, acc: Account):
        """Returns a logged-in session for the account (one login per account per run)."""
        if existing and not existing["isPending"]:
            try:
                session = self._session(acc)
                acc.n8n_user_id = existing["id"]
                return session
            except N8nError as exc:
                if exc.status_code != 401:
                    raise
                if acc.n8n_user_id == existing["id"]:
                    self.log(f"!! {acc.name}: password was changed in n8n - skipped "
                             f"(use ./reset.sh {acc.name} or fix manually)")
                    raise ProvisionError("password was changed in n8n") from exc
                self.log(f"!! {acc.name}: stored password does not work (state file lost?) - recreating user")
        if existing:
            owner.delete_user(existing["id"])
        return self._create_user(owner, acc)

    def _create_user(self, owner, acc: Account):
        token = owner.invite(acc.email)
        first, last = acc.display_name
        acc.n8n_user_id = owner.accept_invitation(token, first, last, acc.password)
        self.store.save()
        self.log(f"{acc.name}: user created")
        return self._session(acc)

    def _ensure_key(self, acc: Account) -> None:
        if acc.litellm_key and self.litellm.key_is_valid(acc.litellm_key):
            return
        # Aliases must be unique in LiteLLM. A key still holding this alias is an orphan (state file lost,
        # or the stored key was blocked), so revoke it before issuing the replacement.
        self.litellm.delete_key_alias(acc.name)
        acc.litellm_key = self.litellm.generate_key(acc.name)

    def _ensure_vector_account(self, acc: Account) -> None:
        if not acc.pg_password:
            acc.pg_password = secrets.token_hex(16)
        self.vectordb.ensure_account(acc.schema, acc.pg_role, acc.pg_password)
        self.store.save()  # a crash must never lose an issued password

    def _ensure_content(self, session, acc: Account) -> None:
        existing_creds = session.list_credentials()
        creds = {c["name"]: c["id"] for c in existing_creds}
        for c in existing_creds:
            if c["name"] == CRED_VECTOR_DB and c.get("type") != "postgres":
                self.log(f"!! {acc.name}: Vector DB credential is still the old type; its workflows are stale. "
                         f"Run ./reset.sh {acc.name}")
        lab_ai = {"apiKey": acc.litellm_key, "url": f"{self.settings.litellm_url}/v1"}
        if CRED_LAB_AI in creds:
            # The stored key can't be read back from n8n, so always rewrite it (keeps the credential id).
            session.update_credential(creds[CRED_LAB_AI], CRED_LAB_AI, "openAiApi", lab_ai)
        else:
            creds[CRED_LAB_AI] = session.create_credential(CRED_LAB_AI, "openAiApi", lab_ai)
        s = self.settings
        vector_db = {"host": s.pg_host, "port": 5432, "database": s.vector_database, "user": acc.pg_role,
                     "password": acc.pg_password, "ssl": "disable", "allowUnauthorizedCerts": False, "maxConnections": 10}
        if CRED_VECTOR_DB in creds:
            session.update_credential(creds[CRED_VECTOR_DB], CRED_VECTOR_DB, "postgres", vector_db)
        else:
            creds[CRED_VECTOR_DB] = session.create_credential(CRED_VECTOR_DB, "postgres", vector_db)

        project = session.personal_project_id()
        tables = {t["name"]: t["id"] for t in session.list_data_tables(project)}
        table_id = tables.get(TABLE_RUNS) or session.create_data_table(project, TABLE_RUNS, RUNS_COLUMNS)

        values = {
            "__LAB_AI_CRED_ID__": creds[CRED_LAB_AI],
            "__VECTOR_DB_CRED_ID__": creds[CRED_VECTOR_DB],
            "__COLLECTION__": acc.collection,
            "__ACCOUNT__": acc.name,
            "__LITELLM_URL__": self.settings.litellm_url,
            "__TABLE__": acc.table,
            "__EMBED_MODEL__": self.settings.embed_models[0],
            "__CHAT_MODEL__": self.settings.chat_model,
            "__LOCAL_CHAT_MODEL__": self.settings.local_chat_model,
            "__DOCLING_URL__": self.settings.docling_url,
            "__RUNS_TABLE_ID__": table_id,
            "__GOLDEN_SET__": json.dumps(self.golden_set, ensure_ascii=False),
            **self.code,
        }
        existing = {wf["name"]: wf["id"] for wf in session.list_workflows()}
        for _, template in self.templates:  # filename order: 02 Chat is created before 04 Evaluate needs its id
            if WF_CHAT in existing:
                values["__CHAT_WORKFLOW_ID__"] = existing[WF_CHAT]
            workflow = render(template, values)
            if workflow["name"] not in existing:
                existing[workflow["name"]] = session.create_workflow(workflow)
        for name in PAGES:
            if name in existing:
                wf = session.get_workflow(existing[name])
                if not wf["active"]:
                    session.activate_workflow(wf["id"], wf["versionId"])

    def _wipe(self, session, acc: Account) -> None:
        for wf in session.list_workflows():
            session.delete_workflow(wf["id"])
        for wf in session.list_workflows(archived=True):
            session.delete_workflow(wf["id"], archived=True)
        for cred in session.list_credentials():
            session.delete_credential(cred["id"])
        project = session.personal_project_id()
        for table in session.list_data_tables(project):
            session.delete_data_table(project, table["id"])
        self.vectordb.delete_collection(acc.schema)
