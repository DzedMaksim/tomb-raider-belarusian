import pathlib,tempfile,shutil,json,struct,hashlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parent
def sha(b):return hashlib.sha256(b).hexdigest()
with tempfile.TemporaryDirectory(prefix='tr2013-installer-test-') as tmp:
 base=pathlib.Path(tmp);package=base/'package';game=base/'game';package.mkdir();game.mkdir();(package/'payload').mkdir()
 shutil.copy2(ROOT.parent/'packaging/installer.py',package/'install_test_translation.py')
 old=b'original audio and animation bytes';new=b'original audio and animation bytes plus subtitle'
 header=struct.pack('<5I',0x53464154,3,1,1,67)+b'pc-w'+bytes(28)
 index=struct.pack('<4I',123,0xffff1101,len(old),0x800|(67<<4))
 original=header+index+bytes(0x800-len(header)-len(index))+old
 (game/'patch2.000.tiger').write_bytes(original);(game/'TombRaider.exe').write_bytes(b'test placeholder; never executed')
 payload=package/'payload'/(sha(new)+'.bin');payload.write_bytes(new)
 plan={'game_path':str(game),'input_sha256':'test','archives':[{'file':'patch2.000.tiger','id':67,'original_parts':1,'index_sha256':sha(header+index),'index_size':len(header+index),'operations':[{'entry':0,'source':{'file':'patch2.000.tiger','offset':0x800,'size':len(old),'sha256':sha(old)},'expected_output_sha256':sha(new),'output_size':len(new),'patches':[{'offset':0,'remove':len(old),'payload':'payload/'+payload.name}]}]}]}
 (package/'install_plan.json').write_text(json.dumps(plan),encoding='utf-8')
 command=[sys.executable,'-X','utf8',str(package/'install_test_translation.py'),'--game',str(game)]
 r=subprocess.run(command,capture_output=True,text=True,encoding='utf-8');assert r.returncode==0,(r.stdout,r.stderr)
 assert (game/'patch2.001.tiger').read_bytes()==new
 installed=(game/'patch2.000.tiger').read_bytes();assert installed[len(header)+len(index):]==original[len(header)+len(index):]
 assert struct.unpack_from('<I',installed,8)[0]==2
 # Update an installed translation while retaining the original game baseline.
 updated=new+b' quote fix';updatefile=package/'payload'/(sha(updated)+'.bin');updatefile.write_bytes(updated)
 op=plan['archives'][0]['operations'][0];op['expected_output_sha256']=sha(updated);op['output_size']=len(updated);op['patches'][0]['payload']='payload/'+updatefile.name
 (package/'install_plan.json').write_text(json.dumps(plan),encoding='utf-8')
 r=subprocess.run(command+['--update'],capture_output=True,text=True,encoding='utf-8');assert r.returncode==0,(r.stdout,r.stderr)
 assert (game/'patch2.001.tiger').read_bytes()==updated
 assert len(list(game.glob('_BE_backup_20261203_before_update_*')))==1
 r=subprocess.run(command+['--uninstall'],capture_output=True,text=True,encoding='utf-8');assert r.returncode==0,(r.stdout,r.stderr)
 assert (game/'patch2.000.tiger').read_bytes()==original and not (game/'patch2.001.tiger').exists()
 def fresh_case(name):
  folder=base/name;folder.mkdir();(folder/'TombRaider.exe').write_bytes(b'test placeholder');(folder/'patch2.000.tiger').write_bytes(original)
  backup=folder/'_BE_backup_20261203';backup.mkdir()
  return folder,backup
 # Empty or interrupted preparation folders must no longer strand a clean game.
 for name in ['empty-backup','partial-staging']:
  folder,backup=fresh_case(name)
  if name=='partial-staging':
   (backup/'staging').mkdir();(backup/'staging/partial.data').write_bytes(b'preserve this interrupted staging file')
   (backup/'patch2.000.tiger.original-index').write_bytes(header+index)
  run=subprocess.run(command[:-1]+[str(folder),'--update'],capture_output=True,text=True,encoding='utf-8');assert run.returncode==0,(run.stdout,run.stderr)
  histories=list(folder.glob('_BE_backup_20261203_incomplete_*'));assert len(histories)==1
  if name=='partial-staging':assert (histories[0]/'staging/partial.data').read_bytes()==b'preserve this interrupted staging file'
  receipt=json.loads((backup/'receipt.json').read_text('utf-8'));assert receipt['archives'] and not (backup/'receipt.json.tmp').exists()
  run=subprocess.run(command[:-1]+[str(folder),'--uninstall'],capture_output=True,text=True,encoding='utf-8');assert run.returncode==0,(run.stdout,run.stderr)
  assert (folder/'patch2.000.tiger').read_bytes()==original
 # Missing journals never authorize changing unknown modified archives or files.
 folder,backup=fresh_case('modified-no-receipt');altered=bytearray(original);altered[8]=2;(folder/'patch2.000.tiger').write_bytes(altered)
 run=subprocess.run(command[:-1]+[str(folder),'--update'],capture_output=True,text=True,encoding='utf-8');assert run.returncode!=0
 assert (folder/'patch2.000.tiger').read_bytes()==altered and backup.exists()
 assert not list(folder.glob('_BE_backup_20261203_incomplete_*'))
 folder,backup=fresh_case('unknown-part');(folder/'patch2.001.tiger').write_bytes(b'unknown data: do not delete')
 run=subprocess.run(command[:-1]+[str(folder),'--update'],capture_output=True,text=True,encoding='utf-8');assert run.returncode!=0
 assert (folder/'patch2.001.tiger').read_bytes()==b'unknown data: do not delete'
 assert (folder/'patch2.000.tiger').read_bytes()==original and backup.exists()
 folder,backup=fresh_case('uninstall-incomplete')
 run=subprocess.run(command[:-1]+[str(folder),'--uninstall'],capture_output=True,text=True,encoding='utf-8');assert run.returncode==0,(run.stdout,run.stderr)
 assert (folder/'patch2.000.tiger').read_bytes()==original and backup.exists()
 # An incompatible archive must fail before creating any backup or data part.
 plan['archives'][0]['index_sha256']='0'*64
 (package/'install_plan.json').write_text(json.dumps(plan),encoding='utf-8')
 another=base/'incompatible';another.mkdir();(another/'TombRaider.exe').write_bytes(b'test');(another/'patch2.000.tiger').write_bytes(original)
 r=subprocess.run(command[:-1]+[str(another)],capture_output=True,text=True,encoding='utf-8');assert r.returncode!=0
 assert (another/'patch2.000.tiger').read_bytes()==original
 assert not (another/'_BE_backup_20261203').exists()
 print(json.dumps({'install_and_readback':'passed','update_and_backup_history':'passed','uninstall_byte_exact_restore':'passed','unrelated_archive_bytes_preserved':'passed','incompatible_game_rejected_without_changes':'passed','missing_receipt_empty_backup_recovery':'passed','partial_staging_preserved_and_recovered':'passed','modified_archive_without_receipt_rejected':'passed','unknown_part_preserved':'passed','uninstall_incomplete_no_changes':'passed','receipt_written_atomically':'passed'}))
