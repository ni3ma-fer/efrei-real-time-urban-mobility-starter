"""Installe la chaîne CI/CD locale en une commande (idempotent : peut être relancé).

    python ci/bootstrap.py

1. crée ci/.env à partir de ci/.env.example, avec des mots de passe générés ;
2. démarre SonarQube et sa base ;
3. configure SonarQube : mot de passe admin, projet, Quality Gate, webhook vers Jenkins,
   token d'analyse (écrit dans ci/.env) ;
4. construit et démarre Jenkins (qui lit le token au démarrage).

Aucun secret n'est affiché : ils restent dans ci/.env (ignoré par Git).
Bibliothèque standard uniquement.
"""
from __future__ import annotations

import base64
import json
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CI_DIR = Path(__file__).resolve().parent
ENV_FILE = CI_DIR / ".env"
ENV_EXAMPLE = CI_DIR / ".env.example"
COMPOSE = ["docker", "compose", "-f", str(CI_DIR / "docker-compose.yml"), "--env-file", str(ENV_FILE)]

SONAR_URL = "http://localhost:9000"
JENKINS_URL = "http://localhost:8080"
PROJECT_KEY = "urban-mobility"
PROJECT_NAME = "Real-Time Urban Mobility Intelligence"
GATE_NAME = "Urban Mobility"
TOKEN_NAME = "jenkins"
WEBHOOK_URL = "http://jenkins:8080/sonarqube-webhook/"

# Quality Gate bloquant du cahier des charges : couverture ≥ 80 %, duplication < 3 %,
# appliqué au code global et au nouveau code ; plus aucun bug ni vulnérabilité (note A).
GATE_CONDITIONS = [
    ("coverage", "LT", "80"),
    ("duplicated_lines_density", "GT", "3"),
    ("new_coverage", "LT", "80"),
    ("new_duplicated_lines_density", "GT", "3"),
    ("reliability_rating", "GT", "1"),
    ("security_rating", "GT", "1"),
]


def log(message: str) -> None:
    print(f"[bootstrap] {message}", flush=True)


# ------------------------------------------------------------------ fichier .env
def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def set_env(key: str, value: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"{key}="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def strong_password() -> str:
    # Règles SonarQube : ≥ 12 caractères avec majuscule, minuscule, chiffre et caractère spécial.
    return "Um1-" + secrets.token_urlsafe(24)


def ensure_env_file() -> dict[str, str]:
    if not ENV_FILE.exists():
        ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        log("ci/.env créé à partir de ci/.env.example")
    env = read_env()
    for key in ("JENKINS_ADMIN_PASSWORD", "SONAR_DB_PASSWORD", "SONAR_ADMIN_PASSWORD"):
        if not env.get(key):
            set_env(key, strong_password())
            log(f"{key} généré")
    return read_env()


# ------------------------------------------------------------------------ HTTP
def request(method: str, url: str, auth: tuple[str, str] | None = None,
            data: dict[str, str] | None = None) -> tuple[int, dict | str]:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method=method)
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode()
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read().decode(), exc.code
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        return 0, ""
    try:
        return status, json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return status, raw


class Sonar:
    def __init__(self, password: str) -> None:
        self.auth = ("admin", password)

    def call(self, method: str, path: str, **params: str) -> dict:
        query = "" if method == "POST" else ("?" + urllib.parse.urlencode(params) if params else "")
        status, payload = request(method, f"{SONAR_URL}{path}{query}", self.auth,
                                  params if method == "POST" else None)
        if status >= 400 or status == 0:
            raise RuntimeError(f"SonarQube {method} {path} → {status} {payload}")
        return payload if isinstance(payload, dict) else {}


def wait_for(url: str, ready, label: str, timeout_s: int = 420) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status, payload = request("GET", url)
        if ready(status, payload):
            log(f"{label} prêt")
            return
        time.sleep(5)
    sys.exit(f"{label} ne répond pas après {timeout_s} s : voir « docker compose -f ci/docker-compose.yml logs »")


def compose(*args: str) -> None:
    subprocess.run([*COMPOSE, *args], check=True)


# ------------------------------------------------------------------- SonarQube
def configure_admin(password: str) -> Sonar:
    status_ok, payload = request("GET", f"{SONAR_URL}/api/authentication/validate", ("admin", password))
    if status_ok == 200 and isinstance(payload, dict) and payload.get("valid"):
        return Sonar(password)
    status, _ = request("POST", f"{SONAR_URL}/api/users/change_password", ("admin", "admin"),
                        {"login": "admin", "previousPassword": "admin", "password": password})
    if status not in (200, 204):
        sys.exit("Impossible de définir le mot de passe admin SonarQube (ni admin/admin, ni SONAR_ADMIN_PASSWORD).")
    log("mot de passe admin SonarQube remplacé (valeur dans ci/.env)")
    return Sonar(password)


