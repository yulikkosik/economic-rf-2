"""Source-only artifact builder. No DB, credentials, logs or runtime bundled."""
import argparse, hashlib, io, json, pathlib, stat, zipfile
ROOT=pathlib.Path(__file__).resolve().parent
FILES=('README.md','full_state.sql','native_runner.py','privilege_fixture.sql','backfill.sql','import_gate.sql','atomic_migration.sql','package_builder.py','test_bundle.py','test_native_runner.py','test_atomic_migration.py','lifecycle_roles.sql','lifecycle_setup.sql','lifecycle_restart.sql','lifecycle_final.sql','test_lifecycle.py','run_atomic_migration.py')
MANIFEST='manifest.json'
MAX_BYTES=2_000_000
LIMITATION='offline fixture only; source freeze, complete independent history, separate authenticated live roles and concurrency unproven; activation HOLD'
PINS={'backfill.sql':'de543b62e3491fd470654dac1d4ebf174376e22a7032163c6665fe42d87e0f42','import_gate.sql':'525d11dd87ae37e027f08b72ab208f5d84f1f6423df91139df8cbf61212437c2'}
PINS.update({'lifecycle_final.sql': '01d070f306769289d0449bfc48f17eab814b7b93ae0164426406e7169990b97c', 'lifecycle_restart.sql': '292d32969628cca204b71a5539451efbbb4411a1c508dddd2ff42304656a9eaf', 'lifecycle_roles.sql': '181b3e4e35a9760c9b3a33e0ec06059901c8cacd3a26029305eb0d7493b7358e', 'lifecycle_setup.sql': 'f6f1fa43cfa793b911cde48d03a44cb7a7cbe34b4c4d09d18977aaad94bb38f3'})
PINS['run_atomic_migration.py']='83b40a31f6bed2fd1ee53014df18757c019cb316ed26f6c6de215743c25dc4c6'
class Hold(ValueError): pass
def digest(raw):return hashlib.sha256(raw).hexdigest()
def canonical(v): return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')+b"\n"
def archive(payload):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_STORED) as z:
        for name in sorted(payload):
            i=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            i.create_system=3;i.external_attr=(stat.S_IFREG|0o644)<<16
            z.writestr(i,payload[name])
    return b.getvalue()
def validate_sql_pins(payload):
    import native_runner as r
    pins=dict(PINS, **{'full_state.sql':r.PIN_SCHEMA,'privilege_fixture.sql':r.PIN_FIXTURE,'atomic_migration.sql':r.PIN_MODULE})
    if any(digest(payload[name])!=pin for name,pin in pins.items()):raise Hold('source pin mismatch')
def build(root=ROOT):
    payload={}
    for name in FILES:
        p=root/name
        if p.is_symlink() or not p.is_file():raise Hold('nonregular source')
        raw=p.read_bytes()
        if not raw or len(raw)>MAX_BYTES:raise Hold('invalid source size')
        payload[name]=raw
    validate_sql_pins(payload)
    manifest=dict(format='core62-pg-source-only-v1',files={n:dict(bytes=len(v),sha256=digest(v)) for n,v in payload.items()},
                  local_fixture_only=True,runtime_verified=False,activate_authorized=False,known_issue=LIMITATION)
    payload[MANIFEST]=canonical(manifest)
    return archive(payload)
def verify(raw,expected_sha256):
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or digest(raw)!=expected_sha256:raise Hold('external bundle pin mismatch')
    try:
        with zipfile.ZipFile(io.BytesIO(raw),'r') as z:
            infos=z.infolist()
            if sorted(i.filename for i in infos)!=sorted((*FILES,MANIFEST)):raise Hold('unexpected files or duplicates')
            payload={}
            for i in infos:
                if i.file_size>MAX_BYTES or i.compress_type!=zipfile.ZIP_STORED or i.flag_bits or i.create_system!=3 or (i.external_attr>>16)!=(stat.S_IFREG|0o644):
                    raise Hold('unsafe ZIP member')
                payload[i.filename]=z.read(i)
            m=json.loads(payload[MANIFEST].decode('ascii'))
    except (zipfile.BadZipFile,ValueError,UnicodeError,KeyError,RuntimeError) as exc: raise Hold('invalid ZIP') from exc
    expected=dict(format='core62-pg-source-only-v1',files={n:dict(bytes=len(payload[n]),sha256=digest(payload[n])) for n in FILES},
                  local_fixture_only=True,runtime_verified=False,activate_authorized=False,known_issue=LIMITATION)
    if canonical(expected)!=payload[MANIFEST] or m!=expected or archive(payload)!=raw:raise Hold('manifest or canonical ZIP mismatch')
    validate_sql_pins(payload)
    return payload
def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('build','verify'));p.add_argument('archive',type=pathlib.Path);p.add_argument('--sha256')
    a=p.parse_args()
    try:
        if a.mode=='build':
            raw=build()
            with a.archive.open('xb') as f:f.write(raw)
            print(digest(raw))
        else:
            payload=verify(a.archive.read_bytes(),a.sha256);print('verified source bundle; no activation',digest(payload[MANIFEST]))
    except (Hold,OSError) as exc:
        print('HOLD:',exc);return 3
    return 0
if __name__=='__main__':raise SystemExit(main())
