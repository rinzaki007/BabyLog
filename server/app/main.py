import asyncio, hashlib, io, json, os, re, secrets, shutil, sqlite3, time, uuid, tempfile, zipfile, threading
from collections import defaultdict, deque
from pathlib import Path
from typing import Any
import jwt
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, Request, Response
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pwdlib import PasswordHash
from pydantic import BaseModel, Field

DATA_DIR=Path(os.getenv("BABYLOG_DATA_DIR","/data")); DB_PATH=DATA_DIR/"babylog.db"; PHOTO_DIR=DATA_DIR/"photos"; AVATAR_DIR=DATA_DIR/"avatars"
JWT_SECRET=os.getenv("BABYLOG_JWT_SECRET",""); JWT_ISSUER="babylog-sync"
TOKEN_TTL=int(os.getenv("BABYLOG_TOKEN_TTL_SECONDS","2592000")); MAX_PHOTO_BYTES=int(os.getenv("BABYLOG_MAX_PHOTO_BYTES",str(20*1024*1024)))
password_hash=PasswordHash.recommended(); bearer=HTTPBearer(auto_error=False)
app=FastAPI(title="BabyLog Sync Server",docs_url=None,redoc_url=None,openapi_url=None)
app.mount("/static",StaticFiles(directory=Path(__file__).parent/"static"),name="static")

UPDATE_DIR=DATA_DIR/"updates"
UPDATE_META=UPDATE_DIR/"latest.json"
UPDATE_STATUS=UPDATE_DIR/"status.json"
UPDATE_RELEASE_API="https://api.github.com/repos/rinzaki007/BabyLog/releases/latest"
UPDATE_RELEASE_FEED="https://github.com/rinzaki007/BabyLog/releases.atom"
UPDATE_MAX_BYTES=250*1024*1024
_update_task=None


class GitHubRateLimitError(RuntimeError):
    def __init__(self, message, retry_at):
        super().__init__(message)
        self.retry_at=int(retry_at)


class UpdateDeferredError(RuntimeError):
    def __init__(self, message, retry_at):
        super().__init__(message)
        self.retry_at=int(retry_at)


def _read_json(path:Path, default:dict):
    try: return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError): return default


def _write_json_atomic(path:Path, payload:dict):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+".tmp")
    temp.write_text(json.dumps(payload,ensure_ascii=False,indent=2),"utf-8")
    os.replace(temp,path)


def _rate_limit_retry_at(error, attempt=0):
    import email.utils
    headers=getattr(error,"headers",None) or {}
    now=int(time.time())
    retry_after=headers.get("Retry-After") or headers.get("retry-after")
    if retry_after:
        try:
            return max(now+30,now+int(float(retry_after)))
        except (TypeError,ValueError):
            try:
                parsed=email.utils.parsedate_to_datetime(retry_after)
                return max(now+30,int(parsed.timestamp()))
            except (TypeError,ValueError,OverflowError):
                pass
    remaining=str(headers.get("X-RateLimit-Remaining") or headers.get("x-ratelimit-remaining") or "")
    reset=headers.get("X-RateLimit-Reset") or headers.get("x-ratelimit-reset")
    if remaining=="0" and reset:
        try:
            return max(now+30,int(float(reset))+5)
        except (TypeError,ValueError):
            pass
    # GitHub secondary limits may not expose a reset time. Its guidance is
    # to wait at least one minute, then exponentially increase the delay.
    return now+min(3600,60*(2**min(max(0,int(attempt)),6)))


def _read_update_url_retry(request, timeout, max_bytes, rate_limit_attempt=0):
    import urllib.error
    import urllib.request
    last_error=None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request,timeout=timeout) as response:
                payload=response.read(max_bytes+1)
            if len(payload)>max_bytes:
                raise ValueError("GitHub 更新响应超过大小限制")
            return payload
        except urllib.error.HTTPError as error:
            if error.code in (403,429):
                detail=""
                try: detail=error.read(2048).decode("utf-8","replace")
                except Exception: pass
                message=str(error)
                remaining=str(error.headers.get("X-RateLimit-Remaining") or error.headers.get("x-ratelimit-remaining") or "") if error.headers else ""
                if "rate limit" in detail.lower() or "rate limit" in message.lower() or remaining=="0" or error.code==429:
                    raise GitHubRateLimitError(
                        f"GitHub HTTP {error.code} 限流：{detail[:240] or message}",
                        _rate_limit_retry_at(error,rate_limit_attempt+attempt)
                    ) from error
            last_error=error
            if attempt<2:
                time.sleep((2,5)[attempt])
        except Exception as error:
            last_error=error
            if attempt<2:
                time.sleep((2,5)[attempt])
    raise RuntimeError(f"GitHub 更新信息连续请求失败（已重试 3 次）：{last_error}") from last_error


def _download_update_asset_retry(request, temp, expected_size, expected_digest, rate_limit_attempt=0):
    import urllib.error
    import urllib.request
    last_error=None
    for attempt in range(3):
        digest=hashlib.sha256()
        total=0
        try:
            if temp.exists():
                temp.unlink()
            with urllib.request.urlopen(request,timeout=60) as response, temp.open("wb") as output:
                while True:
                    chunk=response.read(1024*1024)
                    if not chunk:
                        break
                    total+=len(chunk)
                    if total>UPDATE_MAX_BYTES:
                        raise ValueError("APK 超过 250 MB 安全限制")
                    digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            if expected_size and total!=expected_size:
                raise ValueError(f"APK 下载大小校验失败（收到 {total} / 预期 {expected_size} 字节）")
            if total<=0:
                raise ValueError("下载到的 APK 为空")
            actual_digest=digest.hexdigest()
            if expected_digest and actual_digest.lower()!=expected_digest.lower():
                raise ValueError("APK SHA-256 与 GitHub 提供的摘要不一致")
            return total,actual_digest
        except urllib.error.HTTPError as error:
            try:
                if temp.exists(): temp.unlink()
            except OSError: pass
            if error.code in (403,429):
                raise GitHubRateLimitError(
                    f"GitHub APK 下载受到 HTTP {error.code} 限制",
                    _rate_limit_retry_at(error,rate_limit_attempt+attempt)
                ) from error
            last_error=error
            if attempt<2: time.sleep((2,5)[attempt])
        except Exception as error:
            last_error=error
            try:
                if temp.exists(): temp.unlink()
            except OSError:
                pass
            if attempt<2:
                time.sleep((2,5)[attempt])
    raise RuntimeError(f"GitHub APK 下载连续失败（已重试 3 次）：{last_error}") from last_error


def _release_from_atom(rate_limit_attempt=0):
    import html
    import urllib.request
    import xml.etree.ElementTree as ET
    request=urllib.request.Request(UPDATE_RELEASE_FEED,headers={
        "Accept":"application/atom+xml","User-Agent":"BabyLog-NAS-Updater"
    })
    payload=_read_update_url_retry(request,timeout=25,max_bytes=2*1024*1024,rate_limit_attempt=rate_limit_attempt)
    root=ET.fromstring(payload)
    ns={"atom":"http://www.w3.org/2005/Atom"}
    entry=root.find("atom:entry",ns)
    if entry is None:
        raise ValueError("GitHub Releases Feed 中没有正式版本")
    title=(entry.findtext("atom:title",default="",namespaces=ns) or "").strip()
    link=entry.find("atom:link",ns)
    href=link.attrib.get("href","") if link is not None else ""
    match=re.search(r"/releases/tag/([^/?#]+)",href)
    tag=match.group(1) if match else ""
    if not re.fullmatch(r"v?[0-9A-Za-z][0-9A-Za-z._+-]{0,63}",tag):
        # Atom IDs also contain the release URL on some GitHub responses.
        entry_id=entry.findtext("atom:id",default="",namespaces=ns)
        match=re.search(r"/releases/tag/([^/?#]+)",entry_id)
        tag=match.group(1) if match else ""
    if not re.fullmatch(r"v?[0-9A-Za-z][0-9A-Za-z._+-]{0,63}",tag):
        raise ValueError("GitHub Releases Feed 未提供有效版本标签")
    if title.lower().startswith("[pre-release]") or "draft" in title.lower():
        raise ValueError("Feed 返回的不是正式版本")
    content=entry.findtext("atom:content",default="",namespaces=ns) or ""
    notes=html.unescape(re.sub(r"<[^>]+>"," ",content))
    notes=re.sub(r"\s+"," ",notes).strip() or "通过 GitHub Releases 备用源获取；暂无更新说明。"
    published=entry.findtext("atom:updated",default="",namespaces=ns)
    # The release workflow currently publishes the signed artifact as app-release.apk.
    asset_url=f"https://github.com/rinzaki007/BabyLog/releases/download/{tag}/app-release.apk"
    return {
        "draft":False,"prerelease":False,"tag_name":tag,
        "name":title or f"BabyLog {tag}","body":notes,
        "published_at":published,"assets":[{
            "name":"app-release.apk","browser_download_url":asset_url,
            "size":0,"digest":""
        }]
    }


