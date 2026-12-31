"""Encrypted backup inventory and conservative recovery retention."""
from __future__ import annotations
import argparse,json,os,tempfile,uuid
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from scripts.backup_crypto import _read_header,_read_key,decrypt_backup
from scripts.verify_backups import verify_backup
def now(): return datetime.now(timezone.utc).isoformat()
def _header(p):
    if p.is_symlink() or not p.is_file() or p.stat().st_size<28: raise ValueError("Unsafe/truncated encrypted file")
    with p.open("rb") as f: return _read_header(f)[0]
@contextmanager
def _audit_file_lock(path):
    """Use an OS-released advisory lock so a crashed writer cannot strand audit logging."""
    fd=os.open(path,os.O_RDWR|os.O_CREAT,0o600)
    with os.fdopen(fd,"r+b") as stream:
        if os.name=="nt":
            import msvcrt
            stream.seek(0,os.SEEK_END)
            if stream.tell()==0:
                stream.write(b"\\0"); stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(),msvcrt.LK_LOCK,1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(),fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(),fcntl.LOCK_UN)

def append_recovery_audit(event,state_root=None):
    root=state_root or Path(os.environ.get("RESCUEIQ_BACKUP_STATE_DIR",str(Path.home()/"RescueIQBackups"/".rescueiq-state")))
    root.mkdir(parents=True,exist_ok=True); path=root/"recovery-audit.jsonl"; lock=root/"recovery-audit.lock"
    safe={k:v for k,v in event.items() if k.lower() not in {"password","credential","secret","key","key_bytes","database_url"}}
    with _audit_file_lock(lock):
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
        with os.fdopen(fd,"a",encoding="utf-8") as f: f.write(json.dumps(safe,sort_keys=True,separators=(",",":"))+"\\n"); f.flush(); os.fsync(f.fileno())
def register_backup(encrypted,plain,integrity_status="UNVERIFIED"):
    if integrity_status!="AUTHENTICATED": raise ValueError("Only authenticated backup may be registered complete")
    h=_header(encrypted); m=json.loads((plain/"manifest.json").read_text(encoding="utf-8")); entries=m.get("files",[])
    record={"backup_id":plain.name,"database_ids":sorted({str(x.get("database_id","unknown")) for x in entries}),"database_count":len(entries),"created_at_utc":h["created_at_utc"],"backup_format_version":m.get("format_version"),"encryption_status":"AES-256-GCM","encryption_key_version_id":h["key_id"],"file_size_bytes":encrypted.stat().st_size,"completion_status":"COMPLETE","integrity_verification_status":"AUTHENTICATED","storage_location":str(encrypted.absolute()),"retention_eligibility":"REVIEWABLE","recovery_status":"NOT_RESTORED","inventory_updated_at_utc":now()}
    path=encrypted.parent/"backup-inventory.json"; lock=encrypted.parent/".inventory.lock"; fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
    try:
        data=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"format":"RescueIQ backup inventory","version":1,"backups":[]}
        rows=data.get("backups")
        if not isinstance(rows,list): raise ValueError("Inventory malformed")
        for old in rows:
            if isinstance(old,dict) and old.get("backup_id")==record["backup_id"]:
                if old.get("storage_location")==record["storage_location"]: return old
                raise FileExistsError("Duplicate backup identifier")
        data["backups"]=rows+[record]; tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".partial")
        with tmp.open("x",encoding="utf-8") as f: json.dump(data,f,indent=2,sort_keys=True); f.write("\n"); f.flush(); os.fsync(f.fileno())
        if path.exists(): os.replace(tmp,path)
        else: os.link(tmp,path); tmp.unlink()
        return record
    finally: lock.unlink(missing_ok=True)
def rebuild_inventory(root):
    root=root.expanduser().resolve(); path=root/"backup-inventory.json"
    if path.exists(): raise FileExistsError("Inventory exists; review/archive it before rebuilding")
    rows=[]
    for p in sorted(root.glob("*.ribk")):
        try:
            h=_header(p); rows.append({"backup_id":p.stem,"database_ids":[],"database_count":None,"created_at_utc":h.get("created_at_utc"),"backup_format_version":None,"encryption_status":"AES-256-GCM","encryption_key_version_id":h.get("key_id"),"file_size_bytes":p.stat().st_size,"completion_status":"ENVELOPE_PRESENT","integrity_verification_status":"UNVERIFIED","storage_location":str(p),"retention_eligibility":"NOT_ELIGIBLE","recovery_status":"UNKNOWN","inventory_updated_at_utc":now()})
        except Exception: rows.append({"backup_id":p.stem,"completion_status":"INCOMPLETE_OR_INVALID","integrity_verification_status":"FAILED_OR_UNKNOWN","storage_location":str(p),"retention_eligibility":"NOT_ELIGIBLE"})
    tmp=path.with_suffix(".partial")
    with tmp.open("x",encoding="utf-8") as f: json.dump({"format":"RescueIQ backup inventory","version":1,"reconciled_at_utc":now(),"backups":rows},f,indent=2,sort_keys=True); f.write("\n")
    os.link(tmp,path); tmp.unlink(); return rows
