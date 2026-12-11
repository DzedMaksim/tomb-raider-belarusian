"""TR2013 reversible index patcher; --stage never changes the game directory."""
import argparse,pathlib,json,hashlib,struct,os,shutil,sys,datetime,re
def sha(b):return hashlib.sha256(b).hexdigest()
def fail(message):raise RuntimeError(message)
def child(parent,name):
 if pathlib.Path(name).name!=name or name in ['.','..']:fail('Invalid archive filename')
 return parent/name
def read_index(game,a):
 p=child(game,a['file'])
 with p.open('rb') as f:data=f.read(a['index_size'])
 if sha(data)!=a['index_sha256']:fail('Archive differs from the verified original: '+p.name)
 return data
def find_game(package,explicit=None,default=None):
 if explicit:return pathlib.Path(explicit).expanduser().resolve()
 candidates=[package,package.parent,pathlib.Path.cwd()]
 if default:candidates.insert(0,pathlib.Path(default))
 steam_roots=[]
 if os.name=='nt':
  import winreg
  for hive,key,value in [(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam','SteamPath'),(winreg.HKEY_LOCAL_MACHINE,r'SOFTWARE\WOW6432Node\Valve\Steam','InstallPath')]:
   try:
    with winreg.OpenKey(hive,key) as handle:steam_roots.append(pathlib.Path(winreg.QueryValueEx(handle,value)[0]))
   except OSError:pass
 for steam in steam_roots:
  libraries=[steam]
  vdf=steam/'steamapps/libraryfolders.vdf'
  if vdf.is_file():
   text=vdf.read_text('utf-8-sig',errors='replace')
   libraries.extend(pathlib.Path(s.replace('\\\\','\\')) for s in re.findall(r'"path"\s*"([^"\r\n]+)"',text,re.I))
  for library in libraries:
   manifest=library/'steamapps/appmanifest_203160.acf';directory='Tomb Raider'
   if manifest.is_file():
    match=re.search(r'"installdir"\s*"([^"\r\n]+)"',manifest.read_text('utf-8-sig',errors='replace'),re.I)
    if match:directory=match[1]
   candidates.append(library/'steamapps/common'/directory)
 for candidate in candidates:
  if (candidate/'TombRaider.exe').is_file():return candidate.resolve()
 if not sys.stdin.isatty():fail('Game not found. Run with --game "full path to Tomb Raider".')
 entered=input('Path to the folder containing TombRaider.exe: ').strip().strip('"')
 if not entered:fail('No game folder specified')
 return pathlib.Path(entered).expanduser().resolve()
def game_closed():
 if os.name=='nt':
  import ctypes
  from ctypes import wintypes as W
  class ProcessEntry(ctypes.Structure):
   _fields_=[('size',W.DWORD),('usage',W.DWORD),('pid',W.DWORD),('heap',ctypes.c_size_t),('module',W.DWORD),('threads',W.DWORD),('parent',W.DWORD),('priority',W.LONG),('flags',W.DWORD),('exe',W.WCHAR*260)]
  kernel=ctypes.WinDLL('kernel32',use_last_error=True)
  kernel.CreateToolhelp32Snapshot.argtypes=[W.DWORD,W.DWORD];kernel.CreateToolhelp32Snapshot.restype=W.HANDLE
  for name in ['Process32FirstW','Process32NextW']:
   fn=getattr(kernel,name);fn.argtypes=[W.HANDLE,ctypes.POINTER(ProcessEntry)];fn.restype=W.BOOL
  kernel.CloseHandle.argtypes=[W.HANDLE];kernel.CloseHandle.restype=W.BOOL
  handle=kernel.CreateToolhelp32Snapshot(2,0)
  if handle==ctypes.c_void_p(-1).value:fail('Cannot check running processes')
  try:
   item=ProcessEntry();item.size=ctypes.sizeof(item);found=kernel.Process32FirstW(handle,ctypes.byref(item))
   if not found:fail('Cannot enumerate running processes')
   while found:
    if item.exe.lower()=='tombraider.exe':fail('Close Tomb Raider before installing or uninstalling.')
    found=kernel.Process32NextW(handle,ctypes.byref(item))
  finally:kernel.CloseHandle(handle)
def make_stage(package,game,stage,plan,from_installed=False):
 stage.mkdir(parents=True,exist_ok=False)
 results=[]
 for a in plan['archives']:
  if from_installed:
   backup=game/'_BE_backup_20261203';receipt=json.loads((backup/'receipt.json').read_text('utf-8'))
   saved=next(x for x in receipt['archives'] if x['archive']==a['file'])
   with child(game,a['file']).open('rb') as f:live=f.read(a['index_size'])
   if sha(live)!=saved['new_index_sha256']:fail('Installed archive differs from receipt')
   original=child(backup,a['file']+'.original-index').read_bytes()
   if sha(original)!=a['index_sha256']:fail('Original index backup differs from plan')
  else:original=read_index(game,a)
  index=bytearray(original);part=a['original_parts']
  if not 0<part<16:fail('No unused archive part available')
  name=a['file'].replace('.000.tiger','.%03d.tiger'%part)
  if child(game,name).exists() and not from_installed:fail('New archive part already exists: '+name)
  if from_installed and name!=saved['part']:fail('Unexpected installed archive part')
  target=child(stage,name)
  with target.open('xb') as out:
   for op in a['operations']:
    src=op['source'];sourcefile=child(game,src['file'])
    with sourcefile.open('rb') as f:f.seek(src['offset']);old=f.read(src['size'])
    if len(old)!=src['size'] or sha(old)!=src['sha256']:fail('Source resource changed: '+sourcefile.name)
    data=bytearray();cursor=0
    for edit in op['patches']:
     start=edit['offset'];end=start+edit['remove']
     if not cursor<=start<=end<=len(old):fail('Invalid replacement boundaries')
     p=(package/edit['payload']).resolve()
     if not p.is_relative_to((package/'payload').resolve()):fail('Invalid payload path')
     payload=p.read_bytes()
     if p.stem!=sha(payload):fail('Damaged payload: '+p.name)
     data+=old[cursor:start]+payload;cursor=end
    data+=old[cursor:]
    if len(data)!=op['output_size'] or sha(data)!=op['expected_output_sha256']:fail('Reconstructed resource failed validation')
    out.write(bytes((-out.tell())%0x800));offset=out.tell()
    if offset+len(data)>0x7fffffff:fail('Archive part exceeds supported 2 GiB limit')
    out.write(data)
    pos=52+16*op['entry'];h,loc,size,packed=struct.unpack_from('<4I',index,pos)
    if size!=src['size']:fail('Archive entry size changed')
    struct.pack_into('<2I',index,pos+8,len(data),offset|(a['id']<<4)|part)
   out.flush();os.fsync(out.fileno())
  struct.pack_into('<I',index,8,part+1)
  child(stage,a['file']+'.index').write_bytes(index)
  # Read every new table entry back from the completed part.
  with target.open('rb') as f:
   for op in a['operations']:
    _,_,size,packed=struct.unpack_from('<4I',index,52+16*op['entry'])
    if ((packed>>4)&127)!=a['id'] or (packed&15)!=part:fail('Invalid rebuilt entry')
    f.seek(packed&0xfffff800)
    if sha(f.read(size))!=op['expected_output_sha256']:fail('Archive readback failed')
  with target.open('rb') as f:
   h=hashlib.sha256()
   for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
  results.append({'archive':a['file'],'part':name,'part_bytes':target.stat().st_size,'part_sha256':h.hexdigest(),'original_index_sha256':sha(original),'new_index_sha256':sha(index),'index_size':len(index),'resources':len(a['operations'])})
  print('Verified:',name,len(a['operations']),'resources',flush=True)
 return results
def write_index(path,data):
 with path.open('r+b') as f:f.seek(0);f.write(data);f.flush();os.fsync(f.fileno())
def handle_incomplete_backup(game,backup,plan,uninstall=False):
 """Recover only when original indices and absence of added parts are proven."""
 if not backup.is_dir() or backup.resolve().parent!=game.resolve():
  fail('Backup path is not a regular folder inside this game installation. Keep it unchanged and contact support.')
 try:
  for archive in plan['archives']:read_index(game,archive)
 except (OSError,RuntimeError) as error:
  fail('Backup receipt.json is missing and original game archives could not be verified. No recovery was attempted. Keep the backup folder and contact support. Details: '+str(error))
 for archive in plan['archives']:
  name=archive['file'].replace('.000.tiger','.%03d.tiger'%archive['original_parts'])
  if child(game,name).exists():
   fail('Backup receipt.json is missing and an additional archive part already exists: '+name+'. No files were changed. Keep the backup folder and contact support.')
 if uninstall:
  print('Installation was not completed. Original archive indices were verified; no additional parts exist. No game files were changed. Backup retained at:',backup)
  return
 historical=game/('_BE_backup_20261203_incomplete_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
 backup.rename(historical)
 print('Original archives verified. Incomplete backup preserved at:',historical,flush=True)
def save_receipt(backup,receipt):
 temporary=backup/'receipt.json.tmp'
 with temporary.open('w',encoding='utf-8') as f:
  json.dump(receipt,f,indent=2);f.flush();os.fsync(f.fileno())
 os.replace(temporary,backup/'receipt.json')
def restore(game,backup,receipt,strict=True):
 for a in receipt['archives']:
  p=child(game,a['archive'])
  if strict:
   with p.open('rb') as f:index=f.read(a['index_size'])
   if sha(index)!=a['new_index_sha256']:fail('Index was changed after installation: '+p.name)
  original=child(backup,a['archive']+'.original-index').read_bytes()
  if sha(original)!=a['original_index_sha256']:fail('Original index backup is damaged')
 for a in receipt['archives']:
  write_index(child(game,a['archive']),child(backup,a['archive']+'.original-index').read_bytes())
 # Remove only parts created and recorded by this installation.
 for a in receipt['archives']:
  p=child(game,a['part'])
  if p.exists():
   with p.open('rb') as f:
    h=hashlib.sha256()
    for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
   if h.hexdigest()!=a['part_sha256']:fail('New part has changed; retained: '+p.name)
   p.unlink()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--game');ap.add_argument('--stage');ap.add_argument('--from-installed',action='store_true');ap.add_argument('--update',action='store_true');ap.add_argument('--uninstall',action='store_true');args=ap.parse_args()
 package=pathlib.Path(__file__).resolve().parent
 plan=json.loads((package/'install_plan.json').read_text('utf-8'))
 game=find_game(package,args.game,plan.get('game_path'));backup=game/'_BE_backup_20261203'
 if args.stage:
  results=make_stage(package,game,pathlib.Path(args.stage).resolve(),plan,args.from_installed)
  (package/'stage_validation.json').write_text(json.dumps({'mode':'stage_only','game_files_modified':False,'archives':results,'resources_verified':sum(x['resources'] for x in results)},indent=2),encoding='utf-8')
  return
 game_closed()
 if not (game/'TombRaider.exe').is_file():fail('Tomb Raider executable was not found')
 if backup.exists() and not (backup/'receipt.json').is_file():
  handle_incomplete_backup(game,backup,plan,args.uninstall)
  if args.uninstall:return
 if args.uninstall:
  receipt=json.loads((backup/'receipt.json').read_text('utf-8'))
  if pathlib.Path(receipt['game_path']).resolve()!=game:fail('Backup belongs to another installation')
  restore(game,backup,receipt)
  (backup/'uninstalled.txt').write_text(datetime.datetime.now().isoformat(),encoding='utf-8')
  print('Original archives restored. Backup retained at:',backup);return
 if backup.exists():
  if args.update and not (backup/'uninstalled.txt').exists():
   old_receipt=json.loads((backup/'receipt.json').read_text('utf-8'))
   if pathlib.Path(old_receipt['game_path']).resolve()!=game:fail('Backup belongs to another installation')
   for a in plan['archives']:
    saved=next(x for x in old_receipt['archives'] if x['archive']==a['file'])
    if saved['original_index_sha256']!=a['index_sha256']:fail('Update targets another game version')
   restore(game,backup,old_receipt)
   (backup/'uninstalled.txt').write_text(datetime.datetime.now().isoformat(),encoding='utf-8')
  if (backup/'uninstalled.txt').exists():
   for a in plan['archives']:read_index(game,a)
   historical=game/('_BE_backup_20261203_before_update_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
   backup.rename(historical)
  else:fail('Backup already exists. Use Update.cmd to update an installed translation: '+str(backup))
 for a in plan['archives']:read_index(game,a)
 required=sum(op['output_size']+0x800 for a in plan['archives'] for op in a['operations'])+100*1024*1024
 if shutil.disk_usage(game).free<required:fail('Not enough free disk space')
 backup.mkdir()
 # Save complete original headers and indices; existing archive data is never rewritten.
 for a in plan['archives']:child(backup,a['file']+'.original-index').write_bytes(read_index(game,a))
 results=make_stage(package,game,backup/'staging',plan)
 receipt={'game_path':str(game),'date':datetime.datetime.now().isoformat(),'archives':results,'input_sha256':plan['input_sha256']}
 save_receipt(backup,receipt)
 committed=[]
 try:
  for a in results:
   read_index(game,next(x for x in plan['archives'] if x['file']==a['archive']))
   dest=child(game,a['part'])
   if dest.exists():fail('Destination appeared during installation: '+dest.name)
   os.replace(child(backup/'staging',a['part']),dest);committed.append(a)
  game_closed()
  for a in results:write_index(child(game,a['archive']),child(backup/'staging',a['archive']+'.index').read_bytes())
  for a in results:
   with child(game,a['archive']).open('rb') as f:index=f.read(a['index_size'])
   if sha(index)!=a['new_index_sha256']:fail('Installed index readback failed')
 except BaseException:
  restore(game,backup,{'archives':committed},strict=False);raise
 (backup/'installed.txt').write_text(datetime.datetime.now().isoformat(),encoding='utf-8')
 print('Installed successfully. Select Беларуская (English slot) and enable subtitles. Backup:',backup)
if __name__=='__main__':
 try:main()
 except Exception as e:print('ERROR:',str(e),file=sys.stderr);sys.exit(1)