def configure_project(sonar: Sonar) -> None:
    found = sonar.call("GET", "/api/projects/search", projects=PROJECT_KEY).get("components", [])
    if not found:
        sonar.call("POST", "/api/projects/create", project=PROJECT_KEY, name=PROJECT_NAME, mainBranch="main")
        log(f"projet {PROJECT_KEY} créé")


def configure_quality_gate(sonar: Sonar) -> None:
    gates = sonar.call("GET", "/api/qualitygates/list").get("qualitygates", [])
    if not any(g["name"] == GATE_NAME for g in gates):
        sonar.call("POST", "/api/qualitygates/create", name=GATE_NAME)
    # Conditions recréées à chaque exécution : la définition ci-dessus fait foi.
    for condition in sonar.call("GET", "/api/qualitygates/show", name=GATE_NAME).get("conditions", []):
        sonar.call("POST", "/api/qualitygates/delete_condition", id=str(condition["id"]))
    for metric, op, error in GATE_CONDITIONS:
        sonar.call("POST", "/api/qualitygates/create_condition", gateName=GATE_NAME, metric=metric, op=op, error=error)
    sonar.call("POST", "/api/qualitygates/set_as_default", name=GATE_NAME)
    sonar.call("POST", "/api/qualitygates/select", gateName=GATE_NAME, projectKey=PROJECT_KEY)
    log(f"Quality Gate « {GATE_NAME} » : {len(GATE_CONDITIONS)} conditions, appliqué au projet")


def ci_network_cidr() -> str:
    out = subprocess.run(["docker", "network", "inspect", "urban-mobility-ci_default", "-f",
                          "{{range .IPAM.Config}}{{.Subnet}}{{end}}"],
                         check=True, capture_output=True, text=True).stdout.strip()
    if not out:
        sys.exit("Réseau Docker urban-mobility-ci_default introuvable")
    return out


def configure_webhook(sonar: Sonar) -> None:
    # SonarQube refuse par défaut les webhooks vers des adresses privées : on autorise
    # uniquement le réseau Docker de la CI, où se trouve Jenkins.
    cidr = ci_network_cidr()
    sonar.call("POST", "/api/settings/set", key="sonar.validateWebhooks.allowedAddresses", values=cidr)
    log(f"webhooks autorisés vers le réseau CI {cidr}")
    hooks = sonar.call("GET", "/api/webhooks/list").get("webhooks", [])
    if not any(h["url"] == WEBHOOK_URL for h in hooks):
        sonar.call("POST", "/api/webhooks/create", name="jenkins", url=WEBHOOK_URL)
        log("webhook SonarQube → Jenkins créé")


def configure_token(sonar: Sonar, env: dict[str, str]) -> None:
    current = env.get("SONAR_TOKEN", "")
    if current:
        status, payload = request("GET", f"{SONAR_URL}/api/authentication/validate", (current, ""))
        if status == 200 and isinstance(payload, dict) and payload.get("valid"):
            return
    tokens = sonar.call("GET", "/api/user_tokens/search").get("userTokens", [])
    if any(t["name"] == TOKEN_NAME for t in tokens):
        sonar.call("POST", "/api/user_tokens/revoke", name=TOKEN_NAME)
    token = sonar.call("POST", "/api/user_tokens/generate", name=TOKEN_NAME,
                       type="PROJECT_ANALYSIS_TOKEN", projectKey=PROJECT_KEY)["token"]
    set_env("SONAR_TOKEN", token)
    log("token d'analyse SonarQube généré et écrit dans ci/.env")


# ------------------------------------------------------------------------ main
def main() -> None:
    # Console Windows (cp1252) : forcer l'UTF-8 pour les messages accentués.
    sys.stdout.reconfigure(encoding="utf-8")
    env = ensure_env_file()
    compose("up", "-d", "sonar-db", "sonarqube")
    wait_for(f"{SONAR_URL}/api/system/status",
             lambda s, p: s == 200 and isinstance(p, dict) and p.get("status") == "UP", "SonarQube")
    sonar = configure_admin(env["SONAR_ADMIN_PASSWORD"])
    configure_project(sonar)
    configure_quality_gate(sonar)
    configure_webhook(sonar)
    configure_token(sonar, env)

    compose("up", "-d", "--build", "jenkins")  # recréé seulement si la config (token) change
    wait_for(f"{JENKINS_URL}/login", lambda s, p: s == 200, "Jenkins", timeout_s=300)
    log(f"Jenkins   : {JENKINS_URL}  (utilisateur {read_env().get('JENKINS_ADMIN_USER', 'admin')}, mot de passe dans ci/.env)")
    log(f"SonarQube : {SONAR_URL}  (admin, mot de passe dans ci/.env)")
    log("Reste à ajouter dans Jenkins le credential Docker Hub « dockerhub » : voir docs/ci-cd.md")


if __name__ == "__main__":
    main()
