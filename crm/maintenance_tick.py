"""Executabil periodic pentru solicitări de mentenanță. Nu confirmă programări."""
from app.service_assets import ServiceAssets
from app.store import PostgresStore

if __name__=="__main__":
    db=PostgresStore()
    db.initialize()
    print("Solicitări create:",len(ServiceAssets(db).generate_due("maintenance-scheduler")))
