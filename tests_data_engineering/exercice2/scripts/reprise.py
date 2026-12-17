import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROLE = """
SELECT 'rejets', count(*) FROM rejets.messages
UNION ALL SELECT 'doublons', count(*) FROM core.doublons
UNION ALL SELECT 'doublons_differents', count(*) FROM core.doublons WHERE NOT identique
UNION ALL SELECT 'evenements', count(*) FROM core.evenements
UNION ALL SELECT 'transactions', count(*) FROM core.v_transactions
UNION ALL SELECT 'net', coalesce(sum(montant_xof), 0) FROM core.v_net_encaisse
UNION ALL SELECT 'divergents', count(*) FROM core.v_montants_divergents
ORDER BY 1;
SELECT etat, count(*) FROM core.v_transactions GROUP BY etat ORDER BY etat;
SELECT canal, transactions, montant_xof FROM core.v_net_encaisse ORDER BY canal;
SELECT fenetre_debut AT TIME ZONE 'UTC', canal, nb_terminees, nb_echecs, taux_echec
FROM core.v_alertes ORDER BY fenetre_debut, canal;
"""


def run(args: list[str], env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    print("+", " ".join(args), flush=True)
    return subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        check=check,
        text=True,
    )


def psql(sql: str) -> str:
    resultat = subprocess.run(
        [
            "docker", "compose", "exec", "-T", "postgres",
            "psql", "-U", "data_engineer", "-d", "paiements_eservices",
            "-v", "ON_ERROR_STOP=1", "-t", "-A", "-F", "|",
            "-c", sql,
        ],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    return resultat.stdout.strip()


def etat_services() -> str:
    resultat = subprocess.run(
        ["docker", "compose", "ps", "--all", "--format", "{{.Service}} {{.State}}"],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    return resultat.stdout


def attendre(condition, delai: float, message: str) -> None:
    fin = time.time() + delai
    while time.time() < fin:
        if condition():
            return
        time.sleep(1)
    print(message, file=sys.stderr)
    print(etat_services(), file=sys.stderr)
    raise SystemExit(1)


def file_traitee() -> bool:
    try:
        reste = psql("SELECT count(*) FROM brut.messages WHERE traite_le IS NULL;")
        evenements = psql("SELECT count(*) FROM core.evenements;")
        etat = etat_services()
    except subprocess.CalledProcessError:
        return False
    simulateur = next((ligne for ligne in etat.splitlines() if ligne.startswith("simulateur ")), "")
    return reste == "0" and simulateur != "" and "running" not in simulateur and evenements != "0"


def charger(debit: str | None) -> None:
    env = os.environ.copy()
    if debit is not None:
        env["DEBIT"] = debit
    run(["docker", "compose", "down", "-v"], check=False)
    run(["docker", "compose", "up", "--build", "-d"], env=env)
    attendre(file_traitee, 420, "le chargement n'a pas abouti")


def milieu_de_flux() -> bool:
    try:
        traites = int(psql("SELECT count(*) FROM brut.messages WHERE traite_le IS NOT NULL;"))
        etat = etat_services()
    except (subprocess.CalledProcessError, ValueError):
        return False
    simulateur = next((ligne for ligne in etat.splitlines() if ligne.startswith("simulateur ")), "")
    return traites >= 8000 and "running" in simulateur


def tuer_et_reprendre() -> None:
    attendre(milieu_de_flux, 180, "pas de fenêtre pour tuer le traitement pendant le flux")
    avant = int(psql("SELECT count(*) FROM core.evenements;"))
    run(["docker", "compose", "kill", "-s", "KILL", "traitement"])
    time.sleep(2)
    print(f"evenements au moment du kill : {avant}", flush=True)
    run(["docker", "compose", "start", "traitement"])
    attendre(file_traitee, 420, "la reprise n'a pas fini le fichier")


def instantane() -> str:
    return psql(CONTROLE)


def main() -> None:
    print("=== passage sans incident ===", flush=True)
    charger(None)
    reference = instantane()
    print(reference, flush=True)

    print("=== passage avec SIGKILL ===", flush=True)
    env = os.environ.copy()
    env["DEBIT"] = "1500"
    run(["docker", "compose", "down", "-v"], check=False)
    run(["docker", "compose", "up", "--build", "-d"], env=env)
    tuer_et_reprendre()
    obtenu = instantane()
    print(obtenu, flush=True)

    if obtenu != reference:
        print("ECART entre le passage sain et la reprise", file=sys.stderr)
        raise SystemExit(1)
    print("OK : chiffres identiques après SIGKILL", flush=True)


if __name__ == "__main__":
    main()
