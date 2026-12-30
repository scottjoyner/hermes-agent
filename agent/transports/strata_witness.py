"""Metadata-only Hermes pre-dispatch witness candidate. No inference or production writes."""
import hashlib,re,sqlite3,os,stat,time
from pathlib import Path
from contextlib import closing
from urllib.parse import urlsplit
SAFE=re.compile(r'[A-Za-z0-9._:-]{1,128}')
MODELS={'r9700':'qwen4-35b-a3b-compact','xwing':'strata/qwen4-35b-a3b-compact'}
def witness(db,*,session,turn,request_id,provider,endpoint,model):
    if not all(isinstance(x,str) and SAFE.fullmatch(x) for x in (session,turn,request_id)):
        raise ValueError('invalid native identity')
    if not re.fullmatch(re.escape(turn)+r':api:[1-9][0-9]{0,8}',request_id):
        raise ValueError('request not bound to turn')
    url=urlsplit(endpoint)
    if (url.scheme not in ('http','https') or url.hostname not in ('127.0.0.1','localhost','::1')
            or url.username is not None or url.password is not None or url.query or url.fragment
            or url.path.rstrip('/')!='/v1'):
        raise ValueError('untrusted endpoint')
    host={19185:'r9700',19184:'xwing'}.get(url.port)
    if not host or provider not in {'strata-'+host,'strata-'+host+'-tunnel'} or model!=MODELS[host]:
        raise ValueError('route mismatch')
    claim=hashlib.sha256(request_id.encode('ascii')).hexdigest()
    db.execute("""CREATE TABLE IF NOT EXISTS harness_request_witness(
        claim_sha256 TEXT NOT NULL, session_id TEXT NOT NULL, turn_id TEXT NOT NULL,
        host TEXT NOT NULL, model TEXT NOT NULL, observed_at REAL NOT NULL,
        PRIMARY KEY(claim_sha256,host,model))""")
    for op in ('UPDATE','DELETE'):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS witness_{op.lower()}_deny BEFORE {op}
            ON harness_request_witness BEGIN SELECT RAISE(ABORT,'immutable witness'); END""")
    with db:
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT session_id,turn_id FROM harness_request_witness WHERE claim_sha256=?',(claim,)).fetchall()
        if any(p!=(session,turn) for p in prior):raise ValueError('ambiguous native identity')
        db.execute('INSERT OR IGNORE INTO harness_request_witness VALUES (?,?,?,?,?,?)',(claim,session,turn,host,model,time.time()))
    return claim


HEADER='X-Strata-Client-Request-ID'
def private_store(home):
    """Use a profile-local, owner-private, bounded SQLite database."""
    parent=Path(home).resolve(strict=True)/'strata-request-witness'
    parent.mkdir(mode=0o700,exist_ok=True)
    st=parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise ValueError('unsafe witness directory')
    path=parent/'requests.sqlite3'
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError('unsafe witness file')
    finally:os.close(fd)
    db=sqlite3.connect(path,timeout=.25)
    try:
        db.execute('PRAGMA busy_timeout=250')
        page_size=db.execute('PRAGMA page_size').fetchone()[0]
        if db.execute('PRAGMA page_count').fetchone()[0]>8388608//page_size:
            raise ValueError('witness capacity exceeded')
        db.execute(f'PRAGMA max_page_count={8388608//page_size}')
        db.execute('PRAGMA synchronous=FULL')
        return db
    except Exception:
        db.close();raise

def prepare_dispatch(kwargs,*,home,session,turn,request_id,provider,endpoint,model,api_mode):
    """Only attach claim after a durable native witness; failure leaves inference usable."""
    old=kwargs.get('extra_headers')
    if old is not None and not isinstance(old,dict):
        return kwargs,False
    headers=dict(old or {})
    removed=False
    for k in list(headers):
        if isinstance(k,str) and k.lower()==HEADER.lower():
            del headers[k];removed=True
    clean=dict(kwargs,extra_headers=headers) if removed else kwargs
    if api_mode!='chat_completions' or provider not in ('strata-r9700','strata-r9700-tunnel','strata-xwing','strata-xwing-tunnel'):
        return clean,False
    try:
        if kwargs.get('model')!=model:
            return clean,False
        with closing(private_store(home)) as db:
            witness(db,session=session,turn=turn,request_id=request_id,provider=provider,endpoint=endpoint,model=model)
    except (OSError,ValueError,TypeError,sqlite3.Error):
        return clean,False
    headers[HEADER]=request_id
    return dict(clean,extra_headers=headers),True