def refresh_app_release():
    import urllib.request
    UPDATE_DIR.mkdir(parents=True,exist_ok=True)
    checked=int(time.time())
    status=_read_json(UPDATE_STATUS,{})
    deferred_until=int(status.get("next_retry_at") or 0)
    if deferred_until>checked:
        raise UpdateDeferredError(f"更新检查正在退避等待，预计 {time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(deferred_until))} 后重试",deferred_until)
    source="github_api"
    api_retry_at=int(status.get("api_retry_at") or 0)
    release=None
    if api_retry_at>checked:
        source="github_atom_fallback"
    else:
        headers={"Accept":"application/vnd.github+json","User-Agent":"BabyLog-NAS-Updater"}
        token=os.getenv("BABYLOG_GITHUB_TOKEN","").strip()
        if token:
            headers["Authorization"]=f"Bearer {token}"
        request=urllib.request.Request(UPDATE_RELEASE_API,headers=headers)
        try:
            release_payload=_read_update_url_retry(request,timeout=25,max_bytes=2*1024*1024,rate_limit_attempt=int(status.get('api_rate_limit_failures') or 0))
            release=json.loads(release_payload.decode("utf-8"))
            status["api_retry_at"]=0
            status["api_rate_limit_failures"]=0
            status["api_last_error"]=None
        except GitHubRateLimitError as error:
            api_retry_at=error.retry_at
            status["api_retry_at"]=api_retry_at
            status["api_rate_limit_failures"]=int(status.get("api_rate_limit_failures") or 0)+1
            status["api_last_error"]=str(error)[:500]
            _write_json_atomic(UPDATE_STATUS,status)
            source="github_atom_fallback"
        except Exception:
            raise
    if release is None:
        try:
            release=_release_from_atom(rate_limit_attempt=int(status.get('api_rate_limit_failures') or 0))
        except GitHubRateLimitError as error:
            status["api_retry_at"]=max(api_retry_at,error.retry_at)
            raise
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("最新正式 Release 不可用")
    tag=str(release.get("tag_name","")).strip()
    if not re.fullmatch(r"v?[0-9A-Za-z][0-9A-Za-z._+-]{0,63}",tag):
        raise ValueError("Release 版本标签无效")
    assets=release.get("assets") or []
    asset=next((item for item in assets if str(item.get("name","")).lower().endswith(".apk")),None)
    if not asset:
        raise ValueError("最新 Release 尚未附带 APK")
    asset_url=str(asset.get("browser_download_url",""))
    if not asset_url.startswith("https://github.com/rinzaki007/BabyLog/releases/download/"):
        raise ValueError("APK 下载地址不是官方 Release 地址")
    filename="BabyLog-"+tag+".apk"
    target=UPDATE_DIR/filename
    current=_read_json(UPDATE_META,{})
    if current.get("tag")==tag and target.is_file() and target.stat().st_size>0:
        status.update({"last_check":checked,"last_success":status.get("last_success",checked),
                       "last_error":None,"next_retry_at":0,"failure_count":0,
                       "current_tag":tag,"source":source})
        _write_json_atomic(UPDATE_STATUS,status)
        return current
    request=urllib.request.Request(asset_url,headers={"User-Agent":"BabyLog-NAS-Updater"})
    temp=UPDATE_DIR/(filename+".part")
    expected_size=int(asset.get("size") or 0)
    expected_digest=str(asset.get("digest") or "").removeprefix("sha256:").strip().lower()
    if expected_digest and not re.fullmatch(r"[a-f0-9]{64}",expected_digest):
        raise ValueError("GitHub 返回的 APK SHA-256 格式无效")
    total,digest_hex=_download_update_asset_retry(request,temp,expected_size,expected_digest,rate_limit_attempt=int(status.get("api_rate_limit_failures") or 0))
    os.replace(temp,target)
    metadata={
        "available":True,"tag":tag,"version":tag.lstrip("vV"),
        "name":str(release.get("name") or ("BabyLog "+tag)),
        "notes":str(release.get("body") or "本次更新未提供说明。")[:12000],
        "published_at":release.get("published_at"),"size":total,
        "sha256":digest_hex,"file_name":filename,
        "download_path":"/api/app-update/download","updated_at":checked
    }
    _write_json_atomic(UPDATE_META,metadata)
    apk_files=sorted(UPDATE_DIR.glob("BabyLog-*.apk"),key=lambda item:item.stat().st_mtime,reverse=True)
    for old in apk_files[2:]:
        try: old.unlink()
        except OSError: pass
    status.update({"last_check":checked,"last_success":checked,"last_error":None,
                   "next_retry_at":0,"failure_count":0,"current_tag":tag,"source":source})
    _write_json_atomic(UPDATE_STATUS,status)
    return metadata


def _record_update_failure(error):
    status=_read_json(UPDATE_STATUS,{})
    now=int(time.time())
    existing_retry=int(status.get("next_retry_at") or 0)
    if isinstance(error,UpdateDeferredError) or existing_retry>now:
        return status
    failures=int(status.get("failure_count") or 0)+1
    retry_at=getattr(error,"retry_at",None)
    delay=min(3600,60*(2**min(failures-1,6)))
    next_retry=int(retry_at or (now+delay))
    status.update({"last_check":now,"last_error":str(error)[:500],
                   "failure_count":failures,"next_retry_at":next_retry})
    _write_json_atomic(UPDATE_STATUS,status)
    return status


async def app_release_sync_loop():
    while True:
        try:
            await asyncio.to_thread(refresh_app_release)
        except Exception as error:
            _record_update_failure(error)
            print(f"[app-update] Release sync failed: {error}",flush=True)
        status=_read_json(UPDATE_STATUS,{})
        next_retry=int(status.get("next_retry_at") or 0)
        if next_retry>int(time.time()):
            delay=max(30,next_retry-int(time.time()))
        else:
            delay=max(300,int(os.getenv("BABYLOG_UPDATE_CHECK_SECONDS","900")))
        await asyncio.sleep(delay)


@app.on_event("startup")
async def start_app_release_sync():
    global _update_task
    if os.getenv("BABYLOG_UPDATE_SYNC_ENABLED","1").lower() not in {"0","false","no"}:
        _update_task=asyncio.create_task(app_release_sync_loop())


@app.on_event("shutdown")
async def stop_app_release_sync():
    global _update_task
    if _update_task:
        _update_task.cancel()
        try: await _update_task
        except asyncio.CancelledError: pass
        _update_task=None

class Credentials(BaseModel):
    username:str|None=Field(default=None,min_length=3,max_length=32)
    email:str|None=Field(default=None,min_length=3,max_length=254)
    password:str=Field(min_length=10,max_length=128)
class UsernameChange(BaseModel):
    username:str=Field(min_length=3,max_length=32)
    current_password:str=Field(min_length=10,max_length=128)
class PasswordChange(BaseModel):
    current_password:str=Field(min_length=10,max_length=128)
    new_password:str=Field(min_length=10,max_length=128)
class FamilyCreate(BaseModel): name:str=Field(default="我的家庭",min_length=1,max_length=80)
class InviteJoin(BaseModel): code:str=Field(min_length=20,max_length=128)
class Change(BaseModel):
    operation_id:str; entity_type:str; entity_id:str; operation:str; payload:dict[str,Any]; base_version:int|None=None
class PushRequest(BaseModel): family_id:str; changes:list[Change]=Field(max_length=200)
class SnapshotRequest(BaseModel):
    family_id:str
    items:list[Change]=Field(max_length=10000)
class WebPhotoDownloadRequest(BaseModel):
    photo_ids:list[str]=Field(min_length=1,max_length=100)

def _fsync_directory(path:Path):
    """Persist directory-entry changes after publishing or creating media files."""
    flags=os.O_RDONLY|getattr(os,"O_DIRECTORY",0)
    fd=os.open(path,flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def connect():
    DATA_DIR.mkdir(parents=True,exist_ok=True); PHOTO_DIR.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB_PATH,timeout=30); db.row_factory=sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA foreign_keys=ON"); return db

