"""
UI/backend/admin_cli.py  |  Manage MachineX administrator and technician accounts (run on the server)

The password is typed at a hidden prompt (getpass) and stored only as a scrypt
hash in the separate auth database. Nothing is printed, logged or written to Git.

    python3 UI/backend/admin_cli.py --auth-db <path to machinex-auth.db> set-password <username>
    python3 UI/backend/admin_cli.py --auth-db ... set-technician <username> --technician-id <id> --db <path to machinex.db>
    python3 UI/backend/admin_cli.py --auth-db ... list
    python3 UI/backend/admin_cli.py --auth-db ... revoke-sessions      (sign everybody out)
    python3 UI/backend/admin_cli.py --auth-db ... delete <username>
    python3 UI/backend/admin_cli.py --auth-db ... audit [--limit 50]

On Azure, run it as the service user so the file keeps its owner:
    sudo -u <service user> python3 <release>/UI/backend/admin_cli.py --auth-db <data directory>/machinex-auth.db set-password <username>
"""
import argparse
import getpass
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auth  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="MachineX administrator accounts")
    ap.add_argument("--auth-db", type=Path, required=True, help="path of the auth database (created if missing)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("set-password", help="create the administrator or reset its password (hidden prompt)")
    sp.add_argument("username")
    st = sub.add_parser("set-technician", help="create a technician's account or reset its password (hidden prompt); "
                                               "the account is bound to technician.technician_id")
    st.add_argument("username")
    st.add_argument("--technician-id", type=int, required=True)
    st.add_argument("--db", type=Path, required=True, help="the application database, to check the technician exists")
    sub.add_parser("list", help="list accounts (no hashes)")
    sd = sub.add_parser("delete", help="delete an administrator and its sessions")
    sd.add_argument("username")
    sub.add_parser("revoke-sessions", help="sign out every administrator")
    sa = sub.add_parser("audit", help="show the most recent audit entries")
    sa.add_argument("--limit", type=int, default=50)
    a = ap.parse_args(argv)
    auth.AUTH_DB = a.auth_db.resolve()

    if a.cmd == "set-password":
        if not sys.stdin.isatty():
            print("Refusing: run this in an interactive terminal so the password is typed at a hidden prompt.")
            return 2
        p1 = getpass.getpass(f"New password for {a.username} (at least {auth.MIN_PASSWORD} characters): ")
        p2 = getpass.getpass("Repeat the password: ")
        if p1 != p2:
            print("The two passwords differ; nothing changed.")
            return 1
        try:
            auth.set_password(a.username, p1)
        except (ValueError, Exception) as e:    # policy or a bad username (CHECK constraint)
            print(f"Not changed: {e}")
            return 1
        print(f"Password set for {a.username}. Every earlier session of this user is signed out.")
    elif a.cmd == "set-technician":
        try:
            conn = sqlite3.connect(f"{a.db.resolve().as_uri()}?mode=ro", uri=True)
            row = conn.execute("SELECT full_name, is_active FROM technician WHERE technician_id = ?", (a.technician_id,)).fetchone()
            conn.close()
        except sqlite3.Error as e:
            print(f"Cannot read the application database: {e}")
            return 1
        if row is None or not row[1]:
            print(f"No active technician with ID {a.technician_id}; nothing changed.")
            return 1
        if not sys.stdin.isatty():
            print("Refusing: run this in an interactive terminal so the password is typed at a hidden prompt.")
            return 2
        p1 = getpass.getpass(f"New password for {a.username} ({row[0]}, at least {auth.MIN_PASSWORD} characters): ")
        p2 = getpass.getpass("Repeat the password: ")
        if p1 != p2:
            print("The two passwords differ; nothing changed.")
            return 1
        try:
            auth.set_technician_account(a.username, p1, a.technician_id)
        except (ValueError, Exception) as e:
            print(f"Not changed: {e}")
            return 1
        print(f"Technician account {a.username} -> technician #{a.technician_id} ({row[0]}). Earlier sessions are signed out.")
    elif a.cmd == "list":
        for u in auth.list_users():
            tech = f"\ttechnician_id={u['technician_id']}" if u.get("technician_id") else ""
            print(f"{u['username']}\trole={u.get('role', 'admin')}{tech}\tactive={u['is_active']}\tcreated={u['created_ts']}\tupdated={u['updated_ts']}")
    elif a.cmd == "delete":
        print("deleted" if auth.delete_user(a.username) else "no such administrator")
    elif a.cmd == "revoke-sessions":
        print(f"{auth.revoke_all()} session(s) signed out")
    elif a.cmd == "audit":
        for r in reversed(auth.recent_audit(a.limit)):
            print(f"{r['ts']}  {r['actor']:<16} {r['action']:<22} {r['entity'] or '':<18} {r['entity_id'] or '':<8} {r['result']}  {r['detail'] or ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
