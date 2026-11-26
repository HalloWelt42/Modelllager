"""Optionale interne Batchübersetzung ausschließlich geschützter Beschreibungstexte."""
import collections
import hashlib
import json
import os
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from transfers import open_request
from store import uid

COMMON_ENGLISH = set('the this these that those is are was were a an and or of for with from to in on by as it its we our you your can supports using use model models trained training provides available designed which has have'.split())
GERMAN = set('der die das ein eine einer eines und ist sind für mit von werden wird dieses diese können kann nicht'.split())


def protected_paragraph(text, names):
    words = re.findall(r'\b[^\W\d_]+\b', text.lower())
    english = sum(word in COMMON_ENGLISH for word in words) >= 2 and not any(word in GERMAN for word in words)
    if not english: return {'original': text, 'translate': False}
    known = sorted({name for name in names if name}, key=len, reverse=True)
    patterns = ['(?<!\\w)(?i:'+re.escape(name)+')(?!\\w)' for name in known]
    patterns += [r'`[^`\n]+`', r'\{[^}\n]+\}', r'!?\[[^\]]*\]\([^)]*\)', r'https?://[^\s)]+', r'<[^>]+>',
                 r'\b[\w.-]+/[\w./-]+\b', r'\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?:\([^\n)]*\))?',
                 r'\b[A-Za-z_]\w*\([^\n)]*\)', r'\b[A-Za-z_]\w*_\w+\b', r'\b[a-f0-9]{16,64}\b',
                 r'\b[A-Za-z0-9]+(?:[-_./][A-Za-z0-9]+)+\b', r'\b[A-Za-z_]\w*\d[\w.-]*\b',
                 r'\b(?:pip|python3?|npm|uv|brew|git|curl|conda|docker)\b[^\n]*', r'(?<!\w)--?[A-Za-z][\w=-]*',
                 r'\b\d[\w.,%+/-]*\b', r'\b[A-Z][A-Za-z0-9_.-]*\b']
    values = []
    def protect(match):
        token = match.group(0)
        if token.lower() in COMMON_ENGLISH: return token
        values.append(token)
        return '{p' + str(len(values)-1) + '}'
    masked = re.sub('|'.join(patterns), protect, text)
    return {'original':text,'translate':True,'masked':masked,'protected':values}


def description_segments(text, names=()):
    segments = []
    paragraph = []
    fenced = ''
    metadata = bool(re.match(r'^---(?:\r?\n|$)',text.lstrip('\ufeff\r\n ')))
    metadata_started = False
    legal_depth = 0
    def flush():
        if paragraph:
            segments.append(protected_paragraph(''.join(paragraph), names));paragraph.clear()
    for line in text.splitlines(keepends=True):
        stripped = line.strip().lstrip('\ufeff')
        if metadata:
            flush();segments.append({'original':line,'translate':False})
            if stripped == '---':
                if metadata_started: metadata=False
                metadata_started=True
            continue
        fence = re.match(r'^\s*(`{3,}|~{3,})',line)
        if fence:
            flush()
            marker=fence.group(1)
            if not fenced:fenced=marker
            elif marker[0]==fenced[0] and len(marker)>=len(fenced):fenced=''
            segments.append({'original':line,'translate':False});continue
        if not fenced and re.match(r'^\s*#', line):
            flush()
            depth=len(stripped)-len(stripped.lstrip('#'))
            if re.search(r'license|licence|copyright|terms|lizenz',stripped,re.I):legal_depth=depth
            elif legal_depth and depth<=legal_depth:legal_depth=0
            segments.append({'original':line,'translate':False});continue
        if fenced or legal_depth or not stripped or line.startswith(('    ','\t')) or stripped.startswith(('|','<')) or re.match(r'^[A-Za-z_][\w.-]{0,50}:\s',stripped):
            flush();segments.append({'original':line,'translate':False});continue
        paragraph.append(line)
    flush()
    for index, segment in enumerate(segments):
        segment['key'] = str(index)
        segment['translated'] = ''
        segment['manual'] = False
    return segments


def restore_translation(segment, translated):
    expected = collections.Counter(re.findall(r'\{p\d+\}', segment['masked']))
    if collections.Counter(re.findall(r'\{p\d+\}', translated)) != expected:
        raise ValueError('Die Übersetzung hat geschützte Platzhalter verändert. Das Original bleibt erhalten.')
    return re.sub(r'\{p(\d+)\}',lambda match:segment['protected'][int(match.group(1))],translated)


class NoTranslationRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None


