"""Executabil periodic pentru alerte interne."""
from app.notifications import Notifications
from app.store import PostgresStore
if __name__=="__main__":
    db=PostgresStore(); db.initialize()
    print("Alerte noi:",Notifications(db).scan())