def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,password_hash TEXT NOT NULL,created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS families(id TEXT PRIMARY KEY,name TEXT NOT NULL,created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS family_members(family_id TEXT NOT NULL REFERENCES families(id),user_id TEXT NOT NULL REFERENCES users(id),role TEXT NOT NULL,joined_at INTEGER NOT NULL,PRIMARY KEY(family_id,user_id));
        CREATE TABLE IF NOT EXISTS invites(id TEXT PRIMARY KEY,family_id TEXT NOT NULL REFERENCES families(id),code_hash TEXT NOT NULL UNIQUE,expires_at INTEGER NOT NULL,used_at INTEGER);
        CREATE TABLE IF NOT EXISTS records(family_id TEXT NOT NULL,entity_type TEXT NOT NULL,entity_id TEXT NOT NULL,payload TEXT NOT NULL,version INTEGER NOT NULL,updated_at INTEGER NOT NULL,deleted INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(family_id,entity_type,entity_id));
        CREATE TABLE IF NOT EXISTS changes(seq INTEGER PRIMARY KEY AUTOINCREMENT,family_id TEXT NOT NULL,entity_type TEXT NOT NULL,entity_id TEXT NOT NULL,operation_id TEXT NOT NULL,payload TEXT NOT NULL,version INTEGER NOT NULL,created_at INTEGER NOT NULL,UNIQUE(family_id,operation_id));
        CREATE TABLE IF NOT EXISTS photos(id TEXT PRIMARY KEY,family_id TEXT NOT NULL,relative_path TEXT NOT NULL,mime_type TEXT NOT NULL,size_bytes INTEGER NOT NULL,created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS web_import_mappings(family_id TEXT NOT NULL,source_photo_id TEXT NOT NULL,target_photo_id TEXT NOT NULL,created_at INTEGER NOT NULL,PRIMARY KEY(family_id,source_photo_id));
        CREATE INDEX IF NOT EXISTS idx_changes_family_seq ON changes(family_id,seq);
        """)
        columns={row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
        if "token_version" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")
        if "username" not in columns:
            db.execute("ALTER TABLE users ADD COLUMN username TEXT")
        db.execute("UPDATE users SET username=lower(email) WHERE username IS NULL OR username=''")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username)")
init_db()


def _cleanup_stale_media_temps(now:int|None=None,max_age_seconds:int=24*60*60):
    """Remove only recognized, abandoned media staging files older than one day."""
    checked_at=time.time() if now is None else float(now)
    uuid_pattern=r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    patterns=(
        re.compile(rf"^\.{uuid_pattern}-[A-Za-z0-9_-]+\.part$"),
        re.compile(rf"^\.{uuid_pattern}-[A-Za-z0-9_-]+\.jpg\.part$"),
        re.compile(rf"^{uuid_pattern}\.(?:jpg|jpeg|png|webp|heic|heif)\.import$"),
    )
    removed=0
    for root in (PHOTO_DIR,AVATAR_DIR):
        try:
            if not root.is_dir():
                continue
            safe_root=root.resolve()
            for candidate in root.rglob("*"):
                try:
                    if candidate.is_symlink() or not candidate.is_file():
                        continue
                    if not any(pattern.fullmatch(candidate.name) for pattern in patterns):
                        continue
                    resolved=candidate.resolve()
                    if safe_root not in resolved.parents:
                        continue
                    if checked_at-candidate.stat().st_mtime<=max_age_seconds:
                        continue
                    candidate.unlink()
                    removed+=1
                except OSError:
                    continue
        except OSError:
            continue
    return removed


# A process may be killed while uploading or importing media. Keep recent staging
# files untouched (an upload may still be active) and clean only known old patterns.
_cleanup_stale_media_temps()

def _cleanup_orphan_media_files(now:int|None=None,max_age_seconds:int=24*60*60):
    """Remove old, recognized final media files that the database no longer references."""
    checked_at=time.time() if now is None else float(now)
    photo_name=re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?:-[0-9a-f]{32})?\.(?:jpg|jpeg|png|webp|heic|heif)$")
    avatar_name=re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$")
    try:
        with connect() as db:
            photo_rows=db.execute("SELECT relative_path FROM photos").fetchall()
            baby_rows=db.execute("SELECT family_id,entity_id,payload FROM records WHERE entity_type='baby' AND deleted=0").fetchall()
        photo_refs=set()
        for row in photo_rows:
            try:
                resolved=(PHOTO_DIR/row["relative_path"]).resolve()
                if PHOTO_DIR.resolve() in resolved.parents:
                    photo_refs.add(resolved)
            except (OSError,TypeError,ValueError):
                continue
        avatar_refs=set()
        avatar_scan_safe=True
        for row in baby_rows:
            try:
                payload=json.loads(row["payload"])
                if payload.get("hasAvatar"):
                    family_id=str(uuid.UUID(row["family_id"]))
                    baby_id=str(uuid.UUID(row["entity_id"]))
                    avatar_refs.add((AVATAR_DIR/family_id/f"{baby_id}.jpg").resolve())
            except (TypeError,ValueError,AttributeError):
                avatar_scan_safe=False
                break
    except (sqlite3.Error,OSError):
        return {"photos":0,"avatars":0}

    removed={"photos":0,"avatars":0}
    roots=((PHOTO_DIR,photo_name,photo_refs,"photos"),(AVATAR_DIR,avatar_name,avatar_refs,"avatars"))
    for root,pattern,references,label in roots:
        try:
            if not root.is_dir():
                continue
            safe_root=root.resolve()
            for candidate in root.rglob("*"):
                try:
                    if candidate.is_symlink() or not candidate.is_file():
                        continue
                    relative=candidate.relative_to(root)
                    if len(relative.parts)!=2 or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",relative.parts[0]):
                        continue
                    if not pattern.fullmatch(candidate.name):
                        continue
                    resolved=candidate.resolve()
                    if safe_root not in resolved.parents or resolved in references:
                        continue
                    if label=="avatars" and not avatar_scan_safe:
                        continue
                    if checked_at-candidate.stat().st_mtime<=max_age_seconds:
                        continue
                    candidate.unlink()
                    removed[label]+=1
                except (OSError,ValueError):
                    continue
        except OSError:
            continue
    return removed


# Recover files left behind if a process died after publishing media but before
# the matching database commit (or after a committed delete but before unlink).
_cleanup_orphan_media_files()

def issue_token(uid, ttl:int|None=None):
    with connect() as db:
        user=db.execute("SELECT token_version FROM users WHERE id=?",(uid,)).fetchone()
    if not user: raise HTTPException(401,"账号不存在")
    now=int(time.time())
    return jwt.encode({"sub":uid,"ver":int(user["token_version"] or 0),"iss":JWT_ISSUER,"iat":now,"exp":now+(TOKEN_TTL if ttl is None else ttl)},JWT_SECRET,algorithm="HS256")

# Lightweight per-process throttling; no Redis or extra service required.
_LOGIN_ATTEMPTS=defaultdict(deque)
_LOGIN_IN_FLIGHT=defaultdict(int)
_LOGIN_LOCK=threading.Lock()
_LOGIN_WINDOW_SECONDS=15*60
_LOGIN_MAX_ATTEMPTS=8

def _login_rate_key(request:Request,identifier:str):
    ip=request.client.host if request.client else "unknown"
    return f"{ip}:{clean_username(identifier)[:254]}"

_LOGIN_MAX_KEYS=10000

def _check_login_rate(request:Request,identifier:str):
    """Atomically reserve a slot before password hashing to prevent parallel bypass."""
    key=_login_rate_key(request,identifier); now=time.monotonic()
    with _LOGIN_LOCK:
        attempts=_LOGIN_ATTEMPTS.get(key)
        if attempts:
            while attempts and now-attempts[0]>=_LOGIN_WINDOW_SECONDS: attempts.popleft()
            if not attempts:
                _LOGIN_ATTEMPTS.pop(key,None)
                attempts=None
        in_flight=_LOGIN_IN_FLIGHT.get(key,0)
        if (len(attempts) if attempts else 0)+in_flight>=_LOGIN_MAX_ATTEMPTS:
            raise HTTPException(429,"登录尝试过于频繁，请 15 分钟后再试")
        if key not in _LOGIN_ATTEMPTS and key not in _LOGIN_IN_FLIGHT:
            for old_key,old_attempts in list(_LOGIN_ATTEMPTS.items()):
                while old_attempts and now-old_attempts[0]>=_LOGIN_WINDOW_SECONDS:
                    old_attempts.popleft()
                if not old_attempts:
                    _LOGIN_ATTEMPTS.pop(old_key,None)
            if len(set(_LOGIN_ATTEMPTS)|set(_LOGIN_IN_FLIGHT))>=_LOGIN_MAX_KEYS:
                # Never evict live account buckets or active requests: identifier
                # spraying must not erase another account's accumulated failures.
                raise HTTPException(429,"登录请求过多，请稍后再试")
        _LOGIN_IN_FLIGHT[key]+=1

def _finish_login_attempt(request:Request,identifier:str,success:bool|None):
    """Release a reservation; record failure or clear the bucket after verification."""
    key=_login_rate_key(request,identifier); now=time.monotonic()
    with _LOGIN_LOCK:
        in_flight=_LOGIN_IN_FLIGHT.get(key,0)
        if in_flight<=1:
            _LOGIN_IN_FLIGHT.pop(key,None)
        else:
            _LOGIN_IN_FLIGHT[key]=in_flight-1
        if success is True:
            _LOGIN_ATTEMPTS.pop(key,None)
        elif success is False:
            attempts=_LOGIN_ATTEMPTS[key]
            while attempts and now-attempts[0]>=_LOGIN_WINDOW_SECONDS:
                attempts.popleft()
            attempts.append(now)
        # None releases a reservation after an internal verification error
        # without counting it as an incorrect password.

def _require_same_origin(request:Request):
    origin=request.headers.get("origin","").strip()
    host=request.headers.get("x-forwarded-host") or request.headers.get("host","")
    # Origin includes scheme as well as host/port; reject missing and cross-origin values.
    expected_origin=f"{request.url.scheme}://{host}".rstrip("/")
    if not origin or not host or origin.rstrip("/").lower()!=expected_origin.lower():
        raise HTTPException(403,"网页请求来源校验失败")


def current_user(request:Request,creds:HTTPAuthorizationCredentials|None=Depends(bearer)):
    if not JWT_SECRET or len(JWT_SECRET)<32: raise HTTPException(503,"服务器未配置有效的 BABYLOG_JWT_SECRET")
    cookie_token=request.cookies.get("babylog_session")
    token=creds.credentials if creds else cookie_token
    if not token: raise HTTPException(401,"需要登录")
    if not creds and cookie_token and request.method not in {"GET","HEAD","OPTIONS"}:
        _require_same_origin(request)
    try:
        claims=jwt.decode(token,JWT_SECRET,algorithms=["HS256"],issuer=JWT_ISSUER,options={"require":["exp","iat","sub","iss"]})
        uid=claims["sub"]
        with connect() as db:
            user=db.execute("SELECT token_version FROM users WHERE id=?",(uid,)).fetchone()
        if not user or int(claims.get("ver",0))!=int(user["token_version"] or 0):
            raise HTTPException(401,"登录凭证已失效，请重新登录")
        return uid
    except jwt.PyJWTError: raise HTTPException(401,"登录凭证无效或已过期")
def require_member(db,fid,uid):
    if not db.execute("SELECT 1 FROM family_members WHERE family_id=? AND user_id=?",(fid,uid)).fetchone(): raise HTTPException(403,"无权访问该家庭")
def clean_email(email): return email.strip().lower()
def clean_username(value): return value.strip().lower()
def valid_username(value): return 3 <= len(value) <= 32 and all(c.isalnum() or c in "._-" for c in value)

WEB_PAGE=Path(__file__).with_name("web.html")
@app.get("/",include_in_schema=False)
def web_home():
    return FileResponse(WEB_PAGE,media_type="text/html",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})

@app.get("/health")
def health():
    with connect() as db: db.execute("SELECT 1").fetchone()
    return {"status":"ok","service":"babylog-sync"}

@app.get("/api/app-update/latest")
def app_update_latest():
    metadata=_read_json(UPDATE_META,{"available":False})
    status=_read_json(UPDATE_STATUS,{})
    return {**metadata,"available":bool(metadata.get("available")),"sync_status":{
        "last_check":status.get("last_check"),"last_success":status.get("last_success"),
        "last_error":status.get("last_error"),"current_tag":status.get("current_tag"),
        "next_retry_at":status.get("next_retry_at"),"api_retry_at":status.get("api_retry_at"),
        "failure_count":status.get("failure_count",0),"source":status.get("source")
    }}

@app.get("/api/app-update/status")
def app_update_status():
    metadata=_read_json(UPDATE_META,{"available":False})
    status=_read_json(UPDATE_STATUS,{})
    return {"available":bool(metadata.get("available")),"version":metadata.get("version"),
            "tag":metadata.get("tag"),"size":metadata.get("size"),
            "sha256":metadata.get("sha256"),**status}


@app.post("/api/app-update/check")
def app_update_check():
    status=_read_json(UPDATE_STATUS,{})
    now=int(time.time())
    manual_after=int(status.get("manual_check_after") or 0)
    if manual_after>now:
        return {"checked":False,"message":"手动检查过于频繁，请稍后再试。","status":status}
    status["manual_check_after"]=now+60
    _write_json_atomic(UPDATE_STATUS,status)
    try:
        metadata=refresh_app_release()
        return {"checked":True,"metadata":metadata,"status":_read_json(UPDATE_STATUS,{})}
    except Exception as error:
        failed=_record_update_failure(error)
        return {"checked":False,"message":str(error),"status":failed}

@app.get("/api/app-update/download")
def app_update_download():
    metadata=_read_json(UPDATE_META,{})
    filename=metadata.get("file_name","")
    if not metadata.get("available") or not re.fullmatch(r"BabyLog-[A-Za-z0-9._+-]{1,64}\.apk",str(filename)):
        raise HTTPException(404,"NAS 尚未准备好更新安装包")
    apk=(UPDATE_DIR/filename).resolve()
    if apk.parent!=UPDATE_DIR.resolve() or not apk.is_file():
        raise HTTPException(404,"更新安装包不存在")
    return FileResponse(apk,media_type="application/vnd.android.package-archive",
                        filename=filename,headers={"Cache-Control":"no-store",
                        "X-Checksum-Sha256":str(metadata.get("sha256",""))})

@app.post("/api/auth/register")
def register(body:Credentials):
    if body.username:
        username=clean_username(body.username)
        if not valid_username(username): raise HTTPException(422,"账号名需为 3-32 位字母、数字或 . _ -")
        email=clean_email(body.email) if body.email else username+"@babylog.local"
    else:
        email=clean_email(body.email or "")
        if "@" not in email: raise HTTPException(422,"请填写有效账号名或邮箱")
        username=email
    uid=str(uuid.uuid4())
    try:
        with connect() as db:
            db.execute("INSERT INTO users(id,email,password_hash,created_at,username) VALUES (?,?,?,?,?)",
                (uid,email,password_hash.hash(body.password),int(time.time()),username))
    except sqlite3.IntegrityError: raise HTTPException(409,"该账号名或邮箱已注册")
    return {"access_token":issue_token(uid),"token_type":"bearer","user_id":uid,"username":username}
@app.post("/api/auth/login")
def login(body:Credentials,request:Request):
    identifier=clean_username(body.username or body.email or "")
    with connect() as db:
        user=db.execute("SELECT * FROM users WHERE username=? OR email=?",(identifier,clean_email(identifier))).fetchone()
    # Username and email are interchangeable login identifiers. Throttle by
    # the canonical account ID so switching between aliases cannot reset the
    # failed-attempt counter.
    rate_identifier=user["id"] if user else identifier
    _check_login_rate(request,rate_identifier)
    try:
        valid=bool(user and password_hash.verify(body.password,user["password_hash"]))
    except Exception:
        _finish_login_attempt(request,rate_identifier,None)
        raise
    _finish_login_attempt(request,rate_identifier,valid)
    if not valid:
        raise HTTPException(401,"账号名/邮箱或密码错误")
    return {"access_token":issue_token(user["id"]),"token_type":"bearer","user_id":user["id"],"username":user["username"]}

@app.post("/api/web/login")
def web_login(body:Credentials,request:Request,response:Response):
    identifier=clean_username(body.username or body.email or "")
    with connect() as db:
        user=db.execute("SELECT * FROM users WHERE username=? OR email=?",(identifier,clean_email(identifier))).fetchone()
    rate_identifier=user["id"] if user else identifier
    _check_login_rate(request,rate_identifier)
    try:
        valid=bool(user and password_hash.verify(body.password,user["password_hash"]))
    except Exception:
        _finish_login_attempt(request,rate_identifier,None)
        raise
    _finish_login_attempt(request,rate_identifier,valid)
    if not valid:
        raise HTTPException(401,"账号名/邮箱或密码错误")
    secure=(request.headers.get("x-forwarded-proto","").split(",")[0].strip().lower()=="https" or request.url.scheme=="https")
    web_ttl=min(TOKEN_TTL,12*3600)
    response.set_cookie("babylog_session",issue_token(user["id"],web_ttl),max_age=web_ttl,
        httponly=True,secure=secure,samesite="strict",path="/")
    return {"logged_in":True,"username":user["username"]}

@app.post("/api/web/logout")
def web_logout(request:Request,response:Response):
    # Logout changes browser session state too; do not let a third-party site
    # force a cookie-authenticated browser session to be signed out.
    _require_same_origin(request)
    response.delete_cookie("babylog_session",path="/",httponly=True,
        secure=(request.headers.get("x-forwarded-proto","").split(",")[0].strip().lower()=="https" or request.url.scheme=="https"),
        samesite="strict")
    return {"logged_out":True}

@app.get("/api/me")
def me(uid:str=Depends(current_user)):
    # Provision a default data space for legacy accounts on first profile lookup.
    # Every device logging into the same account will reuse this family ID.
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows=db.execute("SELECT f.id,f.name,m.role FROM families f JOIN family_members m ON m.family_id=f.id WHERE m.user_id=? ORDER BY m.joined_at,f.created_at",(uid,)).fetchall()
        if not rows:
            fid=str(uuid.uuid4()); now=int(time.time())
            db.execute("INSERT INTO families VALUES (?,?,?)",(fid,"我的家庭",now))
            db.execute("INSERT INTO family_members VALUES (?,?,?,?)",(fid,uid,"owner",now))
            rows=db.execute("SELECT f.id,f.name,m.role FROM families f JOIN family_members m ON m.family_id=f.id WHERE m.user_id=? ORDER BY m.joined_at,f.created_at",(uid,)).fetchall()
        account=db.execute("SELECT username FROM users WHERE id=?",(uid,)).fetchone()
    return {"user_id":uid,"username":account["username"] if account else "","families":[dict(r) for r in rows]}
@app.post("/api/account/username")
def change_username(body:UsernameChange,uid:str=Depends(current_user)):
    username=clean_username(body.username)
    if not valid_username(username): raise HTTPException(422,"账号名需为 3-32 位字母、数字或 . _ -")
    with connect() as db:
        user=db.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
        if not user or not password_hash.verify(body.current_password,user["password_hash"]):
            raise HTTPException(401,"当前密码错误")
        try:
            db.execute("UPDATE users SET username=? WHERE id=?",(username,uid))
        except sqlite3.IntegrityError:
            raise HTTPException(409,"该账号名已被使用")
    return {"updated":True,"username":username}

@app.post("/api/account/password")
def change_password(body:PasswordChange,uid:str=Depends(current_user)):
    with connect() as db:
        user=db.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
        if not user or not password_hash.verify(body.current_password,user["password_hash"]):
            raise HTTPException(401,"当前密码错误")
        db.execute("UPDATE users SET password_hash=?,token_version=token_version+1 WHERE id=?",(password_hash.hash(body.new_password),uid))
    return {"updated":True}


def _web_family(uid:str):
    profile=me(uid)
    families=profile["families"]
    if not families: raise HTTPException(404,"尚未创建数据空间")
    # The web console currently has no family selector. Never silently read,
    # export, or import the first family when this account belongs to several.
    if len(families)>1:
        raise HTTPException(409,"当前账号加入了多个家庭，网页管理后台暂不支持切换家庭；请先使用仅加入一个家庭的账号，避免误操作其他家庭数据")
    return profile,families[0]

def _web_event_details(payload):
    try:
        value=json.loads(payload.get("payloadJson") or "{}")
        return value if isinstance(value,dict) else {}
    except (TypeError,ValueError):
        return {}


def _web_statistics_for_events(events, days):
    from datetime import datetime, timedelta
    today=datetime.fromtimestamp(time.time()).date()
    start=today-timedelta(days=days-1)
    daily={}
    for offset in range(days):
        day=start+timedelta(days=offset)
        daily[day.strftime("%Y-%m-%d")]={"date":day.strftime("%Y-%m-%d"),"feeding_count":0,
            "milk_ml":0,"sleep_minutes":0,"solid_food_count":0,"supplement_count":0,
            "diaper_count":0,"vaccine_count":0,"growth_count":0}
    type_counts={}
    growth=[]
    totals={"feeding_count":0,"milk_ml":0,"sleep_minutes":0,"solid_food_count":0,
            "supplement_count":0,"diaper_count":0,"vaccine_count":0,"growth_count":0}
    for event in events:
        payload=event.get("payload") or {}
        event_type=str(payload.get("eventType") or "UNKNOWN").upper()
        details=event.get("details")
        if not isinstance(details,dict):
            details=_web_event_details(payload)
        try:
            stamp=int(payload.get("occurredAt") or 0)
            day_key=datetime.fromtimestamp(stamp/1000).strftime("%Y-%m-%d") if stamp>0 else ""
        except (TypeError,ValueError,OSError,OverflowError):
            stamp=0
            day_key=""

        # Keep the growth curve independent from the short daily-statistics window.
        # Families often have only a handful of measurements, spread across months.
        if event_type=="GROWTH" and stamp>0:
            point={"occurred_at":stamp}
            baby_id=payload.get("babyId") or details.get("babyId")
            if baby_id:
                point["baby_id"]=str(baby_id)
            for key in ("weightGrams","lengthCm","headCircumferenceCm"):
                try:
                    value=float(details.get(key) or 0)
                    if value>0:
                        target={"weightGrams":"weight_kg","lengthCm":"length_cm","headCircumferenceCm":"head_circumference_cm"}[key]
                        point[target]=round(value/1000 if key=="weightGrams" else value,2)
                except (TypeError,ValueError,OverflowError):
                    pass
            if len(point)>1:
                growth.append(point)

        bucket=daily.get(day_key)
        if bucket is None:
            continue
        type_counts[event_type]=type_counts.get(event_type,0)+1
        if event_type=="FEEDING":
            totals["feeding_count"]+=1
            bucket["feeding_count"]+=1
            try: amount=max(0,int(float(details.get("amountMl") or 0)))
            except (TypeError,ValueError,OverflowError): amount=0
            totals["milk_ml"]+=amount
            bucket["milk_ml"]+=amount
        elif event_type=="SLEEP":
            try: minutes=max(0,int(float(details.get("durationMinutes") or 0)))
            except (TypeError,ValueError,OverflowError): minutes=0
            totals["sleep_minutes"]+=minutes
            bucket["sleep_minutes"]+=minutes
        elif event_type=="SOLID_FOOD":
            totals["solid_food_count"]+=1
            bucket["solid_food_count"]+=1
        elif event_type=="SUPPLEMENT":
            totals["supplement_count"]+=1
            bucket["supplement_count"]+=1
        elif event_type=="DIAPER":
            totals["diaper_count"]+=1
            bucket["diaper_count"]+=1
        elif event_type=="VACCINE":
            totals["vaccine_count"]+=1
            bucket["vaccine_count"]+=1
        elif event_type=="GROWTH":
            totals["growth_count"]+=1
            bucket["growth_count"]+=1
    return {"days":days,"from":start.strftime("%Y-%m-%d"),"to":today.strftime("%Y-%m-%d"),
        "totals":totals,"type_counts":type_counts,"daily":list(daily.values()),
        "growth":sorted(growth,key=lambda item:item["occurred_at"])[-120:]}


@app.get("/api/web/statistics")
def web_statistics(response:Response,days:int=30,uid:str=Depends(current_user)):
    response.headers["Cache-Control"]="no-store"
    if days not in (7,30,90):
        raise HTTPException(422,"统计范围仅支持 7、30 或 90 天")
    _profile,family=_web_family(uid)
    with connect() as db:
        rows=db.execute("SELECT payload FROM records WHERE family_id=? AND deleted=0 AND entity_type='event'",(family["id"],)).fetchall()
    events=[]
    for row in rows:
        try:
            payload=json.loads(row["payload"])
            if not isinstance(payload,dict): continue
        except (TypeError,ValueError):
            continue
        events.append({"payload":payload,"details":_web_event_details(payload)})
    return _web_statistics_for_events(events,days)


@app.get("/api/web/overview")
def web_overview(response:Response,uid:str=Depends(current_user),
    event_limit:int=50,event_offset:int=0,photo_limit:int=60,photo_offset:int=0,
    event_from:int|None=None,event_to:int|None=None,photo_from:int|None=None,photo_to:int|None=None,
    event_types:str|None=None):
    response.headers["Cache-Control"]="no-store"
    if not 1<=event_limit<=100 or not 1<=photo_limit<=120 or event_offset<0 or photo_offset<0:
        raise HTTPException(422,"分页参数无效")
    for start,end in ((event_from,event_to),(photo_from,photo_to)):
        if start is not None and end is not None and start>end: raise HTTPException(422,"日期范围无效")
    allowed_types={"FEEDING","DIAPER","SLEEP","TEMPERATURE","GROWTH","SOLID_FOOD","SUPPLEMENT","VACCINE"}
    selected_types=None
    if event_types:
        selected_types={item.strip().upper() for item in event_types.split(",") if item.strip()}
        if not selected_types or not selected_types.issubset(allowed_types):
            raise HTTPException(422,"记录类型筛选参数无效")
    profile,family=_web_family(uid); fid=family["id"]
    with connect() as db:
        rows=db.execute("SELECT entity_type,entity_id,payload,version,updated_at FROM records WHERE family_id=? AND deleted=0 AND entity_type IN ('baby','event','photo')",(fid,)).fetchall()
        photo_rows=db.execute("SELECT id,relative_path,mime_type,size_bytes,created_at FROM photos WHERE family_id=?",(fid,)).fetchall()
    babies=[]; events=[]; photos=[]
    for row in rows:
        try: payload=json.loads(row["payload"])
        except (TypeError,ValueError): continue
        item={"id":row["entity_id"],"payload":payload,"version":row["version"],"updated_at":row["updated_at"]}
        if row["entity_type"]=="baby":
            item["avatar_url"]=f"/api/babies/{row['entity_id']}/avatar?family_id={fid}" if payload.get("hasAvatar") else None
            babies.append(item)
        elif row["entity_type"]=="event":
            item["details"]=_web_event_details(payload)
            events.append(item)
        elif row["entity_type"]=="photo":
            item["photo_url"]=f"/api/photos/{row['entity_id']}?family_id={fid}"
            item["download_url"]=f"/api/web/photos/{row['entity_id']}/download"
            photos.append(item)
    photo_files={r["id"]:r for r in photo_rows}
    for item in photos:
        meta=photo_files.get(item["id"])
        if meta:
            item["mime_type"]=meta["mime_type"]; item["size_bytes"]=meta["size_bytes"]
        else:
            item["missing_file"]=True
    events.sort(key=lambda x:(int(x["payload"].get("occurredAt") or 0),x["id"]),reverse=True)
    photos.sort(key=lambda x:(int(x["payload"].get("takenAt") or 0),x["id"]),reverse=True)
    event_filtered=[x for x in events
        if (event_from is None or int(x["payload"].get("occurredAt") or 0)>=event_from)
        and (event_to is None or int(x["payload"].get("occurredAt") or 0)<event_to)
        and (selected_types is None or str(x["payload"].get("eventType") or "").upper() in selected_types)]
    photo_filtered=[x for x in photos if
        (photo_from is None or int(x["payload"].get("takenAt") or 0)>=photo_from)
        and (photo_to is None or int(x["payload"].get("takenAt") or 0)<photo_to)]
    return {"user":{"username":profile["username"]},"family":family,
        "counts":{"babies":len(babies),"events":len(events),"photos":len(photos)},
        "babies":babies,"events":event_filtered[event_offset:event_offset+event_limit],
        "photos":photo_filtered[photo_offset:photo_offset+photo_limit],
        "pagination":{"events":{"total":len(event_filtered),"offset":event_offset,"limit":event_limit,"has_more":event_offset+event_limit<len(event_filtered)},
                      "photos":{"total":len(photo_filtered),"offset":photo_offset,"limit":photo_limit,"has_more":photo_offset+photo_limit<len(photo_filtered)}}}


def _web_photo_for_download(photo_id:str, uid:str):
    try:
        safe_photo_id=str(uuid.UUID(photo_id))
    except ValueError:
        raise HTTPException(422,"照片 ID 无效")
    _profile,family=_web_family(uid)
    fid=family["id"]
    with connect() as db:
        row=db.execute(
            "SELECT p.relative_path,p.mime_type,p.size_bytes,r.payload "
            "FROM photos p JOIN records r ON r.entity_id=p.id AND r.family_id=p.family_id "
            "WHERE p.id=? AND p.family_id=? AND r.entity_type='photo' AND r.deleted=0",
            (safe_photo_id,fid)
        ).fetchone()
    if not row:
        raise HTTPException(404,"照片不存在或已删除")
    try:
        relative=Path(row["relative_path"])
        path=(PHOTO_DIR/relative).resolve(strict=True)
        if relative.is_absolute() or ".." in relative.parts or len(relative.parts)!=2 or relative.parts[0]!=fid:
            raise ValueError("unsafe photo path")
        if (PHOTO_DIR/fid).resolve() not in path.parents or not path.is_file():
            raise ValueError("photo path is outside its family folder")
        size_bytes=int(row["size_bytes"] or 0)
        if size_bytes<=0 or path.stat().st_size!=size_bytes:
            raise ValueError("photo size does not match its metadata")
    except (OSError,RuntimeError,TypeError,ValueError,OverflowError):
        raise HTTPException(409,"照片文件缺失、损坏或路径无效，无法下载")
    try:
        payload=json.loads(row["payload"])
        taken_at=int(payload.get("takenAt") or 0)
    except (TypeError,ValueError):
        taken_at=0
    ext=path.suffix.lower()
    if ext not in {".jpg",".jpeg",".png",".webp",".heic",".heif"}:
        ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/heic":".heic","image/heif":".heif"}.get(row["mime_type"],".jpg")
    date_label=time.strftime("%Y%m%d",time.localtime(taken_at/1000)) if taken_at>0 else "undated"
    return safe_photo_id,fid,path,str(row["mime_type"]),f"BabyLog-{date_label}-{safe_photo_id[:8]}{ext}",size_bytes


@app.get("/api/web/photos/{photo_id}/download")
def web_photo_download(photo_id:str,uid:str=Depends(current_user)):
    _photo_id,_fid,path,mime_type,filename,_size=_web_photo_for_download(photo_id,uid)
    return FileResponse(path,media_type=mime_type,filename=filename,
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})


@app.post("/api/web/photos/download")
def web_photos_download(body:WebPhotoDownloadRequest,uid:str=Depends(current_user)):
    photo_ids=[]
    for raw_id in body.photo_ids:
        try:
            photo_id=str(uuid.UUID(raw_id))
        except (ValueError,TypeError,AttributeError):
            raise HTTPException(422,"照片 ID 无效")
        if photo_id not in photo_ids:
            photo_ids.append(photo_id)
    if len(photo_ids)>100:
        raise HTTPException(422,"一次最多下载 100 张照片")
    resolved=[]
    for photo_id in photo_ids:
        resolved.append(_web_photo_for_download(photo_id,uid))
    total_bytes=sum(item[5] for item in resolved)
    if total_bytes>512*1024*1024:
        raise HTTPException(413,"所选照片总大小超过 512 MB，请分批下载")
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    fd,temp_name=tempfile.mkstemp(prefix="babylog-photos-",suffix=".zip",dir=DATA_DIR)
    os.close(fd)
    try:
        with zipfile.ZipFile(temp_name,"w",compression=zipfile.ZIP_STORED) as archive:
            for _photo_id,_fid,path,_mime_type,filename,_size in resolved:
                archive.write(path,arcname=filename)
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise
    filename=f"BabyLog-相册-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return FileResponse(temp_name,media_type="application/zip",filename=filename,
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"},
        background=BackgroundTask(lambda:Path(temp_name).unlink(missing_ok=True)))


@app.get("/api/web/export")
def web_export(include_photos:bool=False,uid:str=Depends(current_user)):
    profile,family=_web_family(uid); fid=family["id"]
    with connect() as db:
        rows=db.execute("SELECT entity_type,entity_id,payload,version,updated_at FROM records WHERE family_id=? AND deleted=0 ORDER BY entity_type,entity_id",(fid,)).fetchall()
        photo_rows=db.execute("SELECT id,relative_path,mime_type,size_bytes FROM photos WHERE family_id=?",(fid,)).fetchall() if include_photos else []
    photo_files={p["id"]:p for p in photo_rows}
    entries=[]; assets=[]
    for row in rows:
        if row["entity_type"]=="photo" and not include_photos:
            continue
        try: payload=json.loads(row["payload"])
        except (TypeError,ValueError): continue
        entry={"entity_type":row["entity_type"],"entity_id":row["entity_id"],"payload":payload,
               "version":row["version"],"updated_at":row["updated_at"]}
        if row["entity_type"]=="photo":
            meta=photo_files.get(row["entity_id"])
            if not meta:
                raise HTTPException(409,"照片记录缺少媒体索引，备份未生成；请先完成同步修复")
            try:
                path=(PHOTO_DIR/meta["relative_path"]).resolve()
            except (OSError,TypeError,ValueError):
                path=None
            if not path or PHOTO_DIR.resolve() not in path.parents or not path.is_file():
                raise HTTPException(409,"照片文件缺失或路径无效，备份未生成；请先恢复照片")
            asset=f"photos/{row['entity_id']}{path.suffix.lower()}"
            assets.append((asset,path)); entry["asset_path"]=asset
            digest=hashlib.sha256()
            with path.open("rb") as media:
                for chunk in iter(lambda:media.read(1024*1024),b""):
                    digest.update(chunk)
            entry["asset_sha256"]=digest.hexdigest()
        elif row["entity_type"]=="baby" and payload.get("hasAvatar"):
            if include_photos:
                try: avatar=(AVATAR_DIR/str(uuid.UUID(fid))/f"{uuid.UUID(row['entity_id'])}.jpg").resolve()
                except (ValueError,OSError): avatar=None
                if not avatar or AVATAR_DIR.resolve() not in avatar.parents or not avatar.is_file():
                    raise HTTPException(409,"宝宝头像文件缺失或路径无效，备份未生成；请先恢复头像")
                asset=f"avatars/{row['entity_id']}.jpg"
                assets.append((asset,avatar)); entry["asset_path"]=asset
                digest=hashlib.sha256()
                with avatar.open("rb") as media:
                    for chunk in iter(lambda:media.read(1024*1024),b""):
                        digest.update(chunk)
                entry["asset_sha256"]=digest.hexdigest()
            else:
                payload["hasAvatar"]=False
        entries.append(entry)
    backup={"format":"babylog-backup","format_version":2,"exported_at":int(time.time()),
            "family_name":family["name"],"records":entries}
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    fd,temp_path=tempfile.mkstemp(prefix="babylog-backup-",suffix=".zip",dir=DATA_DIR)
    os.close(fd)
    try:
        # Compress the small JSON manifest, but store photos/avatars as-is.
        # JPEG/PNG/HEIC files are already compressed; deflating them wastes NAS CPU
        # and delays the first download byte without meaningfully shrinking the ZIP.
        with zipfile.ZipFile(temp_path,"w",compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("backup.json",json.dumps(backup,ensure_ascii=False,separators=(",",":")))
            for archive_name,source in assets:
                archive.write(source,archive_name,compress_type=zipfile.ZIP_STORED)
    except Exception:
        Path(temp_path).unlink(missing_ok=True); raise
    filename=f"BabyLog-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return FileResponse(temp_path,media_type="application/zip",filename=filename,
        headers={"Cache-Control":"no-store"},background=BackgroundTask(lambda:Path(temp_path).unlink(missing_ok=True)))

def _parse_web_backup(archive_path:Path):
    try: archive=zipfile.ZipFile(archive_path)
    except Exception: raise HTTPException(400,"备份文件不是有效 ZIP")
    with archive:
        infos=archive.infolist()
        if len(infos)>12000: raise HTTPException(413,"备份文件包含过多条目")
        total=0; names=set()
        for info in infos:
            name=info.filename
            if "\\" in name: raise HTTPException(400,"备份文件包含不安全路径")
            path=Path(name)
            if info.is_dir(): continue
            if path.is_absolute() or ".." in path.parts or name.startswith("/"):
                raise HTTPException(400,"备份文件包含不安全路径")
            if name in names: raise HTTPException(400,"备份文件包含重复路径")
            names.add(name); total+=info.file_size
            if total>512*1024*1024: raise HTTPException(413,"备份解压后超过 512 MB")
        if "backup.json" not in names: raise HTTPException(400,"备份缺少 backup.json")
        if archive.getinfo("backup.json").file_size>20*1024*1024: raise HTTPException(413,"备份清单超过 20 MB")
        try: backup=json.loads(archive.read("backup.json"))
        except Exception: raise HTTPException(400,"备份清单无法读取")
        if not isinstance(backup,dict) or backup.get("format")!="babylog-backup" or backup.get("format_version") not in {1,2}:
            raise HTTPException(400,"不支持的 BabyLog 备份格式")
        format_version=backup["format_version"]
        records=backup.get("records")
        if not isinstance(records,list) or len(records)>10000: raise HTTPException(400,"备份记录数量无效")
        assets=set(); seen=set()
        for item in records:
            if not isinstance(item,dict) or item.get("entity_type") not in {"baby","event","photo"} or not isinstance(item.get("payload"),dict):
                raise HTTPException(400,"备份中包含无效记录")
            try: entity_id=str(uuid.UUID(str(item.get("entity_id"))))
            except (ValueError,TypeError,AttributeError): raise HTTPException(400,"备份中包含无效记录 ID")
            key=(item["entity_type"],entity_id)
            if key in seen: raise HTTPException(400,"备份中存在重复记录")
            seen.add(key); item["entity_id"]=entity_id
            if item["payload"].get("id") not in (None,entity_id): raise HTTPException(400,"备份记录 ID 与内容不一致")
            asset=item.get("asset_path")
            if item["entity_type"]=="photo" and not asset: raise HTTPException(400,"备份照片缺少原始图片文件")
            if asset:
                prefix="photos/" if item["entity_type"]=="photo" else "avatars/" if item["entity_type"]=="baby" else None
                if not prefix or not isinstance(asset,str) or not asset.startswith(prefix) or Path(asset).name!=asset[len(prefix):] or Path(asset).stem!=entity_id or ".." in Path(asset).parts:
                    raise HTTPException(400,"备份包含无效媒体路径")
                if asset not in names: raise HTTPException(400,"备份缺少媒体文件")
                info=archive.getinfo(asset)
                if info.file_size<=0 or info.file_size>MAX_PHOTO_BYTES: raise HTTPException(400,"备份媒体文件大小无效")
                if item["entity_type"]=="photo" and Path(asset).suffix.lower() not in {".jpg",".jpeg",".png",".webp",".heic",".heif"}:
                    raise HTTPException(400,"备份照片格式不受支持")
                if item["entity_type"]=="baby" and Path(asset).suffix.lower()!=".jpg":
                    raise HTTPException(400,"备份头像格式不受支持")
                assets.add(asset)
                digest_value=item.get("asset_sha256")
                if format_version >= 2 and (not isinstance(digest_value,str) or not re.fullmatch(r"[0-9a-f]{64}",digest_value)):
                    raise HTTPException(400,"备份媒体文件缺少有效的 SHA-256 校验值")
        bad_member=archive.testzip()
        if bad_member: raise HTTPException(400,"备份媒体文件损坏："+Path(bad_member).name)
        # ZIP CRC only proves that the bytes match the archive checksum; it does
        # not prove that an asset is actually an image of its declared type.
        for item in records:
            asset=item.get("asset_path")
            if not asset:
                continue
            suffix=Path(asset).suffix.lower()
            with archive.open(asset) as media:
                header=media.read(32)
            valid=(suffix in {".jpg",".jpeg"} and header.startswith(b"\xff\xd8\xff")) or (
                suffix==".png" and header.startswith(b"\x89PNG\r\n\x1a\n")
            ) or (
                suffix==".webp" and len(header)>=12 and header[:4]==b"RIFF" and header[8:12]==b"WEBP"
            ) or (
                suffix in {".heic",".heif"} and len(header)>=12 and header[4:8]==b"ftyp"
                and header[8:12] in {b"heic",b"heix",b"hevc",b"hevx",b"mif1",b"msf1"}
            )
            if not valid:
                raise HTTPException(400,"备份媒体文件内容与图片格式不符："+Path(asset).name)
            expected=item.get("asset_sha256")
            if expected:
                digest=hashlib.sha256()
                with archive.open(asset) as media:
                    for chunk in iter(lambda:media.read(1024*1024),b""):
                        digest.update(chunk)
                if not secrets.compare_digest(digest.hexdigest(),expected):
                    raise HTTPException(400,"备份媒体文件 SHA-256 校验失败："+Path(asset).name)
        return backup,assets

async def _read_web_backup(request:Request):
    """Stream a raw ZIP request body to disk without invoking multipart parsing."""
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    content_length=request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length)>512*1024*1024:
                raise HTTPException(413,"备份文件不能超过 512 MB")
        except ValueError:
            raise HTTPException(400,"上传请求长度无效")
    fd,temp_name=tempfile.mkstemp(prefix="babylog-import-",suffix=".zip",dir=DATA_DIR)
    temp_path=Path(temp_name); total=0
    try:
        with os.fdopen(fd,"wb") as output:
            async for chunk in request.stream():
                if not chunk:
                    continue
                total+=len(chunk)
                if total>512*1024*1024:
                    raise HTTPException(413,"备份文件不能超过 512 MB")
                output.write(chunk)
            if total<=0:
                raise HTTPException(400,"备份文件为空")
            output.flush(); os.fsync(output.fileno())
        backup,assets=_parse_web_backup(temp_path)
        return temp_path,backup,assets
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

@app.post("/api/web/import/preview")
async def web_import_preview(request:Request,uid:str=Depends(current_user)):
    temp_path,backup,assets=await _read_web_backup(request)
    try:
        profile,family=_web_family(uid); fid=family["id"]
        with connect() as db:
            existing={(r["entity_type"],r["entity_id"]) for r in db.execute("SELECT entity_type,entity_id FROM records WHERE family_id=?",(fid,)).fetchall()}
            mapped_photos={r["source_photo_id"] for r in db.execute("SELECT source_photo_id FROM web_import_mappings WHERE family_id=?",(fid,)).fetchall()}
        additions=[r for r in backup["records"] if (r["entity_type"],r["entity_id"]) not in existing and not (r["entity_type"]=="photo" and r["entity_id"] in mapped_photos)]
        return {"valid":True,"family_name":family["name"],"backup_family_name":str(backup.get("family_name") or ""),
            "format_version":backup["format_version"],"integrity_verified":backup["format_version"]>=2,
            "total":len(backup["records"]),"new_count":len(additions),"conflict_count":len(backup["records"])-len(additions),
            "photo_count":sum(1 for r in additions if r["entity_type"]=="photo"),
            "asset_count":sum(1 for r in additions if r.get("asset_path") in assets)}
    finally:
        temp_path.unlink(missing_ok=True)

@app.post("/api/web/import")
async def web_import(request:Request,uid:str=Depends(current_user)):
    temp_path,backup,assets=await _read_web_backup(request)
    written=[]; temporary=[]; imported=0; skipped=0
    mime_by_ext={".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png",".webp":"image/webp",".heic":"image/heic",".heif":"image/heif"}
    try:
        profile,family=_web_family(uid); fid=family["id"]
        with zipfile.ZipFile(temp_path) as archive:
            try:
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    for item in backup["records"]:
                        kind=item["entity_type"]; source_entity_id=item["entity_id"]; entity_id=source_entity_id
                        if db.execute("SELECT 1 FROM records WHERE family_id=? AND entity_type=? AND entity_id=?",(fid,kind,source_entity_id)).fetchone():
                            skipped+=1; continue
                        if kind=="photo":
                            mapped=db.execute("SELECT target_photo_id FROM web_import_mappings WHERE family_id=? AND source_photo_id=?",(fid,source_entity_id)).fetchone()
                            if mapped: skipped+=1; continue
                            collision=db.execute("SELECT 1 FROM photos WHERE id=?",(source_entity_id,)).fetchone()
                            if collision: entity_id=str(uuid.uuid4())
                        payload=dict(item["payload"])
                        if kind=="photo" and "id" in payload: payload["id"]=entity_id
                        asset=item.get("asset_path")
                        if kind=="baby" and payload.get("hasAvatar"):
                            if asset and asset in assets:
                                folder=AVATAR_DIR/str(uuid.UUID(fid)); folder.mkdir(parents=True,exist_ok=True)
                                _fsync_directory(folder.parent.parent)
                                _fsync_directory(folder.parent)
                                target=folder/f"{entity_id}.jpg"; temp=target.with_suffix(".jpg.import")
                                if target.exists(): raise HTTPException(409,"头像目标文件已存在，已停止导入以保护现有文件")
                                temporary.append(temp)
                                with archive.open(asset) as source, temp.open("wb") as output:
                                    shutil.copyfileobj(source,output,1024*1024)
                                    output.flush()
                                    # Do not commit metadata until imported media is durable.
                                    os.fsync(output.fileno())
                                temp.replace(target); _fsync_directory(folder); temporary.remove(temp); written.append(target)
                            else: payload["hasAvatar"]=False
                        if kind=="photo":
                            if not asset or asset not in assets: raise HTTPException(400,"备份照片缺少原始图片文件")
                            ext=Path(asset).suffix.lower(); mime=mime_by_ext.get(ext)
                            if not mime: raise HTTPException(400,"备份照片格式不受支持")
                            folder=PHOTO_DIR/fid; folder.mkdir(parents=True,exist_ok=True)
                            _fsync_directory(folder.parent.parent)
                            _fsync_directory(folder.parent)
                            target=folder/f"{entity_id}{ext}"; temp=target.with_suffix(target.suffix+".import")
                            if target.exists(): raise HTTPException(409,"照片目标文件已存在，已停止导入以保护现有文件")
                            temporary.append(temp)
                            with archive.open(asset) as source, temp.open("wb") as output:
                                shutil.copyfileobj(source,output,1024*1024)
                                output.flush()
                                # Do not commit metadata until imported media is durable.
                                os.fsync(output.fileno())
                            temp.replace(target); _fsync_directory(folder); temporary.remove(temp); written.append(target)
                            db.execute("INSERT INTO photos VALUES (?,?,?,?,?,?)",(entity_id,fid,str(target.relative_to(PHOTO_DIR)),mime,target.stat().st_size,int(time.time())))
                            db.execute("INSERT INTO web_import_mappings VALUES (?,?,?,?)",(fid,source_entity_id,entity_id,int(time.time())))
                        payload_json=json.dumps(payload,ensure_ascii=False,separators=(",",":")); now=int(time.time())
                        db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,0)",(fid,kind,entity_id,payload_json,1,now))
                        db.execute("INSERT INTO changes(family_id,entity_type,entity_id,operation_id,payload,version,created_at) VALUES (?,?,?,?,?,?,?)",
                            (fid,kind,entity_id,str(uuid.uuid4()),json.dumps({"operation":"upsert","payload":payload},ensure_ascii=False),1,now))
                        imported+=1
            except Exception:
                # A failed media copy may leave a partial .import file that was
                # never promoted into the written list. Remove both staged and
                # already-promoted files so the DB transaction and filesystem
                # roll back together.
                for path in temporary+written:
                    try: path.unlink(missing_ok=True)
                    except OSError: pass
                raise
        return {"imported":imported,"skipped_existing":skipped}
    finally:
        temp_path.unlink(missing_ok=True)

@app.post("/api/families")
def create_family(body:FamilyCreate,uid:str=Depends(current_user)):
    fid=str(uuid.uuid4()); now=int(time.time())
    with connect() as db:
        db.execute("INSERT INTO families VALUES (?,?,?)",(fid,body.name,now)); db.execute("INSERT INTO family_members VALUES (?,?,?,?)",(fid,uid,"owner",now))
    return {"family_id":fid,"name":body.name}
@app.post("/api/families/{fid}/invites")
def create_invite(fid:str,uid:str=Depends(current_user)):
    code=secrets.token_urlsafe(32); now=int(time.time())
    with connect() as db:
        require_member(db,fid,uid); member=db.execute("SELECT role FROM family_members WHERE family_id=? AND user_id=?",(fid,uid)).fetchone()
        if member["role"]!="owner": raise HTTPException(403,"只有家庭创建者可以邀请成员")
        db.execute("INSERT INTO invites VALUES (?,?,?,?,NULL)",(str(uuid.uuid4()),fid,hashlib.sha256(code.encode()).hexdigest(),now+72*3600))
    return {"invite_code":code,"expires_at":now+72*3600}
@app.post("/api/families/join")
def join_family(body:InviteJoin,uid:str=Depends(current_user)):
    now=int(time.time()); digest=hashlib.sha256(body.code.encode()).hexdigest()
    with connect() as db:
        # Serialize invite redemption so two accounts cannot both consume a
        # nominally single-use code after reading the same unused row.
        db.execute("BEGIN IMMEDIATE")
        invite=db.execute("SELECT * FROM invites WHERE code_hash=?",(digest,)).fetchone()
        if not invite or invite["used_at"] is not None or invite["expires_at"]<now:
            raise HTTPException(400,"邀请码无效、已使用或已过期")
        consumed=db.execute(
            "UPDATE invites SET used_at=? WHERE id=? AND used_at IS NULL AND expires_at>=?",
            (now,invite["id"],now)
        )
        if consumed.rowcount!=1:
            raise HTTPException(400,"邀请码无效、已使用或已过期")
        db.execute("INSERT OR IGNORE INTO family_members VALUES (?,?,?,?)",(invite["family_id"],uid,"member",now))
    return {"family_id":invite["family_id"],"joined":True}
@app.post("/api/sync/push")
def push(body:PushRequest,uid:str=Depends(current_user)):
    accepted=[]; conflicts=[]; allowed={"baby","event","photo"}; photo_files_to_delete=[]; avatar_files_to_delete=[]
    operation_ids=[c.operation_id for c in body.changes]
    if len(operation_ids)!=len(set(operation_ids)):
        raise HTTPException(422,"同步请求中存在重复的操作 ID")
    with connect() as db:
        require_member(db,body.family_id,uid); db.execute("BEGIN IMMEDIATE")
        for c in body.changes:
            if c.entity_type not in allowed or c.operation not in {"upsert","delete"}:
                conflicts.append({"operation_id":c.operation_id,"reason":"unsupported_operation"}); continue
            prior=db.execute("SELECT version FROM records WHERE family_id=? AND entity_type=? AND entity_id=?",(body.family_id,c.entity_type,c.entity_id)).fetchone()
            duplicate=db.execute("SELECT entity_type,entity_id,payload FROM changes WHERE family_id=? AND operation_id=?",(body.family_id,c.operation_id)).fetchone()
            if duplicate:
                original=json.loads(duplicate["payload"])
                expected={"operation":c.operation,"payload":c.payload}
                if duplicate["entity_type"]!=c.entity_type or duplicate["entity_id"]!=c.entity_id or original!=expected:
                    conflicts.append({"operation_id":c.operation_id,"entity_id":c.entity_id,"reason":"operation_id_reused"})
                    continue
                current=db.execute("SELECT version FROM records WHERE family_id=? AND entity_type=? AND entity_id=?",(body.family_id,c.entity_type,c.entity_id)).fetchone()
                accepted.append({"operation_id":c.operation_id,"duplicate":True,"version":current["version"] if current else 0})
                continue
            version=prior["version"] if prior else 0
            if c.base_version is not None and c.base_version!=version:
                conflicts.append({"operation_id":c.operation_id,"entity_id":c.entity_id,"server_version":version,"reason":"version_conflict"}); continue
            new_version=version+1; now=int(time.time()); payload=json.dumps(c.payload,ensure_ascii=False,separators=(",",":"))
            db.execute("""INSERT INTO records VALUES (?,?,?,?,?,?,?) ON CONFLICT(family_id,entity_type,entity_id) DO UPDATE SET payload=excluded.payload,version=excluded.version,updated_at=excluded.updated_at,deleted=excluded.deleted""",(body.family_id,c.entity_type,c.entity_id,payload,new_version,now,int(c.operation=="delete")))
            cur=db.execute("INSERT INTO changes(family_id,entity_type,entity_id,operation_id,payload,version,created_at) VALUES (?,?,?,?,?,?,?)",(body.family_id,c.entity_type,c.entity_id,c.operation_id,json.dumps({"operation":c.operation,"payload":c.payload},ensure_ascii=False),new_version,now))
            if c.entity_type=="photo" and c.operation=="delete":
                photo=db.execute("SELECT relative_path FROM photos WHERE id=? AND family_id=?",(c.entity_id,body.family_id)).fetchone()
                if photo: photo_files_to_delete.append(PHOTO_DIR/photo["relative_path"])
                db.execute("DELETE FROM photos WHERE id=? AND family_id=?",(c.entity_id,body.family_id))
            elif c.entity_type=="baby" and c.operation=="delete":
                try:
                    avatar_id=str(uuid.UUID(c.entity_id))
                    family_uuid=str(uuid.UUID(body.family_id))
                    avatar_files_to_delete.append(AVATAR_DIR/family_uuid/f"{avatar_id}.jpg")
                except ValueError:
                    pass
            accepted.append({"operation_id":c.operation_id,"version":new_version,"seq":cur.lastrowid})
    for photo_path in photo_files_to_delete:
        resolved=photo_path.resolve()
        if PHOTO_DIR.resolve() in resolved.parents:
            resolved.unlink(missing_ok=True)
    for avatar_path in avatar_files_to_delete:
        resolved=avatar_path.resolve()
        if AVATAR_DIR.resolve() in resolved.parents:
            resolved.unlink(missing_ok=True)
    return {"accepted":accepted,"conflicts":conflicts}

@app.post("/api/sync/authoritative-snapshot")
def authoritative_snapshot(body:SnapshotRequest,uid:str=Depends(current_user)):
    """Replace family business data with a complete snapshot from the family owner."""
    allowed={"baby","event","photo"}
    seen=set()
    for item in body.items:
        key=(item.entity_type,item.entity_id)
        if item.entity_type not in allowed or item.operation not in {"upsert","delete"}:
            raise HTTPException(422,"快照包含不支持的数据类型或操作")
        if key in seen:
            raise HTTPException(422,"快照中存在重复数据")
        try:
            uuid.UUID(item.entity_id)
        except ValueError:
            raise HTTPException(422,"快照包含无效的数据 ID")
        seen.add(key)
    now=int(time.time())
    photo_files_to_delete=[]
    avatar_files_to_delete=[]
    with connect() as db:
        require_member(db,body.family_id,uid)
        member=db.execute("SELECT role FROM family_members WHERE family_id=? AND user_id=?",(body.family_id,uid)).fetchone()
        if not member or member["role"]!="owner":
            raise HTTPException(403,"只有家庭创建者可以覆盖家庭数据")
        db.execute("BEGIN IMMEDIATE")
        existing=db.execute("SELECT entity_type,entity_id,version FROM records WHERE family_id=? AND entity_type IN ('baby','event','photo')",(body.family_id,)).fetchall()
        old={(r["entity_type"],r["entity_id"]):r["version"] for r in existing}
        # Validate all external media before changing any database state.
        for item in body.items:
            if item.operation=="upsert" and item.entity_type=="photo":
                photo=db.execute("SELECT relative_path FROM photos WHERE id=? AND family_id=?",(item.entity_id,body.family_id)).fetchone()
                if not photo:
                    raise HTTPException(409,f"照片尚未上传完成：{item.entity_id}")
                photo_path=(PHOTO_DIR/photo["relative_path"]).resolve()
                if PHOTO_DIR.resolve() not in photo_path.parents or not photo_path.is_file():
                    raise HTTPException(409,f"照片文件不存在：{item.entity_id}")
            if item.operation=="upsert" and item.entity_type=="baby" and item.payload.get("hasAvatar"):
                avatar=(AVATAR_DIR/str(uuid.UUID(body.family_id))/f"{uuid.UUID(item.entity_id)}.jpg").resolve()
                if AVATAR_DIR.resolve() not in avatar.parents or not avatar.is_file():
                    raise HTTPException(409,f"宝宝头像尚未上传完成：{item.entity_id}")
        snapshot_keys=set()
        changes_to_append=[]
        for item in body.items:
            key=(item.entity_type,item.entity_id); snapshot_keys.add(key)
            version=old.get(key,0)+1
            deleted=int(item.operation=="delete")
            payload=json.dumps(item.payload,ensure_ascii=False,separators=(",",":"))
            db.execute("""INSERT INTO records VALUES (?,?,?,?,?,?,?) ON CONFLICT(family_id,entity_type,entity_id) DO UPDATE SET payload=excluded.payload,version=excluded.version,updated_at=excluded.updated_at,deleted=excluded.deleted""",(body.family_id,item.entity_type,item.entity_id,payload,version,now,deleted))
            changes_to_append.append((item.entity_type,item.entity_id,item.operation,item.payload,version))
            if item.entity_type=="photo" and deleted:
                photo=db.execute("SELECT relative_path FROM photos WHERE id=? AND family_id=?",(item.entity_id,body.family_id)).fetchone()
                if photo:
                    photo_files_to_delete.append(PHOTO_DIR/photo["relative_path"])
                db.execute("DELETE FROM photos WHERE id=? AND family_id=?",(item.entity_id,body.family_id))
            elif item.entity_type=="baby" and deleted:
                avatar_files_to_delete.append(
                    AVATAR_DIR/str(uuid.UUID(body.family_id))/f"{uuid.UUID(item.entity_id)}.jpg"
                )
        # Any cloud-only record absent from the authoritative device is tombstoned.
        for key,old_version in old.items():
            if key in snapshot_keys: continue
            entity_type,entity_id=key; version=old_version+1; payload={"id":entity_id}
            db.execute("UPDATE records SET payload=?,version=?,updated_at=?,deleted=1 WHERE family_id=? AND entity_type=? AND entity_id=?",(json.dumps(payload),version,now,body.family_id,entity_type,entity_id))
            changes_to_append.append((entity_type,entity_id,"delete",payload,version))
            if entity_type=="photo":
                photo=db.execute("SELECT relative_path FROM photos WHERE id=? AND family_id=?",(entity_id,body.family_id)).fetchone()
                if photo:
                    photo_files_to_delete.append(PHOTO_DIR/photo["relative_path"])
                db.execute("DELETE FROM photos WHERE id=? AND family_id=?",(entity_id,body.family_id))
            elif entity_type=="baby":
                avatar_files_to_delete.append(
                    AVATAR_DIR/str(uuid.UUID(body.family_id))/f"{uuid.UUID(entity_id)}.jpg"
                )
        versions=[]
        for entity_type,entity_id,operation,payload,version in changes_to_append:
            operation_id="snapshot:"+str(uuid.uuid4())
            change_payload=json.dumps({"operation":operation,"payload":payload},ensure_ascii=False,separators=(",",":"))
            db.execute("INSERT INTO changes(family_id,entity_type,entity_id,operation_id,payload,version,created_at) VALUES (?,?,?,?,?,?,?)",(body.family_id,entity_type,entity_id,operation_id,change_payload,version,now))
            versions.append({"entity_type":entity_type,"entity_id":entity_id,"version":version,"operation":operation})
        latest=db.execute("SELECT COALESCE(MAX(seq),0) AS cursor FROM changes WHERE family_id=?",(body.family_id,)).fetchone()["cursor"]
    # Remove NAS media only after the authoritative snapshot transaction commits.
    # If validation or SQLite commit fails, the original files remain recoverable.
    for photo_path in photo_files_to_delete:
        resolved=photo_path.resolve()
        if PHOTO_DIR.resolve() in resolved.parents:
            resolved.unlink(missing_ok=True)
    for avatar_path in avatar_files_to_delete:
        resolved=avatar_path.resolve()
        if AVATAR_DIR.resolve() in resolved.parents:
            resolved.unlink(missing_ok=True)
    return {"replaced":True,"items":len(body.items),"changes":len(changes_to_append),"cursor":latest,"versions":versions}

@app.get("/api/sync/status")
def sync_status(family_id:str,uid:str=Depends(current_user)):
    """Return a deterministic fingerprint of active family records for client integrity checks."""
    with connect() as db:
        require_member(db,family_id,uid)
        rows=db.execute(
            "SELECT entity_type,entity_id,version FROM records WHERE family_id=? AND deleted=0 ORDER BY entity_type,entity_id",
            (family_id,)
        ).fetchall()
        latest=db.execute(
            "SELECT COALESCE(MAX(seq),0) AS cursor FROM changes WHERE family_id=?",
            (family_id,)
        ).fetchone()["cursor"]
    canonical="\n".join(f"{row['entity_type']}:{row['entity_id']}:{row['version']}" for row in rows)
    digest=hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    counts={}
    for row in rows:
        counts[row["entity_type"]]=counts.get(row["entity_type"],0)+1
    return {"active_count":len(rows),"active_counts":counts,"digest":digest,"cursor":latest}

@app.get("/api/sync/pull")
def pull(family_id:str,cursor:int=0,limit:int=500,uid:str=Depends(current_user)):
    limit=max(1,min(limit,1000))
    with connect() as db:
        require_member(db,family_id,uid)
        rows=db.execute(
            "SELECT seq,entity_type,entity_id,payload,version,created_at FROM changes WHERE family_id=? AND seq>? ORDER BY seq LIMIT ?",
            (family_id,max(0,cursor),limit)
        ).fetchall()
        items=[]
        for r in rows:
            p=json.loads(r["payload"])
            operation=p["operation"]
            # A fresh device/session may replay the entire change history. Do not
            # download an old photo-upsert when that photo has since been deleted:
            # its file and photos row are intentionally removed by the delete.
            if r["entity_type"]=="photo" and operation=="upsert":
                latest=db.execute(
                    "SELECT deleted FROM records WHERE family_id=? AND entity_type='photo' AND entity_id=?",
                    (family_id,r["entity_id"])
                ).fetchone()
                if latest and latest["deleted"]:
                    continue
            items.append({"cursor":r["seq"],"entity_type":r["entity_type"],"entity_id":r["entity_id"],"operation":operation,"payload":p["payload"],"version":r["version"],"created_at":r["created_at"]})
    return {
        "items":items,
        # Advance across filtered history too, otherwise clients would loop forever.
        "next_cursor":rows[-1]["seq"] if rows else cursor,
        "scanned_count":len(rows)
    }
@app.post("/api/photos/upload")
async def upload_photo(family_id:str,photo_id:str,file:UploadFile=File(...),uid:str=Depends(current_user)):
    types={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/heic":".heic","image/heif":".heif"}; mime=file.content_type or ""
    if mime not in types: raise HTTPException(415,"仅支持 JPEG、PNG、WebP 或 HEIC 图片")
    try: safe_photo_id=str(uuid.UUID(photo_id))
    except ValueError: raise HTTPException(422,"照片 ID 无效")
    safe_family_id=str(uuid.UUID(family_id))
    with connect() as db: require_member(db,family_id,uid)
    folder=PHOTO_DIR/safe_family_id; folder.mkdir(parents=True,exist_ok=True)
    _fsync_directory(folder.parent.parent)
    _fsync_directory(folder.parent)
    fd,temp_name=tempfile.mkstemp(prefix=f".{safe_photo_id}-",suffix=".part",dir=folder)
    temp=Path(temp_name)
    target=folder/f"{safe_photo_id}-{uuid.uuid4().hex}{types[mime]}"
    total=0; header=bytearray()
    try:
        with os.fdopen(fd,"wb") as out:
            while chunk:=await file.read(1024*1024):
                total+=len(chunk)
                if total>MAX_PHOTO_BYTES: raise HTTPException(413,"照片超过服务器大小限制")
                if len(header)<32: header.extend(chunk[:32-len(header)])
                out.write(chunk)
            out.flush()
            # Persist image bytes before publishing a database reference to them.
            os.fsync(out.fileno())
        valid=(mime=="image/jpeg" and header.startswith(b"\xff\xd8\xff")) or (mime=="image/png" and header.startswith(b"\x89PNG\r\n\x1a\n")) or (mime=="image/webp" and len(header)>=12 and header[:4]==b"RIFF" and header[8:12]==b"WEBP") or (mime in {"image/heic","image/heif"} and len(header)>=12 and header[4:8]==b"ftyp" and header[8:12] in {b"heic",b"heix",b"hevc",b"hevx",b"mif1",b"msf1"})
        if not valid: raise HTTPException(415,"图片文件内容与声明格式不符")

        # Serialize replacements for the same photo ID. Keep the previous immutable
        # file until the new file and its metadata have both been committed.
        previous=None
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing=db.execute(
                "SELECT family_id FROM photos WHERE id=?",
                (safe_photo_id,)
            ).fetchone()
            if existing and existing["family_id"]!=family_id:
                raise HTTPException(409,"照片 ID 已属于其他家庭，不能覆盖")
            previous=db.execute(
                "SELECT relative_path FROM photos WHERE id=? AND family_id=?",
                (safe_photo_id,family_id)
            ).fetchone()
            temp.replace(target)
            _fsync_directory(folder)
            try:
                rel=str(target.relative_to(PHOTO_DIR))
                db.execute(
                    "INSERT OR REPLACE INTO photos VALUES (?,?,?,?,?,?)",
                    (safe_photo_id,family_id,rel,mime,total,int(time.time()))
                )
                db.commit()
            except Exception:
                db.rollback()
                try: target.unlink(missing_ok=True)
                except OSError: pass
                raise

        # A committed replacement is now authoritative; only then remove the old file.
        if previous:
            previous_path=(PHOTO_DIR/previous["relative_path"]).resolve()
            if PHOTO_DIR.resolve() in previous_path.parents and previous_path != target.resolve():
                try: previous_path.unlink(missing_ok=True)
                except OSError: pass
    except Exception:
        try: temp.unlink(missing_ok=True)
        except OSError: pass
        raise
    return {"photo_id":safe_photo_id,"size_bytes":total,"mime_type":mime}
@app.get("/api/photos/{photo_id}")
def download_photo(photo_id:str,family_id:str,uid:str=Depends(current_user)):
    from fastapi.responses import FileResponse
    with connect() as db:
        require_member(db,family_id,uid); row=db.execute("SELECT * FROM photos WHERE id=? AND family_id=?",(photo_id,family_id)).fetchone()
    if not row: raise HTTPException(404,"照片不存在")
    path=(PHOTO_DIR/row["relative_path"]).resolve()
    if PHOTO_DIR.resolve() not in path.parents or not path.is_file(): raise HTTPException(404,"照片文件不存在")
    return FileResponse(path,media_type=row["mime_type"])
@app.post("/api/babies/{baby_id}/avatar")
async def upload_baby_avatar(baby_id:str,family_id:str,file:UploadFile=File(...),uid:str=Depends(current_user)):
    try: safe_baby_id=str(uuid.UUID(baby_id))
    except ValueError: raise HTTPException(422,"宝宝 ID 无效")
    try: safe_family_id=str(uuid.UUID(family_id))
    except ValueError: raise HTTPException(422,"家庭 ID 无效")
    if file.content_type!="image/jpeg": raise HTTPException(415,"头像仅支持 JPEG 格式")
    with connect() as db: require_member(db,family_id,uid)
    data=await file.read(MAX_PHOTO_BYTES+1)
    if not data: raise HTTPException(400,"头像文件为空")
    if len(data)>MAX_PHOTO_BYTES: raise HTTPException(413,"头像超过服务器大小限制")
    if not data.startswith(b"\xff\xd8\xff"): raise HTTPException(415,"头像文件内容不是有效的 JPEG 图片")
    folder=AVATAR_DIR/safe_family_id; folder.mkdir(parents=True,exist_ok=True)
    _fsync_directory(folder.parent.parent)
    _fsync_directory(folder.parent)
    target=folder/f"{safe_baby_id}.jpg"
    fd,temp_name=tempfile.mkstemp(prefix=f".{safe_baby_id}-",suffix=".jpg.part",dir=folder)
    temp=Path(temp_name)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
            out.flush()
            # Ensure the complete image reaches stable storage before publication.
            os.fsync(out.fileno())
        # Same-directory replace is atomic: readers see either the previous
        # complete avatar or the new complete avatar, never a partial file.
        temp.replace(target)
        _fsync_directory(folder)
    except Exception:
        try: temp.unlink(missing_ok=True)
        except OSError: pass
        raise
    return {"baby_id":safe_baby_id,"size_bytes":len(data)}

@app.get("/api/babies/{baby_id}/avatar")
def download_baby_avatar(baby_id:str,family_id:str,uid:str=Depends(current_user)):
    from fastapi.responses import FileResponse
    try: safe_baby_id=str(uuid.UUID(baby_id))
    except ValueError: raise HTTPException(422,"宝宝 ID 无效")
    with connect() as db: require_member(db,family_id,uid)
    path=(AVATAR_DIR/str(uuid.UUID(family_id))/f"{safe_baby_id}.jpg").resolve()
    if AVATAR_DIR.resolve() not in path.parents or not path.is_file(): raise HTTPException(404,"宝宝头像不存在")
    return FileResponse(path,media_type="image/jpeg")

@app.delete("/api/babies/{baby_id}/avatar")
def delete_baby_avatar(baby_id:str,family_id:str,uid:str=Depends(current_user)):
    try: safe_baby_id=str(uuid.UUID(baby_id))
    except ValueError: raise HTTPException(422,"宝宝 ID 无效")
    with connect() as db: require_member(db,family_id,uid)
    path=(AVATAR_DIR/str(uuid.UUID(family_id))/f"{safe_baby_id}.jpg").resolve()
    if AVATAR_DIR.resolve() in path.parents: path.unlink(missing_ok=True)
    return {"deleted":True}

@app.on_event("startup")
def validate_secret():
    if len(JWT_SECRET)<32: raise RuntimeError("请设置至少 32 字符的 BABYLOG_JWT_SECRET")
