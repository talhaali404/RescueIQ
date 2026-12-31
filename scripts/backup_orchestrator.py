"""Serialized, retryable encrypted RescueIQ backup job entry point."""
from __future__ import annotations
import argparse,json,os,shutil,socket,sys,tempfile,time,uuid,signal
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.backup_databases import create_backup
from scripts.backup_crypto import _read_key,encrypt_backup,decrypt_backup
from scripts.verify_backups import verify_backup
from scripts.backup_inventory import register_backup,append_recovery_audit,apply_retention
def utc(): return datetime.now(timezone.utc).isoformat()
def acquire(path,job):
    path.parent.mkdir(parents=True,exist_ok=True); payload={"job_id":job,"pid":os.getpid(),"host":socket.gethostname(),"started_at_utc":utc()}
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL
    if hasattr(os,"O_NOFOLLOW"): flags|=os.O_NOFOLLOW
    fd=os.open(path,flags,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(payload,f); f.write("\n"); f.flush(); os.fsync(f.fileno())
def run_job(backup_root,encrypted_root,key_file,attempts=3,retry_delay=60,state_root=None):
    if not 1<=attempts<=5 or not 1<=retry_delay<=3600: raise ValueError("Retry policy outside supported bounds")
    backup_root=backup_root.expanduser().absolute(); encrypted_root=encrypted_root.expanduser().absolute()
    if backup_root==encrypted_root: raise ValueError("Plaintext and encrypted roots must differ")
    if key_file.is_symlink() or not key_file.is_file(): raise FileNotFoundError("Protected encryption key unavailable")
    backup_root.mkdir(parents=True,exist_ok=True); encrypted_root.mkdir(parents=True,exist_ok=True)
    state=Path(state_root or os.environ.get("RESCUEIQ_BACKUP_STATE_DIR",str(backup_root/".rescueiq-state"))).expanduser().absolute()
    lock=encrypted_root/".backup-job.lock"; job=str(uuid.uuid4()); key=_read_key(key_file); acquire(lock,job); started=utc(); last=None
    try:
        for attempt in range(1,attempts+1):
            try:
                plain=create_backup(backup_root); names=verify_backup(plain)
                if not names: raise RuntimeError("Backup verifier returned no database files")
                encrypted=encrypted_root/(plain.name+".ribk"); encrypt_backup(plain,encrypted,key)
                temp=Path(tempfile.mkdtemp(prefix=".rescueiq-auth-check-",dir=encrypted_root))
                try:
                    restored=temp/"verified"; decrypt_backup(encrypted,restored,key)
                    if set(verify_backup(restored))!=set(names): raise RuntimeError("Authenticated backup coverage mismatch")
                finally: shutil.rmtree(temp,ignore_errors=True)
                register_backup(encrypted,plain,"AUTHENTICATED")
                retention=apply_retention(encrypted_root,key_file,int(os.environ.get("RESCUEIQ_RETENTION_DAILY_KEEP","7")),int(os.environ.get("RESCUEIQ_RETENTION_WEEKLY_KEEP","4")),int(os.environ.get("RESCUEIQ_RETENTION_MONTHLY_KEEP","3")),int(os.environ.get("RESCUEIQ_RETENTION_MAX_AGE_DAYS","180")),int(os.environ.get("RESCUEIQ_RETENTION_MAX_STORAGE_BYTES","0")),True)
                append_recovery_audit({"event":"backup_job_completed","operation_id":job,"backup_id":plain.name,"started_at_utc":started,"completed_at_utc":utc(),"outcome":"SUCCESS","integrity_verification":"AUTHENTICATED","decryption_outcome":"SUCCESS","restoration_outcome":"NOT_PERFORMED","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "service-account","encrypted_file":encrypted.name,"retention_deleted_ids":retention.get("deleted",[]),"retention_skipped":retention.get("skipped",[])},state)
                return encrypted
            except Exception as exc:
                last=f"{type(exc).__name__}: {exc}"
                append_recovery_audit({"event":"backup_job_attempt_failed","operation_id":job,"attempt":attempt,"failed_at_utc":utc(),"outcome":"FAILED","failure_reason":last[:500],"operator":os.environ.get("USERNAME") or os.environ.get("USER") or "service-account"},state)
                if attempt<attempts: time.sleep(retry_delay)
        raise RuntimeError(f"Backup job failed after {attempts} attempts: {last}")
    finally: lock.unlink(missing_ok=True)
def _graceful_stop(signum,frame):
    raise SystemExit(f"Backup interrupted by signal {signum}; partial artifacts remain unregistered for review")
def main():
    signal.signal(signal.SIGINT,_graceful_stop)
    if hasattr(signal,"SIGTERM"): signal.signal(signal.SIGTERM,_graceful_stop)
    p=argparse.ArgumentParser(description="Create and authenticate one encrypted RescueIQ backup")
    p.add_argument("--backup-dir",default=os.environ.get("RESCUEIQ_BACKUP_DIR",str(Path.home()/"RescueIQBackups")))
    p.add_argument("--encrypted-dir",default=os.environ.get("RESCUEIQ_ENCRYPTED_BACKUP_DIR",str(Path.home()/"RescueIQEncryptedBackups")))
    p.add_argument("--key-file",default=os.environ.get("RESCUEIQ_BACKUP_KEY_FILE"))
    p.add_argument("--attempts",type=int,default=int(os.environ.get("RESCUEIQ_BACKUP_RETRIES","3")))
    p.add_argument("--retry-delay",type=int,default=int(os.environ.get("RESCUEIQ_BACKUP_RETRY_DELAY_SECONDS","60")))
    p.add_argument("--state-dir",default=os.environ.get("RESCUEIQ_BACKUP_STATE_DIR"))
    a=p.parse_args()
    if not a.key_file: raise ValueError("Set RESCUEIQ_BACKUP_KEY_FILE or --key-file")
    out=run_job(Path(a.backup_dir),Path(a.encrypted_dir),Path(a.key_file),a.attempts,a.retry_delay,Path(a.state_dir) if a.state_dir else None)
    print(f"Authenticated encrypted backup published: {out}"); return 0
if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as exc: print(f"Backup job failed: {type(exc).__name__}: {exc}",file=sys.stderr); raise SystemExit(2)