def apply_retention(root,key_file,daily_keep=7,weekly_keep=4,monthly_keep=3,max_age_days=180,max_storage_bytes=0,job_lock_held=False):
    if min(daily_keep,weekly_keep,monthly_keep,max_age_days)<1: raise ValueError("Retention values must be positive")
    root=root.expanduser().resolve(); path=root/"backup-inventory.json"
    if not path.is_file() or path.is_symlink(): raise FileNotFoundError("Trusted inventory required")
    key=_read_key(key_file); lock=root/".retention.lock"; fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
    deleted=[]; skipped=[]
    try:
        data=json.loads(path.read_text(encoding="utf-8")); rows=data.get("backups")
        if not isinstance(rows,list): raise ValueError("Inventory malformed")
        good=[r for r in rows if isinstance(r,dict) and r.get("completion_status")=="COMPLETE" and r.get("integrity_verification_status")=="AUTHENTICATED" and r.get("encryption_status")=="AES-256-GCM"]
        good.sort(key=lambda r:r.get("created_at_utc",""),reverse=True)
        if not good: return {"deleted":[],"skipped":["No authenticated known-good backup"]}
        protected=good[0].get("backup_id"); current=datetime.now(timezone.utc); daily=[]; weekly=[]; monthly=[]
        for r in good:
            try: age=(current-datetime.fromisoformat(r["created_at_utc"].replace("Z","+00:00")).astimezone(timezone.utc)).total_seconds()/86400
            except Exception: skipped.append(f"{r.get('backup_id')}: invalid timestamp"); continue
            (daily if age<=7 else weekly if age<=35 else monthly).append(r)
        keep={r.get("backup_id") for r in daily[:daily_keep]}|{r.get("backup_id") for r in weekly[:weekly_keep]}|{r.get("backup_id") for r in monthly[:monthly_keep]}|{protected}
        total=sum(int(r.get("file_size_bytes",0)) for r in good)
        for r in good:
            bid=r.get("backup_id"); loc=Path(str(r.get("storage_location","")))
            if bid==protected: continue
            if loc.parent.resolve()!=root or loc.is_symlink() or not loc.is_file(): skipped.append(f"{bid}: unsafe/missing location"); continue
            if ((root/".backup-job.lock").exists() and not job_lock_held) or (root/(loc.name+".use")).exists(): skipped.append(f"{bid}: active/in use"); continue
            try:
                stamp=datetime.fromisoformat(r["created_at_utc"].replace("Z","+00:00")); age=(current-stamp.astimezone(timezone.utc)).total_seconds()/86400
                over_age=age>max_age_days
                over_storage=bool(max_storage_bytes and total>max_storage_bytes)
                if bid in keep and not over_age and not over_storage: continue
                if not over_age and not over_storage: continue
                with tempfile.TemporaryDirectory(prefix=".rescueiq-retention-",dir=root) as tmp:
                    verify_dir=Path(tmp)/"verified"; decrypt_backup(loc,verify_dir,key); verify_backup(verify_dir)
                size=loc.stat().st_size; loc.unlink(); total-=size; deleted.append(bid)
            except Exception as exc: skipped.append(f"{bid}: verification/cleanup failed ({type(exc).__name__})")
        data["backups"]=[r for r in rows if not isinstance(r,dict) or r.get("backup_id") not in set(deleted)]
        data["retention_last_run_utc"]=now(); data["retention_deleted_ids"]=deleted; tmp=path.with_suffix(".partial")
        with tmp.open("x",encoding="utf-8") as f: json.dump(data,f,indent=2,sort_keys=True); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path); return {"deleted":deleted,"skipped":skipped}
    finally: lock.unlink(missing_ok=True)
def main():
    p=argparse.ArgumentParser(); p.add_argument("action",choices=("rebuild","retention")); p.add_argument("--encrypted-dir",required=True); p.add_argument("--key-file"); p.add_argument("--daily-keep",type=int,default=7); p.add_argument("--weekly-keep",type=int,default=4); p.add_argument("--monthly-keep",type=int,default=3); p.add_argument("--max-age-days",type=int,default=180); p.add_argument("--max-storage-bytes",type=int,default=0); a=p.parse_args()
    if a.action=="rebuild": result=rebuild_inventory(Path(a.encrypted_dir))
    else:
        if not a.key_file: raise ValueError("Retention requires --key-file")
        result=apply_retention(Path(a.encrypted_dir),Path(a.key_file),a.daily_keep,a.weekly_keep,a.monthly_keep,a.max_age_days,a.max_storage_bytes)
    print(json.dumps(result,indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
