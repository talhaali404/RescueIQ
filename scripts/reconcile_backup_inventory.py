"""Reconcile the encrypted backup inventory without trusting newly discovered files."""
from __future__ import annotations
import argparse,json,os,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.backup_crypto import _read_header
def now(): return datetime.now(timezone.utc).isoformat()
def reconcile(root):
    root=root.expanduser().resolve()
    if root.is_symlink() or not root.is_dir(): raise ValueError("Encrypted backup root must be a regular directory")
    inventory=root/"backup-inventory.json"
    if inventory.is_symlink() or not inventory.is_file(): raise FileNotFoundError("Existing inventory is required")
    lock=root/".inventory.lock"; fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
    try:
        data=json.loads(inventory.read_text(encoding="utf-8")); rows=data.get("backups")
        if not isinstance(rows,list): raise ValueError("Inventory records are malformed")
        by_id={}
        for row in rows:
            if not isinstance(row,dict): continue
            bid=row.get("backup_id")
            if not isinstance(bid,str): continue
            by_id.setdefault(bid,[]).append(row)
            location=row.get("storage_location")
            if isinstance(location,str):
                path=Path(location)
                if path.parent.resolve()==root and (path.is_symlink() or not path.is_file()):
                    row["completion_status"]="MISSING"
                    row["integrity_verification_status"]="MISSING"
                    row["retention_eligibility"]="NOT_ELIGIBLE"
        duplicates=[]
        for bid,records in by_id.items():
            if len(records)>1:
                duplicates.append(bid)
                for row in records:
                    row["completion_status"]="DUPLICATE_ID"
                    row["retention_eligibility"]="NOT_ELIGIBLE"
        discovered=[]
        for file in sorted(root.glob("*.ribk")):
            if file.stem in by_id: continue
            try:
                with file.open("rb") as stream: header=_read_header(stream)[0]
                row={"backup_id":file.stem,"database_ids":[],"database_count":None,"created_at_utc":header.get("created_at_utc"),"backup_format_version":None,"encryption_status":"AES-256-GCM","encryption_key_version_id":header.get("key_id"),"file_size_bytes":file.stat().st_size,"completion_status":"ENVELOPE_PRESENT","integrity_verification_status":"UNVERIFIED","storage_location":str(file),"retention_eligibility":"NOT_ELIGIBLE","recovery_status":"UNKNOWN","inventory_updated_at_utc":now()}
            except Exception:
                row={"backup_id":file.stem,"completion_status":"INCOMPLETE_OR_INVALID","integrity_verification_status":"FAILED_OR_UNKNOWN","storage_location":str(file),"retention_eligibility":"NOT_ELIGIBLE"}
            rows.append(row); discovered.append(file.name)
        data["reconciled_at_utc"]=now(); data["discovered_files"]=discovered; data["duplicate_backup_ids"]=duplicates
        tmp=inventory.with_name(inventory.name+"."+uuid.uuid4().hex+".partial")
        with tmp.open("x",encoding="utf-8") as stream:
            json.dump(data,stream,indent=2,sort_keys=True); stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
        os.replace(tmp,inventory)
        return {"discovered_unverified":discovered,"duplicate_ids":duplicates}
    finally: lock.unlink(missing_ok=True)
def main():
    parser=argparse.ArgumentParser(description="Reconcile RescueIQ encrypted backup inventory")
    parser.add_argument("--encrypted-dir",required=True); args=parser.parse_args()
    print(json.dumps(reconcile(Path(args.encrypted_dir)),indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
