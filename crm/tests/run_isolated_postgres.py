"""Teste PostgreSQL izolate. PG_BIN indică directorul bin al unei instalări locale."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    binaries = Path(os.environ["PG_BIN"])
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="gc-pg-", dir="/private/tmp" if sys.platform == "darwin" else None) as temp:
        data = str(Path(temp) / "data")
        subprocess.run([str(binaries / "initdb"), "-D", data, "-A", "trust", "-U", "postgres",
                        "--encoding=UTF8", "--no-locale"], check=True, stdout=subprocess.DEVNULL)
        ctl = [str(binaries / "pg_ctl"), "-D", data]
        subprocess.run(ctl + ["-l", str(Path(temp) / "server.log"), "-o", f"-h '' -k {temp}", "-w", "start"],
                       check=True, stdout=subprocess.DEVNULL)
        try:
            env = dict(os.environ, DB_HOST=temp, DB_PORT="5432", DB_NAME="postgres", DB_USER="postgres",
                       DB_PASSWORD="", PYTHONPATH=str(root / "crm"), PYTHONDONTWRITEBYTECODE="1")
            for script in ("postgres_integration.py", "identity_postgres.py", "operations_postgres.py", "scheduling_postgres.py", "inventory_postgres.py", "documents_postgres.py", "fieldwork_postgres.py", "partners_postgres.py", "resources_postgres.py", "service_assets_postgres.py", "saga_postgres.py", "mobile_postgres.py", "planning_postgres.py", "security_postgres.py", "reports_postgres.py"):
                subprocess.run([sys.executable, str(root / "crm/tests" / script)], env=env, check=True)
        finally:
            subprocess.run(ctl + ["-m", "fast", "-w", "stop"], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