class Translations:
    def init_translations(self):
        self.translation_token = ''
        self.translation_lock = threading.Lock()
        self.translation_cancel = threading.Event()
        self.translation_response = None
        self.translation_state = {'status':'idle','done':0,'total':0,'message':''}
        self.translation_keyfile = Path.home() / '.config/modelllager/leitstelle.schluessel'
        try:
            if self.translation_keyfile.is_file() and not self.translation_keyfile.is_symlink():
                self.translation_token = self.translation_keyfile.read_text().strip()
        except OSError:
            self.translation_token = ''

    def translation_settings(self):
        records = self.store.all('translation_settings')
        return records[0] if records else {'id':'main','enabled':False,'url':'','model':'','ca_file':''}

    def translation_snapshot(self):
        return {**self.translation_settings(),'token_set':bool(self.translation_token),'state':dict(self.translation_state),'cached':self.store.count('descriptions')}

    def translation_progress(self):
        return self.translation_snapshot()

    def save_translation_settings(self, enabled=False, url='', model='', token='', ca_file=''):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('Für die Leitstelle eine HTTPS-Adresse ohne eingebettete Zugangsdaten verwenden.')
        if parsed.path.rstrip('/') not in ('','/v1'): raise ValueError('Die Leitstellenadresse muss auf die Basisadresse oder /v1 zeigen.')
        if token.strip(): self.translation_token=token.strip()
        return self.store.put('translation_settings',{'id':'main','enabled':bool(enabled),'url':url.rstrip('/') if parsed.path.rstrip('/') else url.rstrip('/')+'/v1','model':model.strip(),'ca_file':ca_file.strip()})

    def translation_open(self, path, body=None, work=''):
        settings=self.translation_settings()
        context=ssl.create_default_context()
        ca=settings.get('ca_file') or str(Path.home() / 'Library/Application Support/mkcert/rootCA.pem')
        if Path(ca).is_file(): context.load_verify_locations(cafile=ca)
        headers={'Accept':'application/json','Content-Type':'application/json','X-Leitstelle-Prioritaet':'hintergrund','X-Leitstelle-Titel':urllib.parse.quote('Beschreibung übersetzen'),'X-Leitstelle-Extern':''}
        if self.translation_token: headers['Authorization']='Bearer '+self.translation_token
        if work:headers['X-Leitstelle-Arbeit']=work
        opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),NoTranslationRedirect())
        request=urllib.request.Request(settings['url']+path,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,headers=headers)
        return opener.open(request,timeout=25)

    def translation_service_models(self):
        try:
            with self.translation_open('/steckbriefe?faehigkeit=uebersetzen&sprache=de') as response:
                result=json.loads(response.read(2*1024*1024))
            models=[{'id':model['id'],'name':model.get('name') or model['id'],'purpose':(model.get('steckbrief') or {}).get('zweck','')} for model in result.get('data',[]) if (model.get('steckbrief') or {}).get('zone') != 'extern']
            return {'available':True,'models':models,'message':'Interner Übersetzungsdienst erreichbar.'}
        except Exception:
            return {'available':False,'models':[],'message':'Der optionale Übersetzungsdienst ist nicht erreichbar oder der Zugang fehlt. Die App und vorhandene Übersetzungen bleiben nutzbar.'}

    def read_description(self, repo, revision=''):
        if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo): raise ValueError('Ungültige Modellkennung.')
        if not revision: revision=self.hub().model_info(repo).sha
        if not re.fullmatch('[a-f0-9]{40}',revision): raise ValueError('Der Beschreibungsstand konnte nicht bestimmt werden.')
        key=hashlib.sha256((repo+'@'+revision).encode()).hexdigest()
        try: cached=self.store.get('descriptions',key)
        except ValueError: cached=None
        if cached: return cached
        from huggingface_hub import hf_hub_url
        headers={'Accept-Encoding':'identity'}
        if self.token: headers['Authorization']='Bearer '+self.token
        with open_request(urllib.request.Request(hf_hub_url(repo,'README.md',revision=revision),headers=headers),timeout=15) as response:
            payload=response.read(512*1024+1)
        if len(payload)>512*1024: raise ValueError('Die Beschreibung ist für diese Ansicht zu umfangreich.')
        original=payload.decode('utf-8',errors='replace')
        names=[repo,repo.split('/')[-1]]
        names.extend(word for word in re.findall(r'[A-Za-z]{3,}',repo.split('/')[-1]) if word.lower() not in COMMON_ENGLISH)
        segments=description_segments(original,names)
        return self.store.put('descriptions',{'id':key,'repo':repo,'revision':revision,'original':original,'segments':segments,'updated':time.time()})

    def description_state(self, id):
        return {'document':self.store.get('descriptions',id),'service':self.translation_snapshot()}

    def cancel_translation(self):
        self.translation_cancel.set()
        self.translation_state.update(status='canceling',message='Abbruch angefordert. Die aktuelle Dienstantwort wird beendet.')
        return {'message':'Abbruch angefordert. Die aktuelle Dienstantwort wird beendet; gespeicherte Absätze bleiben erhalten.'}

    def translate_batch(self, texts, model, work):
        prompt='Übersetze ausschließlich die englischen Beschreibungstexte ins Deutsche. Eingeschlossene Platzhalter wie {p0} müssen exakt erhalten bleiben. Keine Ergänzungen und keine Erklärungen. Antworte ausschließlich als JSON-Array aus Strings in derselben Reihenfolge.'
        body={'model':model,'messages':[{'role':'system','content':prompt},{'role':'user','content':json.dumps(texts,ensure_ascii=False)}],'temperature':0.1,'max_tokens':6000,'stream':True}
        content=''
        with self.translation_open('/chat/completions',body,work) as response:
            self.translation_response=response
            for raw in response:
                if self.stop.is_set() or self.translation_cancel.is_set(): raise ValueError('Übersetzung abgebrochen. Gespeicherte Absätze bleiben erhalten.')
                line=raw.decode('utf-8',errors='replace').strip()
                if line.startswith(':'):
                    self.translation_state['message']='Die Leitstelle wartet auf den internen Dienst.';continue
                if not line.startswith('data:'): continue
                data=line[5:].strip()
                if data=='[DONE]':break
                chunk=json.loads(data)
                for choice in chunk.get('choices',[]):
                    if choice.get('finish_reason')=='leitstelle_abbruch':raise ValueError('Die Leitstelle hat die Übersetzung abgebrochen.')
                    content+=(choice.get('delta') or {}).get('content') or ''
                if len(content)>1024*1024:raise ValueError('Die Antwort des Übersetzungsdienstes ist zu groß.')
        self.translation_response=None
        content=content.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
        try: translated=json.loads(content)
        except json.JSONDecodeError: raise ValueError('Die Dienstantwort konnte nicht als Übersetzungsstapel gelesen werden.') from None
        if not isinstance(translated,list) or len(translated)!=len(texts) or not all(isinstance(value,str) for value in translated):
            raise ValueError('Die Antwort des Übersetzungsdienstes passt nicht zum Textstapel.')
        return translated

    def translate_description(self, id, force=False, replace_manual=False):
        if not self.translation_lock.acquire(blocking=False):raise ValueError('Es läuft bereits eine Batchübersetzung.')
        try:
            settings=self.translation_settings()
            if not settings['enabled']:raise ValueError('Die optionale Übersetzung ist ausgeschaltet.')
            if not settings['model']:raise ValueError('Bitte zuerst ein internes Übersetzungsmodell auswählen.')
            offered=self.translation_service_models()
            if not offered['available']:raise ValueError(offered['message'])
            if not any(model['id']==settings['model'] for model in offered['models']):raise ValueError('Das gewählte Modell wird nicht als internes Übersetzungsmodell angeboten.')
            record=self.store.get('descriptions',id)
            if force and any(segment['manual'] for segment in record['segments']) and not replace_manual:
                raise ValueError('Manuelle Korrekturen werden erst nach ausdrücklicher Bestätigung ersetzt.')
            pending=[segment for segment in record['segments'] if segment['translate'] and (force or not segment['translated'])]
            self.translation_cancel.clear()
            self.translation_state={'status':'running','done':0,'total':len(pending),'message':'Englische Beschreibungstexte werden als Stapel übersetzt.'}
            if force:
                self.store.put('translation_history',{'id':uid(),'document':id,'saved':time.time(),'segments':record['segments']})
            for index in range(0,len(pending),4):
                if self.stop.is_set() or self.translation_cancel.is_set(): raise ValueError('Übersetzung abgebrochen. Gespeicherte Absätze bleiben erhalten.')
                batch=pending[index:index+4]
                if any(len(segment['masked'])>12000 for segment in batch): raise ValueError('Ein Absatz ist für die Übersetzung zu lang. Das Original bleibt verfügbar.')
                translated=self.translate_batch([segment['masked'] for segment in batch],settings['model'],id)
                replacements=[restore_translation(segment,value) for segment,value in zip(batch,translated)]
                for segment,value in zip(batch,replacements):segment.update(translated=value,manual=False)
                record['updated']=time.time();self.store.put('descriptions',record)
                self.translation_state['done']+=len(batch)
            self.translation_state.update(status='completed',message='Beschreibung übersetzt. Original und technische Angaben bleiben erhalten.')
            return record
        except Exception as reason:
            canceled=self.translation_cancel.is_set() or self.stop.is_set()
            self.translation_state.update(status='canceled' if canceled else 'failed',message='Übersetzung abgebrochen. Gespeicherte Absätze bleiben erhalten.' if canceled else 'Die optionale Übersetzung konnte nicht abgeschlossen werden. Original und gespeicherte Absätze bleiben verfügbar.')
            if isinstance(reason,ValueError):raise
            raise ValueError(self.translation_state['message']) from None
        finally:
            self.translation_response=None
            self.translation_lock.release()

    def save_description_correction(self, id, key, text):
        record=self.store.get('descriptions',id)
        segment=next((value for value in record['segments'] if value['key']==key),None)
        if not segment or not segment['translate']:raise ValueError('Technische Abschnitte sind keine Übersetzungsfelder.')
        for token in segment['protected']:
            if text.count(token)!=segment['original'].count(token):raise ValueError('Modellnamen, Code und geschützte Angaben müssen unverändert erhalten bleiben.')
        self.store.put('translation_history',{'id':uid(),'document':id,'saved':time.time(),'segments':record['segments']})
        segment.update(translated=text,manual=True);record['updated']=time.time()
        return self.store.put('descriptions',record)
