"""Repackage the approved translation; game resources remain byte-identical."""
import pathlib,json,zipfile,hashlib,re,ast
ROOT=pathlib.Path(__file__).resolve().parents[1]
source=ROOT/'release-input/approved-v03.zip'
expected='18026ac71f6f33f90a583b62ded951df32b144f37e3df163cf13fd4a1a06ab16'
assert hashlib.sha256(source.read_bytes()).hexdigest()==expected,'Approved input checksum mismatch'
out=ROOT/'dist';out.mkdir(exist_ok=True)
asset=out/'Tomb_Raider_2013_BE_v1.0.0.zip'
public_root='Tomb_Raider_BE/'
with zipfile.ZipFile(source) as original:
 assert original.testzip() is None
 prefix='Tomb_Raider_BE/'
 plan=json.loads(original.read(prefix+'install_plan.json'))
 assert plan['input_sha256']=='d2f4b565daef35c751dc5f00d2bd749388b9848ba00f843a2173815a1781ab6e'
 assert plan['statistics']['patched_resources']==3748
 plan.pop('game_path',None);plan['release_version']='1.0.0'
 payloads=sorted({e['payload'] for a in plan['archives'] for op in a['operations'] for e in op['patches']})
 assert len(payloads)==5000
 installer=(ROOT/'packaging/installer.py').read_text('utf-8')
 ast.parse(installer)
 assert 'codex' not in installer.lower() and 'find_game' in installer
 serialized=json.dumps(plan,ensure_ascii=False,separators=(',',':'))
 assert 'game_path' not in serialized and 'C:\\Users\\' not in serialized
 with zipfile.ZipFile(asset,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as package:
  for path in payloads:
   assert re.fullmatch(r'payload/[0-9a-f]{64}\.bin',path),path
   content=original.read(prefix+path)
   assert hashlib.sha256(content).hexdigest()==pathlib.PurePosixPath(path).stem
   package.writestr(public_root+path,content)
  package.writestr(public_root+'install_plan.json',serialized)
  for name in ['installer.py','Install.cmd','Uninstall.cmd','README.txt','CHANGELOG.txt']:
   content=(ROOT/'packaging'/name).read_bytes()
   if name.endswith('.cmd'):content=content.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
   package.writestr(public_root+name,content)
  package.writestr(public_root+'release.json',json.dumps({'version':'1.0.0','source_input_sha256':plan['input_sha256'],'resources':3748,'source_package_sha256':expected},indent=2))
with zipfile.ZipFile(asset) as package:
 assert package.testzip() is None
 assert len(package.namelist())==5007
 assert not any('build_sources' in n or 'audit' in n for n in package.namelist())
digest=hashlib.sha256(asset.read_bytes()).hexdigest()
(out/'SHA256SUMS.txt').write_text(digest+'  '+asset.name+'\n',encoding='utf-8')
print(json.dumps({'asset':asset.name,'bytes':asset.stat().st_size,'sha256':digest,'payloads_verified':len(payloads),'resources':3748,'translation_changed':False}))
