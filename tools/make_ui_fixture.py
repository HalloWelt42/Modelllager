"""Künstlichen Bestand für die getrennte Oberflächenprüfung erzeugen."""
import json
import struct
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / 'worker'))
from service import Service
from catalogue import catalogue_row
from retries import retry_plan
from translations import description_segments

with tempfile.TemporaryDirectory(prefix='modelllager-ui-pruefung-') as folder:
    base=Path(folder)
    source=base / 'Prüfbestand'; source.mkdir()
    archive=base / 'Prüfarchiv'; archive.mkdir()
    for index in range(2):
        model=source / f'Prüfmodell {index+1}'; model.mkdir()
        (model / 'config.json').write_text('{"model_type":"bert","hidden_size":4}')
        (model / 'model.gguf').write_bytes(b'GGUF'+struct.pack('<IQQ',3,1,0)+bytes([index])*100)
        (model / 'LICENSE').write_text('Künstliche Prüfbedingungen, kein verwendbares Modell.')
    service=Service(base / 'daten',start=False)
    try:
        service.scan(str(source),'Text')
        root=service.add_root(str(archive),'Prüfarchiv')
        batch=service.create_batch('Prüfaufträge')
        copies=service.store.all('locations')
        for index,copy in enumerate(copies):
            job=service.archive(copy['id'],root['id'],batch['id'])['job']
            if index==0:
                service.store.patch('jobs',job['id'],status='running')
                service.execute(job['id'])
        service.start_scan(str(source),'Text')
        deadline=time.monotonic()+5
        while service.scan_snapshot()['status'] not in ('preview','failed') and time.monotonic()<deadline: time.sleep(.01)
        output=ROOT / 'build/ui-preview/snapshot.json';output.parent.mkdir(parents=True,exist_ok=True)
        rows=[]
        for parameters in (8,27,70,235,671):
            for bits in (4,8):
                rows.append(catalogue_row({'id':f'prüfung/Prüffamilie-{parameters}B-{bits}bit','config':{'quantization_config':{'bits':bits}},'safetensors':{'total':parameters*10**9},'cardData':{'license':'Prüfbedingungen'},'sha':'a'*40,'createdAt':'2026-11-12T12:00:00Z','lastModified':'2026-11-13T12:00:00Z','pipeline_tag':'text-generation'}))
        service.store.put('catalogue_recent',{'id':'main','models':rows[:4]})
        service.store.put('catalogue_notices',{'id':'pruefhinweis','repo':rows[0]['repo'],'kind':'update','title':'Neuer Repository-Stand','revision':'b'*40,'time':time.time(),'unread':True})
        original='# Prüfmodell\nThis model is designed for local text with `model.generate()` and 4GB.\n\n```python\nmodel.generate()\n```\n'
        description={'id':'pruefbeschreibung','repo':rows[0]['repo'],'revision':'a'*40,'original':original,'segments':description_segments(original,['Prüfmodell'])}
        snapshot=service.snapshot()
        snapshot['settings'].update(max_attempts=12,retries=11)
        snapshot['retry_policy']=retry_plan({},snapshot['settings'])
        waiting=snapshot['jobs'][-1];waiting.update(status='retry',attempt=5,attempts_total=5,retry_at=time.time()+240,error='Künstliche Anbieterstörung. Teilstücke bleiben erhalten.')
        waiting['retry_plan']=retry_plan(waiting,snapshot['settings'])
        snapshot['test_catalogue']=rows;snapshot['test_description']=description
        # Drei künstliche Geräte zeigen die Pooldarstellung, ohne echte Laufwerke zu lesen.
        snapshot['pools']=[{'id':'pruef-lokal','name':'Prüfrechner','kind':'local'},{'id':'pruef-nas','name':'Prüf-NAS','kind':'nas'},{'id':'pruef-sd','name':'Prüfkarte','kind':'removable'}]
        for index,model in enumerate(snapshot['models']):
            model.update(repo=rows[index]['repo'],revision='a'*40)
            for file in model['files']:
                if file['path'].endswith('.gguf'): file['size']=[24,48][index]*1024**3
        for copy in snapshot['locations']:
            copy['size']=sum(file.get('size') or 0 for file in next(model for model in snapshot['models'] if model['id']==copy['model_id'])['files'])
            copy['pool_id']='pruef-nas' if copy['role']=='archive' else 'pruef-lokal' if copy['model_id']==snapshot['models'][0]['id'] else 'pruef-sd'
        snapshot['jobs']=[job for job in snapshot['jobs'] if job['status']=='completed']
        pool_rows=[]
        for index,record in enumerate(snapshot['pools']):
            pool_rows.append({**record,'package_count':1,'secured_count':1 if index==1 else 0,'missing_count':1 if index!=0 else 0,
                              'known_bytes':[24,24,48][index]*1024**3,'logical_bytes':[24,24,48][index]*1024**3,'capacity':[1024,8192,256][index]*1024**3,
                              'free':[320,4096,48][index]*1024**3,'available':True,'paths':[['/Prüfrechner/Modelle'],['/Volumes/Prüf-NAS/Archiv'],['/Volumes/Prüfkarte/Modelle']][index],
                              'archive_roots':[{'id':root['id'],'name':root['name']}] if index==1 else [],'file_count':3})
        snapshot['test_overview']={'pools':pool_rows,'total_packages':2,'secured_packages':1,'missing_packages':1,'unique_bytes':72*1024**3,'missing_bytes':48*1024**3,'checked':time.time()}
        packages=[]
        for index,model in enumerate(snapshot['models']):
            packages.append({'key':'pruefpaket-'+str(index),'name':model['name'],'model_id':model['id'],'repo':model['repo'],'file_count':3,'size':sum(file.get('size') or 0 for file in model['files']),
                             'secured':index==0,'status':'secured' if index==0 else 'missing','location_id':'pruefquelle','copies':[{'path':copy['path'],'role':copy['role'],'available':True,'in_target':copy['role']=='archive','reason':''} for copy in snapshot['locations'] if copy['model_id']==model['id']]})
        snapshot['test_backup']={'root':root,'target_available':True,'total':2,'secured':1,'missing':1,'missing_bytes':48*1024**3,'unavailable':0,'packages':packages}
        output.write_text(json.dumps(snapshot,ensure_ascii=False))
        print('Künstlicher Prüfbestand bereit:',output)
    finally:
        service.close()
