"""Backup criptat autentificat și restaurare exclusiv într-o bază locală izolată."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tarfile
import tempfile
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC=b"GCBAK1"
ROOT=Path(__file__).resolve().parents[2]
CONFIGS=("crm/compose.yaml","crm/Dockerfile","crm/requirements.txt","crm/.env.example")
LEGACY_CONFIGS=("crm/compose.yaml","crm/Dockerfile","crm/requirements.txt","config/default.conf")
CHUNK=1024*1024

def key():
    raw=base64.urlsafe_b64decode(os.environ["CRM_BACKUP_KEY"])
    if len(raw)!=32: raise ValueError("Cheia trebuie să conțină 32 octeți.")
    return raw

def binary(name):
    return str(Path(os.environ["PG_BIN"])/name) if os.environ.get("PG_BIN") else name

def pg_env(isolated=False):
    # Parametrii libpq moșteniți pot redirecționa restaurarea către alt server.
    env={k:v for k,v in os.environ.items() if not (isolated and k.startswith("PG"))}
    for k,v in (("PGHOST","DB_HOST"),("PGPORT","DB_PORT"),("PGDATABASE","DB_NAME"),
                ("PGUSER","DB_USER"),("PGPASSWORD","DB_PASSWORD")):
        if v in os.environ: env[k]=os.environ[v]
    return env

def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(CHUNK),b""): h.update(chunk)
    return h.hexdigest()

def encrypt(src,dst):
    nonce=secrets.token_bytes(12)
    enc=Cipher(algorithms.AES(key()),modes.GCM(nonce)).encryptor()
    with open(src,"rb") as inp, open(dst,"xb") as out:
        os.chmod(dst,0o600)
        out.write(MAGIC+nonce)
        for chunk in iter(lambda:inp.read(CHUNK),b""): out.write(enc.update(chunk))
        out.write(enc.finalize()); out.write(enc.tag)

def decrypt(src,dst):
    size=Path(src).stat().st_size
    if size<len(MAGIC)+12+16: raise ValueError("Arhivă invalidă.")
    with open(src,"rb") as inp:
        if inp.read(len(MAGIC))!=MAGIC: raise ValueError("Format invalid.")
        nonce=inp.read(12); inp.seek(-16,2); tag=inp.read(16); inp.seek(len(MAGIC)+12)
        dec=Cipher(algorithms.AES(key()),modes.GCM(nonce,tag)).decryptor()
        remaining=size-len(MAGIC)-12-16
        with open(dst,"xb") as out:
            os.chmod(dst,0o600)
            while remaining:
                chunk=inp.read(min(CHUNK,remaining))
                if not chunk: raise ValueError("Arhivă incompletă.")
                out.write(dec.update(chunk)); remaining-=len(chunk)
            out.write(dec.finalize())

def create(destination):
    destination=Path(destination).resolve()
    if destination.exists(): raise ValueError("Destinația există deja.")
    if not destination.parent.is_dir(): raise ValueError("Directorul de backup lipsește.")
    with tempfile.TemporaryDirectory(prefix="gc-backup-") as temp:
        t=Path(temp); dump=t/"database.dump"
        subprocess.run([binary("pg_dump"),"--format=custom","--no-owner","--no-acl","--file",str(dump)],
                       env=pg_env(),check=True)
        os.chmod(dump,0o600)
        manifest={"database.dump":digest(dump)}
        for name in CONFIGS: manifest[name]=digest(ROOT/name)
        (t/"manifest.json").write_text(json.dumps(manifest,sort_keys=True))
        archive=t/"archive.tar"
        with tarfile.open(archive,"w") as tar:
            tar.add(dump,arcname="database.dump")
            tar.add(t/"manifest.json",arcname="manifest.json")
            for name in CONFIGS: tar.add(ROOT/name,arcname=name)
        # Fișierul final este creat exclusiv, fără suprascriere.
        fd,partial=tempfile.mkstemp(prefix=".gc-backup-",dir=destination.parent)
        os.close(fd); os.unlink(partial)
        try:
            encrypt(archive,partial)
            os.link(partial,destination)
        finally:
            if os.path.exists(partial): os.unlink(partial)

def unpack(source,temp):
    t=Path(temp); archive=t/"archive.tar"
    decrypt(source,archive)
    with tarfile.open(archive,"r") as tar:
        members=tar.getmembers()
        names={m.name for m in members}
        configs=LEGACY_CONFIGS if "config/default.conf" in names else CONFIGS
        allowed={"database.dump","manifest.json",*configs}
        if {m.name for m in members}!=allowed or len(members)!=len(allowed) or any(not m.isfile() for m in members):
            raise ValueError("Conținut de arhivă nepermis.")
        for member in members:
            target=t/member.name; target.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(member) as inp, open(target,"xb") as out:
                os.chmod(target,0o600)
                for chunk in iter(lambda:inp.read(CHUNK),b""): out.write(chunk)
    manifest=json.loads((t/"manifest.json").read_text())
    if set(manifest)!={"database.dump",*configs}: raise ValueError("Manifest invalid.")
    if any(digest(t/name)!=value for name,value in manifest.items()): raise ValueError("Integritate invalidă.")
    return t

def restore(source,confirm,table=None):
    import re
    host=os.environ.get("DB_HOST","")
    name=os.environ.get("DB_NAME","")
    if not host.startswith("/") or not re.fullmatch(r"greencool_restore_[a-z0-9_]{1,45}",name) or confirm!=name:
        raise ValueError("Restaurarea necesită socket local și o bază greencool_restore_ confirmată.")
    env=pg_env(isolated=True)
    if not os.environ.get("DB_USER"): raise ValueError("DB_USER este obligatoriu.")
    check=subprocess.run([binary("psql"),"-X","-A","-t","--set","ON_ERROR_STOP=1",
                          "--dbname",name,"--command",
                          "SELECT count(*) FROM pg_catalog.pg_tables WHERE schemaname='public'"],
                         env=env,check=True,capture_output=True,text=True)
    if check.stdout.strip()!="0": raise ValueError("Baza țintă trebuie să fie goală.")
    with tempfile.TemporaryDirectory(prefix="gc-restore-") as temp:
        t=unpack(source,temp)
        command=[binary("pg_restore"),"--exit-on-error","--no-owner","--no-acl","--dbname",name]
        if table:
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}",table): raise ValueError("Tabel invalid.")
            command.extend(["--table",table])
        subprocess.run(command+[str(t/"database.dump")],env=env,check=True)

def prune(directory,days,confirm=None):
    import time
    root=Path(directory).resolve()
    if not root.is_dir() or days<1: raise ValueError("Director sau retenție invalidă.")
    files=sorted((p for p in root.glob("*.gcb") if p.is_file() and not p.is_symlink()),
                 key=lambda p:p.stat().st_mtime,reverse=True)
    candidates=[p for p in files[1:] if p.stat().st_mtime<time.time()-days*86400]
    if confirm is not None:
        if confirm!=str(root): raise ValueError("Confirmă calea absolută a directorului.")
        for p in candidates: p.unlink()
    return [p.name for p in candidates]

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("create").add_argument("file")
    sub.add_parser("verify").add_argument("file")
    r=sub.add_parser("restore"); r.add_argument("file"); r.add_argument("--confirm-database",required=True); r.add_argument("--table")
    p=sub.add_parser("prune"); p.add_argument("directory"); p.add_argument("--days",type=int,required=True)
    p.add_argument("--confirm-directory")
    args=parser.parse_args()
    if args.action=="create": create(args.file)
    elif args.action=="verify":
        with tempfile.TemporaryDirectory(prefix="gc-verify-") as temp: unpack(args.file,temp)
    elif args.action=="prune": print(json.dumps(prune(args.directory,args.days,args.confirm_directory)))
    else: restore(args.file,args.confirm_database,args.table)
    print("Operație finalizată.")

if __name__=="__main__": main()
