"""In-memory stand-ins for the n8n, LiteLLM and vector database clients."""
import itertools

from lab.litellm import LiteLLMError
from lab.n8n import N8nError

_ids = itertools.count(1)


class FakeN8nServer:
    def __init__(self):
        self.owner = None  # (email, password)
        self.users = {}  # email -> {"id", "password", "isPending"}
        self.credentials = {}  # email -> {id: {"name", "type", "data"}}
        self.workflows = {}  # email -> {id: workflow}
        self.tokens = {}  # token -> email
        self.archived = {}  # email -> {id: workflow}
        self.fail_login = {}  # email -> HTTP status that login should fail with
        self.logins = {}  # email -> number of login calls
        self.deleted = []  # ("workflow" | "credential" | "user" | "table", id)
        self.tables = {}  # email -> {id: {"name", "columns"}}
        self.active = set()  # published workflow ids
        self.activations = []  # workflow ids, one entry per activate call

    def client(self):
        return FakeN8nClient(self)


class FakeN8nClient:
    def __init__(self, server):
        self.s = server
        self.email = None

    def needs_owner_setup(self):
        return self.s.owner is None

    def setup_owner(self, email, password):
        self.s.owner = (email, password)

    def login(self, email, password):
        self.s.logins[email] = self.s.logins.get(email, 0) + 1
        if email in self.s.fail_login:
            status = self.s.fail_login[email]
            raise N8nError(f"POST /rest/login -> {status}", status)
        if self.s.owner == (email, password):
            self.email = email
            return
        user = self.s.users.get(email)
        if not user or user["isPending"] or user["password"] != password:
            raise N8nError("POST /rest/login -> 401", 401)
        self.email = email

    def list_users(self):
        users = [{"id": u["id"], "email": e, "isPending": u["isPending"]} for e, u in self.s.users.items()]
        if self.s.owner:
            users.append({"id": "owner", "email": self.s.owner[0], "isPending": False})
        return users

    def invite(self, email):
        self.s.users[email] = {"id": f"u{next(_ids)}", "password": None, "isPending": True}
        token = f"t{next(_ids)}"
        self.s.tokens[token] = email
        return token

    def accept_invitation(self, token, first_name, last_name, password):
        email = self.s.tokens.pop(token)
        self.s.users[email].update(password=password, isPending=False)
        return self.s.users[email]["id"]

    def delete_user(self, user_id):
        email = next(e for e, u in self.s.users.items() if u["id"] == user_id)
        del self.s.users[email]
        self.s.deleted.append(("user", user_id))
        self.s.credentials.pop(email, None)
        self.s.workflows.pop(email, None)

    def list_credentials(self):
        return [{"id": i, "name": c["name"], "type": c["type"]} for i, c in self.s.credentials.get(self.email, {}).items()]

    def create_credential(self, name, type_, data):
        cid = f"c{next(_ids)}"
        self.s.credentials.setdefault(self.email, {})[cid] = {"name": name, "type": type_, "data": data}
        return cid

    def update_credential(self, cid, name, type_, data):
        self.s.credentials[self.email][cid] = {"name": name, "type": type_, "data": data}

    def delete_credential(self, cid):
        del self.s.credentials[self.email][cid]
        self.s.deleted.append(("credential", cid))

    def list_workflows(self, archived=False):
        source = self.s.archived if archived else self.s.workflows
        return [{"id": i, "name": w["name"]} for i, w in source.get(self.email, {}).items()]

    def create_workflow(self, workflow):
        wid = f"w{next(_ids)}"
        self.s.workflows.setdefault(self.email, {})[wid] = workflow
        return wid

    def delete_workflow(self, wid, archived=False):
        source = self.s.archived if archived else self.s.workflows
        del source[self.email][wid]
        self.s.deleted.append(("workflow", wid))

    def personal_project_id(self):
        return f"p-{self.email}"

    def list_data_tables(self, project_id):
        return [{"id": i, "name": t["name"]} for i, t in self.s.tables.get(self.email, {}).items()]

    def create_data_table(self, project_id, name, columns):
        tid = f"t{next(_ids)}"
        self.s.tables.setdefault(self.email, {})[tid] = {"name": name, "columns": columns}
        return tid

    def delete_data_table(self, project_id, table_id):
        del self.s.tables[self.email][table_id]
        self.s.deleted.append(("table", table_id))

    def get_workflow(self, wid):
        wf = self.s.workflows[self.email][wid]
        return {**wf, "id": wid, "versionId": f"v-{wid}", "active": wid in self.s.active}

    def activate_workflow(self, wid, version_id):
        assert version_id == f"v-{wid}"
        self.s.active.add(wid)
        self.s.activations.append(wid)


class FakeLiteLLM:
    def __init__(self):
        self.keys = {}  # key -> alias
        self.info_error = None  # HTTP status key_is_valid should fail with

    def generate_key(self, alias):
        if alias in self.keys.values():  # LiteLLM v1.108 requires unique key aliases (400)
            raise LiteLLMError(f"Key with alias '{alias}' already exists", 400)
        key = f"sk-{alias}-{next(_ids)}"
        self.keys[key] = alias
        return key

    def key_is_valid(self, key):
        if self.info_error:
            raise LiteLLMError(f"GET /key/info -> {self.info_error}", self.info_error)
        return key in self.keys

    def delete_keys(self, keys):
        for key in keys:
            self.keys.pop(key, None)

    def delete_key_alias(self, alias):
        for key in [k for k, a in self.keys.items() if a == alias]:
            del self.keys[key]


class FakeVectorDB:
    def __init__(self):
        self.deleted = []
        self.database_ensured = 0
        self.extension_ensured = 0
        self.accounts = []  # (schema, role, password)

    def ensure_database(self):
        self.database_ensured += 1

    def ensure_extension(self):
        self.extension_ensured += 1

    def ensure_account(self, schema, role, password):
        self.accounts.append((schema, role, password))

    def delete_collection(self, schema):
        self.deleted.append(schema)
