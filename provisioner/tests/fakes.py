"""In-memory stand-ins for the n8n, LiteLLM and Qdrant clients."""
import itertools

from lab.n8n import N8nError

_ids = itertools.count(1)


class FakeN8nServer:
    def __init__(self):
        self.owner = None  # (email, password)
        self.users = {}  # email -> {"id", "password", "isPending"}
        self.credentials = {}  # email -> {id: {"name", "type", "data"}}
        self.workflows = {}  # email -> {id: workflow}
        self.tokens = {}  # token -> email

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
        if self.s.owner == (email, password):
            self.email = email
            return
        user = self.s.users.get(email)
        if not user or user["isPending"] or user["password"] != password:
            raise N8nError("POST /rest/login -> 401")
        self.email = email

    def list_users(self):
        return [{"id": u["id"], "email": e, "isPending": u["isPending"]} for e, u in self.s.users.items()]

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
        self.s.credentials.pop(email, None)
        self.s.workflows.pop(email, None)

    def list_credentials(self):
        return [{"id": i, "name": c["name"]} for i, c in self.s.credentials.get(self.email, {}).items()]

    def create_credential(self, name, type_, data):
        cid = f"c{next(_ids)}"
        self.s.credentials.setdefault(self.email, {})[cid] = {"name": name, "type": type_, "data": data}
        return cid

    def delete_credential(self, cid):
        del self.s.credentials[self.email][cid]

    def list_workflows(self):
        return [{"id": i, "name": w["name"]} for i, w in self.s.workflows.get(self.email, {}).items()]

    def create_workflow(self, workflow):
        wid = f"w{next(_ids)}"
        self.s.workflows.setdefault(self.email, {})[wid] = workflow
        return wid

    def delete_workflow(self, wid):
        del self.s.workflows[self.email][wid]


class FakeLiteLLM:
    def __init__(self):
        self.keys = {}  # key -> alias

    def generate_key(self, alias):
        key = f"sk-{alias}-{next(_ids)}"
        self.keys[key] = alias
        return key

    def key_is_valid(self, key):
        return key in self.keys

    def delete_keys(self, keys):
        for key in keys:
            self.keys.pop(key, None)


class FakeQdrant:
    def __init__(self):
        self.deleted = []

    def delete_collection(self, name):
        self.deleted.append(name)
